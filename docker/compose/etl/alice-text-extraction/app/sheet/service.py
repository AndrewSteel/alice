"""Sheet music recognition (PROJ-181): the look at new documents, the trial run over the existing ones,
the release and the exclusion. Writes only through the source register, never touches an original."""
from __future__ import annotations

import asyncio
import logging
import posixpath
from dataclasses import dataclass, field
from typing import Callable

from ..errors import ExtractionError
from ..registry import RegistryClient, RegistryConflict, RegistryError, RegistryUnavailable
from ..text import Result, detect_language
from . import content as sc
from .store import RELEASE, SCAN, Store
from .vision import AnswerUnusable, GatewayUnavailable, Preempted, SheetVision, Verdict

logger = logging.getLogger("alice-text-extraction.sheet")

RUN = 900000181  # run id of the rebuild flag (the register does not check it)
FOUND, MISSING, NAS_DOWN = "found", "missing", "nas_down"


@dataclass
class Outcome:
    """What the look at a new document means for its extraction."""
    verdict: Verdict | None = None
    content: str | None = None
    removed: int = 0
    kept: int = 0
    clear: bool = False  # markdown carries `sheet_music` from before but the document is not a sheet any more
    record: dict | None = None  # row for alice.sheet_music_scan, saved after the write
    value: dict = field(default_factory=dict)


