"""Work loop of the rag stage: claim (new before backlog) → read markdown → chunks → write new state →
remove old states → done. Deleted sources: remove all their chunks.

At most `concurrency` sources at the same time (AK-39). A source is never worked on twice at the same
time inside this process. Replacing a source never leaves it half replaced: the new state is written
next to the old one (other chunk ids, `generation`), the head chunk last; only then are the chunks of
other states removed. If writing fails, the written part of the new state is removed again and the old
complete state stays (AK-34, AK-43).
"""
from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime

from .config import Settings
from .index import Index, Rejected, Unavailable
from .registry import RegistryClient, RegistryConflict, RegistryError, RegistryUnavailable
from .source import HEAD, KINDS, build
from .store import UNAVAILABLE, Store

logger = logging.getLogger("alice-rag-index")


class Worker:
    def __init__(self, settings: Settings, registry: RegistryClient, index: Index, store: Store | None):
        self.s = settings
        self.registry = registry
        self.index = index
        self.store = store
        self.active: dict[str, dict] = {}  # claim token -> {"source_id", "started", "progress", "task"}
        self.locks: dict[str, dict] = {}  # source id -> {"lock", "users"}
        self.cutoff: datetime | None = None
        self.cutoff_reason = ""
        self.registry_down_since: float | None = None
        self.registry_reason = ""
        self.repo_paused_reason = ""
        self.weaviate_paused_until = 0.0
        self.weaviate_reason = ""
        self.missing_collections: list[str] = []
        self.last_tick = time.monotonic()
        self.stats = {"indexed": 0, "chunks": 0, "removed": 0, "failed": 0, "released": 0}

    # ---------------------------------------------------------------- health
    def health(self) -> tuple[list[str], list[str]]:
        errors, warnings = [], []
        if self.registry_down_since is not None:
            msg = f"RAG-Stufe pausiert: {self.registry_reason}"
            (errors if time.monotonic() - self.registry_down_since >= self.s.registry_grace_seconds
             else warnings).append(msg)
        if time.monotonic() - self.last_tick > max(120.0, 3 * self.s.poll_seconds):
            errors.append("Arbeitsschleife läuft nicht")
        if self.repo_paused_reason:
            warnings.append(f"Register pausiert: {self.repo_paused_reason}")
        if self.weaviate_reason:
            warnings.append(f"RAG-Stufe pausiert: {self.weaviate_reason}")
        if self.missing_collections:
            warnings.append("Collections fehlen (scripts/init-weaviate-schema.sh): "
                            + ", ".join(self.missing_collections))
        if self.cutoff_reason:
            warnings.append(f"PostgreSQL nicht erreichbar, Reihenfolge neu vor Bestand aus: {self.cutoff_reason}")
        return errors, warnings

    def _registry_down(self, exc: Exception) -> None:
        if self.registry_down_since is None:
            self.registry_down_since = time.monotonic()
            logger.warning("Source register unavailable, rag stage paused: %s", exc)
        self.registry_reason = str(exc)

    def _registry_up(self) -> None:
        if self.registry_down_since is not None:
            logger.info("Source register reachable again, rag stage continues")
        self.registry_down_since = None
        self.registry_reason = ""

    def _weaviate_down(self, exc: BaseException) -> None:
        reason = str(exc)[:300]
        if not self.weaviate_reason:
            logger.warning("Weaviate unavailable (%s); work given back, pausing for %ss", reason,
                           self.s.weaviate_retry_seconds)
        self.weaviate_reason = reason
        self.weaviate_paused_until = time.monotonic() + self.s.weaviate_retry_seconds

    async def _weaviate_ready(self) -> bool:
        """Before new work: Weaviate back after a pause (AK-42), collections there (never created here)."""
        if self.weaviate_paused_until > time.monotonic():
            return False
        try:
            if self.weaviate_reason:
                await self.index.ping()
            missing = await self.index.missing(self.s.collections.values())
        except (Unavailable, Rejected) as exc:
            self._weaviate_down(exc)
            return False
        if self.weaviate_reason:
            logger.info("Weaviate reachable again, rag stage continues")
            self.weaviate_reason = ""
        if missing != self.missing_collections:
            if missing:
                logger.warning("Collections missing in Weaviate (run scripts/init-weaviate-schema.sh): %s",
                               ", ".join(missing))
            self.missing_collections = missing
        return not missing  # without its collections the stage takes no work

    async def boundary(self) -> datetime | None:
        if self.cutoff is None and self.store is not None:
            try:
                self.cutoff = await self.store.first_start()
                self.cutoff_reason = ""
                logger.info("Backlog = rag work due before %s", self.cutoff.isoformat())
            except UNAVAILABLE as exc:
                if not self.cutoff_reason:
                    logger.warning("PostgreSQL unavailable, claiming without new-before-backlog order: %s", exc)
                self.cutoff_reason = f"{exc.__class__.__name__}: {exc}"[:300]
        return self.cutoff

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

    async def claim(self, free: int) -> list[dict] | None:
        """New and changed work first (due since the first start, AK-38), then the backlog."""
        cutoff = await self.boundary()
        items: list[dict] = []
        if cutoff is not None:
            got = self._claimed(await self.registry.claim(free, changed_since=cutoff))
            if got is None:
                return None
            items += got
        if len(items) < free:
            got = self._claimed(await self.registry.claim(free - len(items)))
            if got is None and not items:
                return None
            items += got or []
        return items

    async def step(self) -> int:
        """One round: wait for a free slot, claim work, start it. Returns the number of started sources."""
        self._reap()
        free = self.s.concurrency - len(self.active)
        if free <= 0:
            await asyncio.wait([a["task"] for a in self.active.values()], timeout=self.s.poll_seconds,
                               return_when=asyncio.FIRST_COMPLETED)
            return 0
        if not await self._weaviate_ready():
            await asyncio.sleep(self.s.poll_seconds)
            return 0
        try:
            items = await self.claim(free)
        except (RegistryUnavailable, RegistryError) as exc:
            self._registry_down(exc)
            await asyncio.sleep(self.s.poll_seconds)
            return 0
        self._registry_up()
        if items is None:
            await asyncio.sleep(self.s.poll_seconds)
            return 0
        for item in items:
            entry = {"source_id": item["source_id"], "started": time.time(), "progress": "übernommen",
                     "title": item.get("title"), "kind": item.get("kind")}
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
    async def _heartbeat(self, sid: str, token: str) -> None:
        while True:
            await asyncio.sleep(self.s.heartbeat_seconds)
            try:
                await self.registry.heartbeat(sid, token)
            except RegistryConflict:
                logger.info("Claim of %s taken back by the register (changed or deleted meanwhile)", sid)
                return
            except Exception as exc:
                logger.warning("Heartbeat for %s failed: %s", sid, exc)

    async def _finish(self, call, *args, **kw) -> None:
        try:
            await call(*args, **kw)
        except RegistryConflict:
            # the register took the claim back meanwhile (hand correction, deletion): the stage is
            # pending again and the next run indexes the current state (EC-9)
            logger.info("Result of %s not reported: claim taken back by the register", args[0])
        except Exception as exc:  # the register takes the stage back after its timeout (PROJ-115)
            logger.warning("Could not report the result of %s to the register: %s", args[0], exc)

    async def process(self, item: dict, entry: dict | None = None) -> str:
        sid, token = item["source_id"], item["token"]
        entry = entry if entry is not None else {}
        slot = self.locks.setdefault(sid, {"lock": asyncio.Lock(), "users": 0})
        slot["users"] += 1
        hb = asyncio.create_task(self._heartbeat(sid, token))
        try:
            async with slot["lock"]:
                return await self._process(item, sid, token, entry)
        finally:
            hb.cancel()
            slot["users"] -= 1
            if not slot["users"]:
                self.locks.pop(sid, None)

    async def _release(self, sid: str, token: str) -> str:
        await self._finish(self.registry.release, sid, token)
        self.stats["released"] += 1
        return "released"

    async def _failed(self, sid: str, token: str, error: str) -> str:
        error = error[:2000]
        logger.warning("Rag stage of %s failed (retry by backoff): %s", sid, error)
        await self._finish(self.registry.fail, sid, token, error)
        self.stats["failed"] += 1
        return "failed"

    async def _process(self, item: dict, sid: str, token: str, entry: dict) -> str:
        kind = item.get("kind")
        if kind not in KINDS:  # never claimed (kinds filter); defensive: nothing to index
            logger.warning("Source %s of kind %s is not indexed", sid, kind)
            return await self._release(sid, token)
        collection = self.s.collections[kind]

        if item.get("deleted"):  # AK-35
            entry["progress"] = "entfernen"
            try:
                if await self.index.missing([collection]):
                    return await self._release(sid, token)
                removed = await self.index.delete(collection, sid)
            except Unavailable as exc:
                self._weaviate_down(exc)
                return await self._release(sid, token)
            except Rejected as exc:
                return await self._failed(sid, token, str(exc))
            await self._finish(self.registry.done, sid, token)
            self.stats["removed"] += 1
            logger.info("Removed %d chunks of deleted source %s", removed, sid)
            return "removed"

        entry["progress"] = "lesen"
        try:
            doc = await self.registry.read_document(sid)
        except Exception as exc:  # repo away, markdown locked or missing: index unchanged (AK-44)
            logger.warning("Markdown of %s cannot be read now: %s", sid, exc)
            return await self._release(sid, token)

        built = build(kind, doc.get("frontmatter") or {}, doc.get("content") or "", self.s.chunks,
                      fallback_title=item.get("title"))
        for problem in built.problems:  # AK-24: the value stays empty, the stage does not fail
            logger.warning("Invalid metadata in %s (%s), left empty: %s", sid, doc.get("path"), problem)

        entry["progress"] = "schreiben"
        gen = built.generation
        written = False
        try:
            if await self.index.missing([collection]):
                logger.warning("Collection %s missing, %s given back", collection, sid)
                return await self._release(sid, token)
            old = await self.index.generations(collection, sid)
            # full-text chunks first, the head chunk last (at most briefly two head chunks of a source)
            ordered = [c for c in built.chunks if c.kind != HEAD] + [c for c in built.chunks if c.kind == HEAD]
            for i in range(0, len(ordered), self.s.batch_size):  # EC-1: limited chunks per call
                part = ordered[i:i + self.s.batch_size]
                written = True
                await self.index.write(collection, sid, built, part)
                entry["progress"] = f"schreiben {min(i + len(part), len(ordered))}/{len(ordered)}"
            entry["progress"] = "alte Chunks entfernen"
            await self.index.delete(collection, sid, keep=gen)
        except (Unavailable, Rejected) as exc:
            if written and gen not in old:
                await self._cleanup(collection, sid, gen)
            if isinstance(exc, Unavailable):  # AK-42: no failed attempt
                self._weaviate_down(exc)
                return await self._release(sid, token)
            return await self._failed(sid, token, f"Indexieren fehlgeschlagen: {exc}")  # AK-43
        await self._finish(self.registry.done, sid, token)
        self.stats["indexed"] += 1
        self.stats["chunks"] += len(built.chunks)
        logger.info("Indexed %s (%s, %d chunks, generation %s)", sid, kind, len(built.chunks), gen)
        return "done"

    async def _cleanup(self, collection: str, sid: str, gen: str) -> None:
        """Remove the partly written new state; the old complete state stays (AK-43)."""
        try:
            await self.index.delete(collection, sid, only=gen)
        except Exception as exc:  # the next run of the source removes it (other generations are deleted)
            logger.warning("Partly written chunks of %s not removed yet: %s", sid, exc)

    # ---------------------------------------------------------------- reconciliation (PROJ-120 level 9)
    async def index_sources(self) -> dict:
        out = {}
        missing = await self.index.missing(self.s.collections.values())
        if missing:
            raise Unavailable("Collections fehlen: " + ", ".join(missing))
        for kind, collection in self.s.collections.items():
            counts, heads = await self.index.sources(collection)
            out[kind] = {"collection": collection, "sources": sorted(counts), "heads": sorted(heads),
                         "chunks": sum(counts.values())}
        return out

    async def remove_sources(self, source_ids: list[str]) -> list[dict]:
        results = []
        for sid in source_ids:
            slot = self.locks.setdefault(sid, {"lock": asyncio.Lock(), "users": 0})
            slot["users"] += 1
            try:
                async with slot["lock"]:
                    removed = 0
                    for collection in self.s.collections.values():
                        removed += await self.index.delete(collection, sid)
            finally:
                slot["users"] -= 1
                if not slot["users"]:
                    self.locks.pop(sid, None)
            logger.info("Reconciliation: removed %d orphaned chunks of %s", removed, sid)
            results.append({"source_id": sid, "removed": removed})
        return results
