"""Work loop of the wiki stage: new work first (round the clock), the backlog only after the admin released it
and only inside the time window, chronologically from old to new (AK-33 … AK-37)."""
from __future__ import annotations

import asyncio
import logging
import re
import time
from datetime import datetime

from . import pages as P
from .config import Settings
from .ingest import BrokenPage, ContextTooLarge, Ingest, SchemaMissing, SourceInput
from .llm import InvalidAnswer, LlmClient, LlmError, LlmTimeout, LlmUnavailable, Preempted
from .registry import KINDS, RegistryClient, RegistryConflict, RegistryError, RegistryUnavailable
from .store import SCHEMA_PATH, UNAVAILABLE, StageState, WikiStore

logger = logging.getLogger("alice-wiki-ingest")
MAX_ATTEMPTS = 5  # the register turns the 5th failed attempt into failed_permanent
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}")


def sort_key(frontmatter: dict, kind: str) -> str:
    """Date of a source for the chronological order: document_date, mail date, else captured."""
    fm = frontmatter or {}
    fields = fm.get("fields") if isinstance(fm.get("fields"), dict) else {}
    for value in ([fields.get("document_date")] if kind == "document" else [fm.get("date")]) + [fm.get("captured")]:
        m = DATE.match(str(value or ""))
        if m:
            return m.group(0)
    return "9999-12-31"


class Backlog:
    """Ids of the backlog sorted by date. Dates are read from the markdown once and remembered."""

    def __init__(self, registry: RegistryClient):
        self.registry = registry
        self.dates: dict[str, str] = {}
        self.order: list[str] = []
        self.built = 0.0
        self.skip: set[str] = set()

    async def build(self) -> None:
        ids, after = [], None
        while True:
            page = await self.registry.stage_ids(after)
            ids += page
            if len(page) < 5000:
                break
            after = page[-1]
        for sid in ids:
            if sid not in self.dates:
                try:
                    doc = await self.registry.read_document(sid)
                    self.dates[sid] = sort_key(doc.get("frontmatter"), (doc.get("frontmatter") or {}).get("kind") or "document")
                except (RegistryConflict, RegistryError):
                    self.dates[sid] = "9999-12-31"  # locked or missing markdown: not now
        self.order = sorted(ids, key=lambda i: (self.dates.get(i, "9999-12-31"), i))
        self.skip = set()
        self.built = time.monotonic()