class SheetMusic:
    def __init__(self, settings, vision: SheetVision, store: Store | None, registry: RegistryClient, extractor,
                 locate: Callable[[list[str]], tuple[str, str | None]]):
        self.s = settings
        self.vision = vision
        self.store = store
        self.registry = registry
        self.extractor = extractor
        self.locate = locate
        self.scan_paused_until = 0.0
        self.scan_reason = ""
        self.progress = ""

    # ---------------------------------------------------------------- new and changed documents
    async def examine(self, sid: str, file_hash: str | None, path: str, result: Result, src: dict) -> Outcome:
        """Look at a freshly extracted document. Raises GatewayUnavailable / Preempted (wait, no failed attempt)
        or AnswerUnusable (failed attempt). A document that is no sheet gives an Outcome without `verdict`."""
        row = await self.store.get(sid) if self.store else None
        out = Outcome(clear=bool(row and row.get("rewritten_at")))
        if row and row.get("excluded"):
            return out  # excluded for good (AK-22): not shown to the model, nothing recorded
        title = src.get("title")
        if not (result.method in ("ocr", "mixed") or result.music):
            out.record = {"verdict": "no_candidate"}
            return out
        if not result.first_image:
            logger.warning("No page image of %s for the sheet music recognition", sid)
            out.record = {"verdict": "no_candidate"}
            return out
        filename = posixpath.basename(path)
        verdict = await self.vision.look(result.first_image, filename)
        if not verdict.sheet:
            out.record = {"verdict": "not_sheet", "details": {"model": verdict.model, "filename": filename}}
            return out
        extraction_pages = result.ocr_pages
        parts = sc.parts_from_sections(result.sections, result.method, extraction_pages)
        files = sc.file_names(src.get("locations"))
        content, removed, kept = sc.build_content(parts, verdict.info, files or [(filename, path)],
                                                  self.s.sheet_readable_min_ratio)
        out.verdict, out.content, out.removed, out.kept, out.clear = verdict, content, removed, kept, False
        out.value = sc.frontmatter_value(verdict.info, verdict.model)
        out.record = {"verdict": "sheet", "details": {**verdict.info, "model": verdict.model, "filename": filename},
                      "old_title": title, "new_title": sc.preview_title(title, verdict.info, filename),
                      "removed": removed, "kept": kept, "rewritten": True}
        return out

    async def remember(self, sid: str, file_hash: str | None, out: Outcome) -> None:
        """After the markdown was written: keep the result (also the "no sheet" ones, so the trial run skips them)."""
        if not self.store:
            return
        try:
            if out.record:
                await self.store.save(sid, file_hash=file_hash, **out.record)
            elif out.clear:
                await self.store.save(sid, file_hash=file_hash, verdict="not_sheet")
        except Exception as exc:
            logger.warning("Result of the sheet music recognition of %s not saved: %s", sid, exc.__class__.__name__)

    # ---------------------------------------------------------------- trial run
    def _passwords(self, sid: str):
        loop = asyncio.get_running_loop()

        def call():
            return asyncio.run_coroutine_threadsafe(self.registry.pdf_passwords(sid), loop).result(
                self.s.registry_timeout_seconds + 5)
        return call

    async def scan_one(self, doc: dict) -> None:
        """One existing document: nothing is changed, the result goes into the table only."""
        sid, file_hash = doc["source_id"], doc["hash"]
        final = self.s.sheet_scan_attempts
        try:
            d = await self.registry.read_document(sid)
        except (RegistryConflict, RegistryError):
            await self.store.fail(sid, file_hash, "Quell-Markdown nicht lesbar", True, final)
            return
        fm, text = d["frontmatter"], d["content"]
        extraction = fm.get("extraction") if isinstance(fm.get("extraction"), dict) else {}
        paths = [loc["path"] for loc in fm.get("locations") or [] if loc.get("path") and loc.get("present", True)]
        state, path = await asyncio.to_thread(self.locate, paths)
        if state == NAS_DOWN:
            raise GatewayUnavailable("NAS-Freigabe des Originals fehlt")
        if state == MISSING:
            await self.store.fail(sid, file_hash, "Original nicht gefunden", True, final)
            return
        ocr = extraction.get("method") in ("ocr", "mixed")
        try:
            music, image = await asyncio.to_thread(self.extractor.probe, path, self._passwords(sid))
        except (RegistryUnavailable, RegistryError):
            raise
        except (ExtractionError, OSError, ValueError, RuntimeError) as exc:
            await self.store.fail(sid, file_hash, f"Original nicht lesbar ({exc.__class__.__name__})", True, final)
            return
        if not (ocr or music) or image is None:
            await self.store.save(sid, file_hash=file_hash, verdict="no_candidate")
            return
        filename = posixpath.basename(path)
        try:
            verdict = await self.vision.look(image, filename)
        except AnswerUnusable as exc:
            await self.store.fail(sid, file_hash, str(exc), False, final)
            return
        if not verdict.sheet:
            await self.store.save(sid, file_hash=file_hash, verdict="not_sheet",
                                  details={"model": verdict.model, "filename": filename})
            return
        parts = sc.parts_from_markdown(text, fm)
        _, removed, kept = sc.build_content(parts, verdict.info, [], self.s.sheet_readable_min_ratio)
        title = fm.get("title") if isinstance(fm.get("title"), str) else doc.get("title")
        await self.store.save(sid, file_hash=file_hash, verdict="sheet",
                              details={**verdict.info, "model": verdict.model, "filename": filename},
                              old_title=title, new_title=sc.preview_title(title, verdict.info, filename),
                              removed=removed, kept=kept)

    async def run_scan(self, idle: Callable[[], bool]) -> None:
        """Once after the deploy; documents of the new ETL go first (only while the extraction is idle)."""
        await self.store.ensure()
        state = await self.store.state(SCAN)
        if state and state["done_at"]:
            return
        if not state:
            await self.store.start(SCAN)
            logger.info("Trial run of the sheet music recognition started")
        while True:
            try:
                docs = await self.store.open_docs(self.s.sheet_scan_page, self.s.sheet_scan_attempts)
                if not docs:
                    await self.store.finish(SCAN)
                    logger.info("Trial run of the sheet music recognition finished")
                    return
                for doc in docs:
                    while not idle():
                        await asyncio.sleep(self.s.sheet_scan_pause_seconds)
                    await self.scan_one(doc)
                    await asyncio.sleep(0)
                self.scan_reason = ""
            except asyncio.CancelledError:
                raise
            except Preempted:
                await asyncio.sleep(self.s.sheet_scan_pause_seconds)
            except (GatewayUnavailable, RegistryUnavailable, RegistryError) as exc:
                if not self.scan_reason:
                    logger.warning("Trial run of the sheet music recognition waits: %s", exc)
                self.scan_reason = str(exc)
                await asyncio.sleep(self.s.sheet_retry_seconds)
            except Exception:
                logger.exception("Trial run of the sheet music recognition: step failed")
                await asyncio.sleep(self.s.sheet_retry_seconds)

    # ---------------------------------------------------------------- release
    async def scan_done(self) -> bool:
        state = await self.store.state(SCAN)
        return bool(state and state["done_at"])

    async def request_release(self) -> str:
        """'started' | 'already' | 'scan_running'."""
        if not await self.scan_done():
            return "scan_running"
        state = await self.store.state(RELEASE)
        if state:
            return "already"
        await self.store.start(RELEASE)
        return "started"

    async def rewrite(self, row: dict) -> bool:
        """The stored result of the trial run goes into the markdown, without a call to the model (AK-21)."""
        sid = row["source_id"]
        d = await self.registry.read_document(sid)
        fm, text = d["frontmatter"], d["content"]
        if isinstance(fm.get("sheet_music"), dict) and fm["sheet_music"].get("detected"):
            return True  # written before (crash between write and note): nothing to do
        details = row.get("details") or {}
        info = {k: v for k, v in details.items() if k not in ("model", "filename") and isinstance(v, str)}
        extraction = dict(fm.get("extraction") if isinstance(fm.get("extraction"), dict) else {})
        parts = sc.parts_from_markdown(text, fm)
        files = sc.file_names(fm.get("locations")) or [(details.get("filename") or sid, "")]
        content, _, _ = sc.build_content(parts, info, files, self.s.sheet_readable_min_ratio)
        extraction["empty"] = False
        fields = {"extraction": extraction, "sheet_music": sc.frontmatter_value(info, details.get("model", "")),
                  "language": detect_language(content, self.s.language_min_chars)}
        res = await self.registry.write(sid, fields=fields, content=content, batch=True)
        return bool(res)

    async def release_round(self) -> int:
        rows = await self.store.releasable(self.s.sheet_scan_page)
        done = 0
        for row in rows:
            try:
                await self.rewrite(row)
            except (RegistryConflict, RegistryError) as exc:  # locked/missing markdown, deleted source: skip this one
                logger.info("Sheet music %s not rewritten: %s", row["source_id"], exc.__class__.__name__)
                await self.store.fail(row["source_id"], row["file_hash"], "Umschreiben nicht möglich", True,
                                      self.s.sheet_scan_attempts)
                continue
            await self.store.mark_rewritten(row["source_id"])
            done += 1
        return done

    async def run_release(self) -> None:
        """Waits for the release of the admin; without it nothing is rewritten, also not after a restart (AK-24)."""
        await self.store.ensure()
        total = 0
        while True:
            try:
                state = await self.store.state(RELEASE)
                if state and state["done_at"]:
                    return
                if not state:
                    await asyncio.sleep(self.s.sheet_scan_pause_seconds)
                    continue
                n = await self.release_round()
                total += n
                if n == 0:
                    await self.store.finish(RELEASE)
                    logger.info("Release of the sheet music done (%d documents rewritten)", total)
                    return
            except asyncio.CancelledError:
                raise
            except RegistryUnavailable as exc:
                logger.warning("Release of the sheet music waits: %s", exc)
                await asyncio.sleep(self.s.sheet_retry_seconds)
            except Exception:
                logger.exception("Release of the sheet music: step failed")
                await asyncio.sleep(self.s.sheet_retry_seconds)

    # ---------------------------------------------------------------- list, exclusion
    async def listing(self) -> dict:
        scan, release = await self.store.state(SCAN), await self.store.state(RELEASE)
        counts = await self.store.counts(self.s.sheet_scan_attempts)
        items = []
        for r in await self.store.sheets():
            details = r.get("details") or {}
            items.append({"id": r["source_id"], "filename": details.get("filename"), "old_title": r["old_title"],
                          "new_title": r["new_title"], "details": {k: v for k, v in details.items()
                                                                   if k not in ("filename",)},
                          "pages_removed": r["pages_removed"], "pages_kept": r["pages_kept"],
                          "excluded": r["excluded"], "rewritten": r["rewritten_at"] is not None})
        return {"scan": "done" if scan and scan["done_at"] else "running" if scan else "not_started",
                "release": "done" if release and release["done_at"] else "running" if release else "not_requested",
                "counts": counts, "items": items}

    async def exclude(self, sid: str) -> dict:
        """Not a sheet for good. A document already rewritten is extracted again, normally."""
        await self.registry.get_source(sid)  # unknown source: error
        row = await self.store.get(sid)
        await self.store.set_excluded(sid, True)
        back = bool(row and row.get("rewritten_at"))
        if back:
            await self.registry.release_rebuild(RUN, [{"id": sid, "stages": ["extract"]}])
        return {"id": sid, "excluded": True, "extracted_again": back}

    async def include(self, sid: str) -> dict:
        """Exclusion taken back: the document is looked at again (trial run, or extracted again after it)."""
        await self.registry.get_source(sid)
        await self.store.set_excluded(sid, False)
        again = await self.scan_done()
        if again:
            await self.registry.release_rebuild(RUN, [{"id": sid, "stages": ["extract"]}])
        return {"id": sid, "excluded": False, "extracted_again": again}
