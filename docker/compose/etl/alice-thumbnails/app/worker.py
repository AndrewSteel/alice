"""Work loop of the stage `thumbnail` (PROJ-126).

claim (new sources before the backlog) → original resp. mail markdown → rendering in a child process with a
time limit → atomic write to the storage folder → done. At most `concurrency` sources at the same time.
"""
from __future__ import annotations

import asyncio
import logging
import os
import time
from datetime import datetime

from . import formats
from .config import Settings
from .errors import PROTECTED, PermanentError, TransientError
from .registry import (THUMBNAIL, RegistryClient, RegistryConflict, RegistryError, RegistryKeyProblem, RegistryNotFound,
                       RegistryUnavailable)
from .storage import Storage

logger = logging.getLogger("alice-thumbnails")

FOUND, MISSING, NAS_DOWN = "found", "missing", "nas_down"


class Paused(Exception):
    """Work given back without a failed attempt."""


class Thumbnailer:
    stage = THUMBNAIL

    def __init__(self, settings: Settings, registry: RegistryClient, store, storage: Storage, renderer):
        self.s = settings
        self.registry = registry
        self.store = store
        self.storage = storage
        self.renderer = renderer  # async (job: dict) -> JPEG bytes
        self.cutoff: datetime | None = None
        self.active: dict[str, dict] = {}
        self.registry_down_since: float | None = None
        self.registry_reason = ""
        self.repo_paused_reason = ""
        self.db_down_since: float | None = None
        self.db_reason = ""
        self.nas_paused_until = 0.0
        self.nas_reason = ""
        self.storage_reason = ""
        self.storage_paused_until = 0.0
        self.last_tick = time.monotonic()
        self.stats = {"done": 0, "failed": 0, "failed_permanent": 0, "released": 0}

    # ---------------------------------------------------------------- health
    def health(self) -> tuple[list[str], list[str]]:
        errors, warnings = [], []
        for since, reason in ((self.registry_down_since, self.registry_reason), (self.db_down_since, self.db_reason)):
            if since is not None:
                (errors if time.monotonic() - since >= self.s.registry_grace_seconds else warnings).append(
                    f"pausiert: {reason}")
        if time.monotonic() - self.last_tick > max(120.0, 3 * self.s.poll_seconds):
            errors.append("Arbeitsschleife läuft nicht")
        reason = self.storage.probe()
        if reason:
            errors.append(reason)
        if self.repo_paused_reason:
            warnings.append(f"Register pausiert: {self.repo_paused_reason}")
        if self.nas_paused_until > time.monotonic():
            warnings.append(f"NAS nicht erreichbar, pausiert: {self.nas_reason}")
        return errors, warnings

    def _registry_down(self, exc: Exception) -> None:
        if self.registry_down_since is None:
            self.registry_down_since = time.monotonic()
            logger.warning("Source register unavailable, paused: %s", exc)
        self.registry_reason = str(exc)

    def _registry_up(self) -> None:
        if self.registry_down_since is not None:
            logger.info("Source register reachable again, continuing")
        self.registry_down_since = None
        self.registry_reason = ""

    async def boundary(self) -> datetime | None:
        """Time of the first start (backlog boundary), loaded once."""
        if self.cutoff is None:
            try:
                self.cutoff = await self.store.first_start()
                if self.db_down_since is not None:
                    logger.info("PostgreSQL reachable again")
                self.db_down_since, self.db_reason = None, ""
                logger.info("Backlog = sources registered before %s", self.cutoff.isoformat())
            except Exception as exc:
                if self.db_down_since is None:
                    self.db_down_since = time.monotonic()
                    logger.warning("PostgreSQL unavailable, paused: %s", exc)
                self.db_reason = f"PostgreSQL nicht erreichbar ({exc.__class__.__name__})"
        return self.cutoff

    def _claimed(self, res: dict) -> list[dict] | None:
        """Items of a claim answer; None while the register is paused (repo unavailable)."""
        if res.get("paused"):
            if self.repo_paused_reason != res.get("reason"):
                logger.warning("Register paused (%s); waiting", res.get("reason"))
            self.repo_paused_reason = res.get("reason") or "pausiert"
            return None
        self.repo_paused_reason = ""
        return res.get("items") or []

    async def claim(self, free: int) -> list[dict]:
        """New sources first, then the backlog (AK-22)."""
        cutoff = await self.boundary()
        if cutoff is None:
            return []
        items: list[dict] = []
        try:
            got = self._claimed(await self.registry.claim(self.stage, free, since=cutoff))
            if got is None:
                return []
            items += got
            if len(items) < free:
                items += self._claimed(await self.registry.claim(self.stage, free - len(items), before=cutoff)) or []
        except (RegistryUnavailable, RegistryError, RegistryNotFound) as exc:
            self._registry_down(exc)
            return items
        self._registry_up()
        return items

    # ---------------------------------------------------------------- loop
    def _reap(self) -> None:
        for sid in [s for s, a in self.active.items() if a["task"].done()]:
            self.active.pop(sid)

    async def wait_idle(self) -> None:
        tasks = [a["task"] for a in self.active.values()]
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self._reap()

    async def stop(self) -> None:
        for a in self.active.values():
            a["task"].cancel()
        await self.wait_idle()

    async def step(self) -> int:
        self._reap()
        free = self.s.concurrency - len(self.active)
        if free <= 0:  # AK-21
            await asyncio.wait([a["task"] for a in self.active.values()], timeout=self.s.poll_seconds,
                               return_when=asyncio.FIRST_COMPLETED)
            return 0
        for until in (self.nas_paused_until, self.storage_paused_until):
            if until > time.monotonic():
                await asyncio.sleep(min(self.s.poll_seconds, until - time.monotonic()))
                return 0
        items = await self.claim(free)
        for item in items:
            entry = {"started": time.time(), "title": item.get("title"), "kind": item.get("kind")}
            entry["task"] = asyncio.create_task(self.process(item))
            self.active[item["source_id"]] = entry
        if not items:
            await asyncio.sleep(self.s.poll_seconds)
        return len(items)

    async def run(self) -> None:
        try:
            removed = await asyncio.to_thread(self.storage.cleanup, 2 * self.s.timeout_seconds + 60)
            if removed:
                logger.info("Removed %d temporary file(s) left behind in the storage folder", removed)
        except OSError as exc:
            logger.warning("Storage folder not readable at start: %s", exc)
        while True:
            self.last_tick = time.monotonic()
            try:
                await self.step()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Work loop step failed")
                await asyncio.sleep(self.s.poll_seconds)

    # ---------------------------------------------------------------- originals on the NAS
    def _share(self, path: str) -> str | None:
        root = self.s.nas_root.rstrip("/")
        if not path.startswith(root + "/"):
            return None
        first = path[len(root) + 1:].split("/", 1)[0]
        return f"{root}/{first}" if first else None

    def _share_reachable(self, path: str) -> bool:
        share = self._share(path)
        if share is None:  # outside the NAS root: judge by the parent folder
            return os.path.isdir(os.path.dirname(path))
        try:
            return os.path.isdir(share) and bool(os.listdir(share))  # an empty mount point = share missing
        except OSError:
            return False

    def find(self, paths: list[str]) -> tuple[str, str | None]:
        """First readable location (EC-8); otherwise NAS_DOWN if a share is missing, else MISSING."""
        for p in paths:
            if os.path.isfile(p) and os.access(p, os.R_OK):
                return FOUND, p
        if any(not self._share_reachable(p) for p in paths):
            return NAS_DOWN, None
        return MISSING, None

    async def not_found(self, sid: str, token: str, state: str) -> str:
        """AK-18: no failed attempt; the file detection (PROJ-116) decides whether the source is gone."""
        if state == NAS_DOWN:
            self.nas_reason = "Freigabe des Originals fehlt"
            if self.nas_paused_until <= time.monotonic():
                logger.warning("NAS share of %s not reachable; work released, pausing for %ss", sid,
                               self.s.nas_retry_seconds)
            self.nas_paused_until = time.monotonic() + self.s.nas_retry_seconds
            return await self.release(sid, token)
        logger.info("Original of %s not found although the share is reachable; released", sid)
        return await self.release(sid, token, self.s.missing_retry_seconds)

    # ---------------------------------------------------------------- results
    async def _finish(self, call, *args) -> bool:
        try:
            await call(*args)
            return True
        except RegistryConflict as exc:  # taken back meanwhile (e.g. hand correction of a mail, EC-9)
            logger.info("Result of %s not taken: %s", args[0], exc)
        except Exception as exc:  # the register takes the stage back after its timeout (PROJ-115)
            logger.warning("Could not report the result of %s to the register: %s", args[0], exc)
        return False

    async def release(self, sid: str, token: str, delay: float = 0) -> str:
        await self._finish(self.registry.release, sid, self.stage, token, int(delay))
        self.stats["released"] += 1
        return "released"

    async def failed(self, sid: str, token: str, error: str) -> str:
        logger.warning("Thumbnail of %s failed (retry by backoff): %s", sid, error)
        await self._finish(self.registry.fail, sid, self.stage, token, error[:1000], False)
        self.stats["failed"] += 1
        return "failed"

    async def failed_permanent(self, sid: str, token: str, error: str) -> str:
        logger.warning("Thumbnail of %s failed permanently: %s", sid, error)
        await self._finish(self.registry.fail, sid, self.stage, token, error[:1000], True)
        self.stats["failed_permanent"] += 1
        return "failed_permanent"

    async def done(self, sid: str, token: str) -> str:
        if await self._finish(self.registry.done, sid, self.stage, token):
            self.stats["done"] += 1
            return "done"
        return "released"

    async def heartbeat(self, sid: str, token: str) -> None:
        while True:
            await asyncio.sleep(self.s.heartbeat_seconds)
            try:
                await self.registry.heartbeat(sid, self.stage, token)
            except RegistryConflict:
                logger.warning("Claim of %s lost (taken back by the register)", sid)
                return
            except Exception as exc:
                logger.warning("Heartbeat for %s failed: %s", sid, exc)

    # ---------------------------------------------------------------- one source
    async def process(self, item: dict) -> str:
        sid, token = item["source_id"], item["token"]
        hb = asyncio.create_task(self.heartbeat(sid, token))
        try:
            return await self._process(item)
        except Paused:
            return "released"
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.exception("Unexpected error for %s", sid)
            return await self.failed(sid, token, f"Unerwarteter Fehler: {exc.__class__.__name__}: {exc}"[:500])
        finally:
            hb.cancel()

    async def _storage_problem(self, sid: str, token: str, reason: str) -> str:
        """EC-10: storage folder missing, not writable or full → back without a failed attempt, pause."""
        if self.storage_paused_until <= time.monotonic():
            logger.warning("Storage folder problem (%s); work released, pausing for %ss", reason,
                           self.s.nas_retry_seconds)
        self.storage_reason = reason
        self.storage_paused_until = time.monotonic() + self.s.nas_retry_seconds
        return await self.release(sid, token)

    async def _render(self, sid: str, job: dict) -> bytes:
        """Render; a PDF that needs a password is tried again with the stored passwords (PROJ-155)."""
        try:
            return await self.renderer(job)
        except PermanentError as exc:
            if job["way"] != formats.PDF or str(exc) != PROTECTED:
                raise
        try:
            passwords = await self.registry.pdf_passwords(sid)
        except RegistryKeyProblem:
            logger.warning("PDF password list not readable (key missing or wrong) for %s", sid)
            raise TransientError(PROTECTED) from None  # not final: works again once the key is fixed (EC-8)
        except RegistryError:
            raise RegistryUnavailable("register error") from None
        if not passwords:
            raise PermanentError(PROTECTED)
        job["passwords"] = passwords  # the runner notes the fitting entry as job["password_id"]
        try:
            return await self.renderer(job)
        finally:
            job.pop("passwords", None)

    async def _process(self, item: dict) -> str:
        sid, token, kind = item["source_id"], item["token"], item.get("kind")
        reason = await asyncio.to_thread(self.storage.probe)
        if reason:
            return await self._storage_problem(sid, token, reason)

        paths: list[str] = []
        if kind == "email":
            try:  # AK-11: only the mail markdown, through the register
                doc = await self.registry.read_document(sid)
            except (RegistryUnavailable, RegistryConflict, RegistryNotFound, RegistryError) as exc:
                logger.warning("Mail markdown of %s cannot be read now: %s", sid, exc)
                return await self.release(sid, token, 60)
            fm = doc.get("frontmatter") or {}
            title = fm.get("title") if isinstance(fm.get("title"), str) else (item.get("title") or "")
            job = {"way": formats.MAIL, "title": title, "content": doc.get("content") or ""}
        else:
            try:
                src = await self.registry.get_source(sid)
            except Exception as exc:
                logger.warning("Source %s could not be read from the register: %s", sid, exc)
                return await self.release(sid, token, 60)
            paths = [loc["path"] for loc in src.get("locations", []) if loc.get("present") and loc.get("path")]
            state, path = await asyncio.to_thread(self.find, paths)
            if state != FOUND:
                return await self.not_found(sid, token, state)
            ext = formats.extension(path)
            way = formats.way(kind or "", ext)
            if way is None:  # AK-14
                return await self.failed_permanent(sid, token, f"Format nicht unterstützt (.{ext or '?'})")
            job = {"way": way, "ext": ext, "input": path}

        try:
            jpeg = await self._render(sid, job)
        except RegistryUnavailable as exc:  # only the password list is missing: nothing counts as failed
            logger.warning("PDF passwords of %s not available now: %s", sid, exc.__class__.__name__)
            return await self.release(sid, token, 60)
        except (PermanentError, TransientError) as exc:
            if paths:  # the original may have vanished meanwhile (NAS gone): not the file's fault (AK-18)
                state, _ = await asyncio.to_thread(self.find, paths)
                if state != FOUND:
                    return await self.not_found(sid, token, state)
            if isinstance(exc, PermanentError):
                return await self.failed_permanent(sid, token, str(exc))
            return await self.failed(sid, token, str(exc))

        try:
            await asyncio.to_thread(self.storage.put, sid, jpeg)
        except OSError as exc:
            return await self._storage_problem(sid, token, f"Schreiben fehlgeschlagen ({exc.strerror or exc})")
        self.storage_reason = ""
        if job.get("password_id") is not None:
            try:
                await self.registry.pdf_password_used(sid, job["password_id"])
            except Exception as exc:  # only the counter is missing
                logger.warning("Could not report the used PDF password of %s: %s", sid, exc.__class__.__name__)
        logger.info("Thumbnail of %s (%s) written", sid, job["way"])
        return await self.done(sid, token)
