"""One-time re-read of the existing OCR documents (PROJ-117, rotated scans and Chinese documents).

Documents with `extraction.method` ocr or mixed are read once more after each change of the page reading
(first: orientation and script, second: comparison of both positions).
Once after the deploy their `extract` stage goes back to pending as flagged register work: the register
hands it out after all new documents and writes it in batch commits. Only `extract` is reset; the later
stages follow only if the content changes (the register resets them on a content change). A marker in
the database keeps a restart from doing it twice, its cursor lets an interrupted release continue.
"""
from __future__ import annotations

import asyncio
import logging

from .config import Settings
from .registry import RegistryClient, RegistryConflict, RegistryError, RegistryUnavailable

logger = logging.getLogger("alice-text-extraction.reread")

MARKER = "reread_ocr_orientation_compare"  # second re-read (2026-12-28): after the comparison of both positions
OLD_MARKER = "reread_ocr_orientation"  # first re-read; superseded, a pending first one is not run on top
RUN = 900000117  # run id of the release flag (the register does not check it; etl-rebuild counts from 1)
METHODS = ("ocr", "mixed")


class Reread:
    def __init__(self, settings: Settings, registry: RegistryClient, pool):
        self.s = settings
        self.registry = registry
        self.pool = pool
        self.state = "unknown"  # unknown → running → done
        self.released = 0

    async def run(self) -> None:
        """Until done; register or database not available → try again after a pause."""
        while self.state != "done":
            try:
                await self.once()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning("Re-read not finished yet: %s", exc.__class__.__name__)
            if self.state != "done":
                await asyncio.sleep(self.s.reread_pause_seconds)

    def wanted(self, doc: dict) -> bool:
        fm = doc.get("frontmatter") or {}
        if (fm.get("extraction") or {}).get("method") not in METHODS:
            return False
        return "content" not in (fm.get("manual") or [])

    async def once(self) -> None:
        async with self.pool.acquire() as con:
            await con.execute("CREATE TABLE IF NOT EXISTS alice.text_extraction_state (name TEXT PRIMARY KEY, "
                              "cursor TEXT, done_at TIMESTAMPTZ, started_at TIMESTAMPTZ NOT NULL DEFAULT NOW())")
            await con.execute("UPDATE alice.text_extraction_state SET done_at = COALESCE(done_at, NOW()) "
                              "WHERE name = $1", OLD_MARKER)
            row = await con.fetchrow("SELECT cursor, done_at FROM alice.text_extraction_state WHERE name = $1", MARKER)
            if row and row["done_at"]:
                self.state = "done"
                return
            if not row:
                await con.execute("INSERT INTO alice.text_extraction_state (name) VALUES ($1) ON CONFLICT DO NOTHING",
                                  MARKER)
            cursor = row["cursor"] if row else None
            self.state = "running"
            while True:
                # done documents only: deleted sources and `failed_permanent` stay untouched
                ids = [r["source_id"] for r in await con.fetch(
                    "SELECT ss.source_id FROM alice.source_stages ss JOIN alice.sources s ON s.id = ss.source_id "
                    "WHERE ss.stage = 'extract' AND ss.state = 'done' AND s.kind = 'document' AND NOT s.deleted "
                    "AND ($1::text IS NULL OR ss.source_id > $1) ORDER BY ss.source_id LIMIT $2",
                    cursor, self.s.reread_page)]
                if not ids:
                    break
                chosen = []
                for sid in ids:
                    try:
                        if self.wanted(await self.registry.read_document(sid)):
                            chosen.append(sid)
                    except (RegistryConflict, RegistryError):  # markdown locked/missing: not ours to touch
                        continue
                if chosen:
                    await self.registry.release_rebuild(RUN, [{"id": i, "stages": ["extract"]} for i in chosen])
                    self.released += len(chosen)
                cursor = ids[-1]
                await con.execute("UPDATE alice.text_extraction_state SET cursor = $2 WHERE name = $1", MARKER, cursor)
            await con.execute("UPDATE alice.text_extraction_state SET done_at = NOW() WHERE name = $1", MARKER)
        self.state = "done"
        logger.info("Re-read of OCR documents released (%d sources)", self.released)