class Worker:
    def __init__(self, settings: Settings, registry: RegistryClient, store: WikiStore, llm: LlmClient,
                 state: StageState | None):
        self.s, self.registry, self.store, self.llm, self.state = settings, registry, store, llm, state
        self.ingest = Ingest(settings, store, llm, registry)
        self.backlog = Backlog(registry)
        self.active: dict[str, dict] = {}
        self.cutoff: datetime | None = None
        self.cutoff_reason = ""
        self.registry_down_since: float | None = None
        self.registry_reason = ""
        self.repo_paused_reason = ""
        self.schema_reason = ""
        self.llm_paused_until = 0.0
        self.llm_reason = ""
        self.last_tick = time.monotonic()
        self.structure_ready = False
        self.overflow_reset_done = False
        self.stats = {"ingested": 0, "removed": 0, "skipped": 0, "failed": 0, "released": 0, "empty": 0}

    # ---------------------------------------------------------------- health
    def health(self) -> tuple[list[str], list[str]]:
        errors, warnings = [], []
        if self.registry_down_since is not None:
            msg = f"Wiki-Stufe pausiert: {self.registry_reason}"
            (errors if time.monotonic() - self.registry_down_since >= self.s.registry_grace_seconds
             else warnings).append(msg)
        if time.monotonic() - self.last_tick > max(120.0, 3 * self.s.poll_seconds + self.s.llm_timeout_seconds):
            errors.append("Arbeitsschleife läuft nicht")
        if self.schema_reason:
            errors.append(f"Wiki-Stufe pausiert: {self.schema_reason}")
        if self.repo_paused_reason:
            warnings.append(f"Register pausiert: {self.repo_paused_reason}")
        if self.llm_reason:
            warnings.append(f"LLM nicht verfügbar, Arbeit wird zurückgegeben: {self.llm_reason}")
        if self.cutoff_reason:
            warnings.append(f"PostgreSQL nicht erreichbar, keine neue Arbeit: {self.cutoff_reason}")
        return errors, warnings

    def _registry_down(self, exc: Exception) -> None:
        if self.registry_down_since is None:
            self.registry_down_since = time.monotonic()
            logger.warning("Source register unavailable, wiki stage paused: %s", exc)
        self.registry_reason = str(exc)

    def _registry_up(self) -> None:
        if self.registry_down_since is not None:
            logger.info("Source register reachable again, wiki stage continues")
        self.registry_down_since, self.registry_reason = None, ""

    def _llm_down(self, exc: Exception) -> None:
        if not self.llm_reason:
            logger.warning("LLM gateway unavailable (%s); work given back, pausing for %ss", exc, self.s.llm_retry_seconds)
        self.llm_reason = str(exc)[:300]
        self.llm_paused_until = time.monotonic() + self.s.llm_retry_seconds

    async def boundary(self) -> datetime | None:
        if self.cutoff is None and self.state is not None:
            try:
                self.cutoff = await self.state.first_start()
                self.cutoff_reason = ""
                logger.info("Backlog = wiki work due before %s", self.cutoff.isoformat())
            except UNAVAILABLE as exc:
                if not self.cutoff_reason:
                    logger.warning("PostgreSQL unavailable, the wiki stage takes no work: %s", exc)
                self.cutoff_reason = f"{exc.__class__.__name__}: {exc}"[:300]
        return self.cutoff

    async def check_schema(self) -> bool:
        """SCHEMA.md present and not empty; else the stage pauses without failed attempts (AK-56)."""
        async with self.store.lock:
            await self.store.refresh()
        if self.store.schema() is None:
            if not self.schema_reason:
                logger.warning("wiki/SCHEMA.md is missing, empty or unreadable: the wiki stage pauses")
            self.schema_reason = "wiki/SCHEMA.md fehlt, ist leer oder nicht lesbar"
            return False
        if self.schema_reason:
            logger.info("wiki/SCHEMA.md is usable again, the wiki stage continues")
        self.schema_reason = ""
        return True

    # ---------------------------------------------------------------- loop
    async def run(self) -> None:
        while True:
            self.last_tick = time.monotonic()
            try:
                await self.step()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("work loop step failed")
                await asyncio.sleep(self.s.poll_seconds)

    def _claimed(self, res: dict) -> list[dict] | None:
        if res.get("paused"):
            if self.repo_paused_reason != res.get("reason"):
                logger.warning("Register paused (%s); waiting", res.get("reason"))
            self.repo_paused_reason = res.get("reason") or "pausiert"
            return None
        self.repo_paused_reason = ""
        return res.get("items") or []

    async def claim_backlog(self, free: int) -> list[dict]:
        """The oldest backlog sources one by one: the register has no date order of its own."""
        bl = self.backlog
        if not bl.order or time.monotonic() - bl.built > self.s.backlog_refresh_seconds:
            await bl.build()
        items: list[dict] = []
        for sid in bl.order:
            if sid in bl.skip:
                continue
            got = self._claimed(await self.registry.claim(1, source_ids=[sid], kinds=["document", "email"]))
            if got is None:
                return items
            if got:
                items += got
                if len(items) >= free:
                    break
            else:
                bl.skip.add(sid)  # not claimable now (classify pending, running, done meanwhile)
        bl.order = [i for i in bl.order if i not in {it["source_id"] for it in items}]
        return items

    async def step(self) -> int:
        self._reap()
        free = self.s.concurrency - len(self.active)
        if free <= 0:
            await asyncio.wait([a["task"] for a in self.active.values()], timeout=self.s.poll_seconds,
                               return_when=asyncio.FIRST_COMPLETED)
            return 0
        try:
            if not self.structure_ready:
                await self.store.ensure_structure()
                self.structure_ready = True
            if not self.overflow_reset_done:
                await self.reset_context_overflows()
                self.overflow_reset_done = True
            self._registry_up()
            if time.monotonic() < self.llm_paused_until or not await self.check_schema():
                await asyncio.sleep(self.s.poll_seconds)
                return 0
            if self.llm_reason:
                logger.info("LLM gateway: trying again")
                self.llm_reason = ""
            cutoff = await self.boundary()
            items: list[dict] = []
            backlog_tokens: set[str] = set()
            if cutoff is not None:  # AK-33: new work first, round the clock (AK-34)
                got = self._claimed(await self.registry.claim(free, changed_since=cutoff))
                items += got or []
            if len(items) < free and cutoff is not None:  # images: no LLM, any time
                got = self._claimed(await self.registry.claim(free - len(items), kinds=["image"]))
                items += got or []
            if len(items) < free and cutoff is not None and self.s.backlog_released and self.s.in_window():
                got = await self.claim_backlog(free - len(items))  # AK-35, AK-36
                backlog_tokens = {i["token"] for i in got}
                items += got
        except (RegistryUnavailable, RegistryError) as exc:
            self._registry_down(exc)
            await asyncio.sleep(self.s.poll_seconds)
            return 0
        for item in items:
            entry = {"source_id": item["source_id"], "started": time.time(), "progress": "übernommen",
                     "title": item.get("title"), "kind": item.get("kind"),
                     "backlog": item["token"] in backlog_tokens or bool(item.get("rebuild"))}
            entry["task"] = asyncio.create_task(self.process(item, entry))
            self.active[item["token"]] = entry
        if not items:
            await asyncio.sleep(self.s.poll_seconds)
        return len(items)

    def _reap(self) -> None:
        for token in [t for t, a in self.active.items() if a["task"].done()]:
            self.active.pop(token)

    async def wait_idle(self) -> None:
        tasks = [a["task"] for a in self.active.values()]
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self._reap()

    async def stop(self) -> None:
        for a in self.active.values():
            a["task"].cancel()
        await self.wait_idle()

    # ---------------------------------------------------------------- one source
    async def _heartbeat(self, sid: str, token: str, entry: dict) -> None:
        while True:
            await asyncio.sleep(self.s.heartbeat_seconds)
            try:
                await self.registry.heartbeat(sid, token)
            except RegistryConflict:
                logger.info("Claim of %s taken back by the register (changed or deleted meanwhile)", sid)
                entry["lost"] = True
                return
            except Exception as exc:
                logger.warning("Heartbeat for %s failed: %s", sid, exc)

    async def _finish(self, call, sid, *args, **kw) -> None:
        try:
            await call(sid, *args, **kw)
        except RegistryConflict:
            logger.info("Result of %s not reported: claim taken back by the register", sid)
        except Exception as exc:
            logger.warning("Could not report the result of %s to the register: %s", sid, exc)

    async def _event(self, sid: str, event: str, message: str, level: str = "info") -> None:
        try:
            await self.registry.event(sid, event, message, level)
        except Exception as exc:
            logger.warning("Event for %s not written: %s", sid, exc)

    async def process(self, item: dict, entry: dict | None = None) -> str:
        sid, token = item["source_id"], item["token"]
        entry = entry if entry is not None else {}
        hb = asyncio.create_task(self._heartbeat(sid, token, entry))
        try:
            return await self._process(item, sid, token, entry)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # defensive: the register takes the stage back after its timeout otherwise
            logger.exception("wiki stage of %s crashed", sid)
            return await self._failed(sid, token, f"Unerwarteter Fehler: {exc.__class__.__name__}: {exc}")
        finally:
            hb.cancel()

    async def _release(self, sid, token) -> str:
        await self._finish(self.registry.release, sid, token)
        self.stats["released"] += 1
        return "released"

    async def _failed(self, sid, token, error) -> str:
        error = error[:2000]
        logger.warning("Wiki stage of %s failed (retry by backoff): %s", sid, error)
        await self._finish(self.registry.fail, sid, token, error)
        await self._event(sid, "wiki_failed", error, "warning")
        self.stats["failed"] += 1
        return "failed"

    async def _too_large(self, sid, token, item, error) -> str:
        """Too large for the context window even after shrinking: `failed` with a clear message, but the attempt
        counter must not reach failed_permanent. The register counts every fail(), so at the last attempt the
        source is given back with a long delay instead (message in the event)."""
        if int(item.get("attempts") or 0) + 1 >= MAX_ATTEMPTS:
            logger.warning("Wiki stage of %s too large (last attempt, given back with delay): %s", sid, error)
            await self._finish(self.registry.release, sid, token, delay_seconds=86400)
            await self._event(sid, "wiki_failed", error, "warning")
            self.stats["released"] += 1
            return "released"
        return await self._failed(sid, token, error)

    async def reset_context_overflows(self) -> int:
        """AK-65: once at start, `wiki` entries that failed because of a context overflow go back to pending
        (retry resets the attempt counter). Other errors stay. Later failures carry the message of
        `_too_large`, which does not match, so a second start resets nothing that failed differently."""
        if self.state is None:
            return 0
        ids = await self.state.context_overflow_ids()
        done = 0
        for sid in ids:
            try:
                await self.registry.retry(sid)
                done += 1
            except (RegistryConflict, RegistryError) as exc:
                logger.warning("Reset of %s after context overflow failed: %s", sid, exc)
        logger.info("Reset %d wiki entries with a context overflow error to pending", done)
        return done

    async def _parents(self, fm: dict) -> list[dict]:
        out = []
        for pid in fm.get("parents") or []:
            try:
                doc = await self.registry.read_document(pid)
            except Exception as exc:
                logger.warning("Parent mail %s cannot be read: %s", pid, exc)
                continue
            pf = doc.get("frontmatter") or {}
            if pf.get("category") == "important":
                frm = pf.get("from") or {}
                out.append({"id": pid, "title": pf.get("title"), "date": pf.get("date"),
                            "from": f"{frm.get('name') or ''} <{frm.get('address') or ''}>",
                            "summary": pf.get("summary"), "content": doc.get("content")})
        return out

    async def _remove(self, sid, token, item, skipped: bool, label: str) -> str:
        entry_batch = False
        res = await self.ingest.remove(sid, item.get("title") or "", entry_batch)
        await self._finish(self.registry.done, sid, token, skipped=skipped)
        if not res.empty:
            await self._event(sid, "wiki_removed", f"Beiträge aus dem Wiki entfernt ({label}): "
                              + ", ".join(res.changed))
        self.stats["removed" if not skipped else "skipped"] += 1
        return "skipped" if skipped else "removed"

    async def _process(self, item: dict, sid: str, token: str, entry: dict) -> str:
        kind = item.get("kind")
        try:
            if item.get("deleted"):  # AK-29, EC-6
                entry["progress"] = "entfernen"
                return await self._remove(sid, token, item, False, "Quelle gelöscht")
            if kind == "image" or kind not in KINDS:  # AK-5
                return await self._remove(sid, token, item, True, "Bilder sind keine Wiki-Quelle")
            entry["progress"] = "lesen"
            try:
                doc = await self.registry.read_document(sid)
            except RegistryUnavailable:
                raise
            except Exception as exc:  # markdown locked or missing: wiki unchanged (AK-43)
                logger.warning("Markdown of %s cannot be read now: %s", sid, exc)
                return await self._release(sid, token)
            fm = doc.get("frontmatter") or {}
            if kind == "email":
                classify = ((await self.registry.get_source(sid)).get("stages") or {}).get("classify", {}).get("state")
                if classify == "failed_permanent" or fm.get("category") != "important":  # AK-4, AK-31
                    return await self._remove(sid, token, item, True, "keine wichtige Mail")
            src = SourceInput(sid, kind, item.get("title") or fm.get("title") or "", fm, doc.get("content") or "",
                              await self._parents(fm))
            entry["progress"] = "LLM"
            plan = await self.ingest.plan(src)
            if entry.get("lost"):  # EC-5: changed meanwhile, the result is dropped and the source runs again
                return await self._release(sid, token)
            entry["progress"] = "schreiben"
            res = await self.ingest.commit(src, plan, batch=self.s.batch_commits and bool(entry.get("backlog")))
        except SchemaMissing as exc:
            self.schema_reason = str(exc)
            return await self._release(sid, token)
        except Preempted:
            # PROJ-154: aborted for a chat request: back without a failed attempt and without a pause
            self.stats["preempted"] = self.stats.get("preempted", 0) + 1
            logger.info("Wiki ingest of %s aborted for a chat request, handed back", sid)
            return await self._release(sid, token)
        except (RegistryUnavailable, LlmUnavailable) as exc:
            if isinstance(exc, LlmUnavailable):
                self._llm_down(exc)
            else:
                self._registry_down(exc)
            return await self._release(sid, token)
        except ContextTooLarge as exc:  # AK-64: never failed_permanent
            return await self._too_large(sid, token, item, f"Wiki-Ingest nicht möglich: {exc}")
        except (LlmTimeout, LlmError, InvalidAnswer, P.Rejected, BrokenPage) as exc:  # AK-17, AK-41, AK-44, AK-61
            return await self._failed(sid, token, f"Wiki-Ingest abgelehnt: {exc}")
        except RegistryError as exc:
            return await self._failed(sid, token, f"Schreiben ins Wiki fehlgeschlagen: {exc}")
        except RegistryConflict as exc:
            logger.warning("Wiki write of %s refused: %s", sid, exc)
            return await self._release(sid, token)
        await self._finish(self.registry.done, sid, token)
        await self._event(sid, "wiki_ingest", res.message() + (f" ({res.sections} Abschnitte)" if res.sections > 1 else ""))
        self.stats["empty" if res.empty else "ingested"] += 1
        logger.info("Wiki ingest of %s: %s", sid, res.message())
        return "done"

    # ---------------------------------------------------------------- single trigger (AK-37)
    async def trigger(self, sid: str) -> dict:
        try:
            await self.registry.retry(sid)
        except RegistryConflict as exc:
            return {"started": False, "reason": f"Stufe läuft oder lässt sich nicht wiederholen: {exc}"}
        got = self._claimed(await self.registry.claim(1, source_ids=[sid]))
        if not got:
            return {"started": False, "reason": "Quelle ist (noch) nicht bereit: classify nicht abgeschlossen, "
                                                "gesperrt oder pausiert"}
        item = got[0]
        entry = {"source_id": sid, "started": time.time(), "progress": "übernommen", "title": item.get("title"),
                 "kind": item.get("kind"), "backlog": False}
        entry["task"] = asyncio.create_task(self.process(item, entry))
        self.active[item["token"]] = entry
        outcome = await entry["task"]
        return {"started": True, "outcome": outcome}

    # ---------------------------------------------------------------- rebuild from `wiki` (AK-47)
    async def reset(self) -> dict:
        async with self.store.lock:
            res = await self.registry.reset()
            self.store.blobs.clear()
            self.store.pages.clear(); self.store.by_path.clear(); self.store.broken.clear()
            self.store.texts.clear()
            await self.store.refresh()
        self.structure_ready = False
        await self.store.ensure_structure()
        self.structure_ready = True
        self.backlog = Backlog(self.registry)
        return res
