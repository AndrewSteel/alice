"""Result per source of the sheet music recognition (table alice.sheet_music_scan, PROJ-181)."""
from __future__ import annotations

import json

SCAN, RELEASE = "sheet_music_scan", "sheet_music_release"  # markers in alice.text_extraction_state

DDL = """
CREATE TABLE IF NOT EXISTS alice.text_extraction_state (name TEXT PRIMARY KEY, cursor TEXT, done_at TIMESTAMPTZ,
    started_at TIMESTAMPTZ NOT NULL DEFAULT NOW());
CREATE TABLE IF NOT EXISTS alice.sheet_music_scan (
    source_id VARCHAR(12) PRIMARY KEY, file_hash VARCHAR(128),
    verdict TEXT CHECK (verdict IN ('sheet', 'not_sheet', 'no_candidate')), details JSONB, old_title TEXT,
    new_title TEXT, pages_removed INTEGER, pages_kept INTEGER, excluded BOOLEAN NOT NULL DEFAULT FALSE,
    attempts INTEGER NOT NULL DEFAULT 0, last_error TEXT, scanned_at TIMESTAMPTZ, rewritten_at TIMESTAMPTZ,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW())
"""

# documents still to look at: no result, another hash than the original now, or an unusable answer with attempts left
OPEN = """
FROM alice.sources s
JOIN alice.source_stages ss ON ss.source_id = s.id AND ss.stage = 'extract' AND ss.state = 'done'
LEFT JOIN alice.sheet_music_scan r ON r.source_id = s.id
WHERE s.kind = 'document' AND NOT s.deleted
  AND (r.source_id IS NULL OR (NOT r.excluded AND (r.file_hash IS DISTINCT FROM s.hash
                                                   OR (r.verdict IS NULL AND r.attempts < $1))))
"""
SHEETS = """
FROM alice.sheet_music_scan r JOIN alice.sources s ON s.id = r.source_id
WHERE r.verdict = 'sheet' AND r.file_hash = s.hash AND NOT s.deleted
"""


def _row(rec) -> dict | None:
    if rec is None:
        return None
    row = dict(rec)
    if isinstance(row.get("details"), str):
        row["details"] = json.loads(row["details"])
    return row


class Store:
    def __init__(self, pool):
        self.pool = pool

    async def ensure(self) -> None:
        async with self.pool.acquire() as con:
            for stmt in DDL.split(";"):
                if stmt.strip():
                    await con.execute(stmt)

    async def get(self, sid: str) -> dict | None:
        async with self.pool.acquire() as con:
            return _row(await con.fetchrow("SELECT * FROM alice.sheet_music_scan WHERE source_id = $1", sid))

    async def save(self, sid: str, *, file_hash: str | None, verdict: str, details: dict | None = None,
                   old_title: str | None = None, new_title: str | None = None, removed: int | None = None,
                   kept: int | None = None, rewritten: bool = False) -> None:
        """Result of a look at the document; `excluded` stays as it is. `rewritten`: the markdown carries it."""
        async with self.pool.acquire() as con:
            await con.execute(
                """
                INSERT INTO alice.sheet_music_scan (source_id, file_hash, verdict, details, old_title, new_title,
                    pages_removed, pages_kept, attempts, last_error, scanned_at, rewritten_at, updated_at)
                VALUES ($1, $2, $3, $4::jsonb, $5, $6, $7, $8, 0, NULL, NOW(),
                        CASE WHEN $9 THEN NOW() END, NOW())
                ON CONFLICT (source_id) DO UPDATE SET file_hash = $2, verdict = $3, details = $4::jsonb,
                    old_title = $5, new_title = $6, pages_removed = $7, pages_kept = $8, attempts = 0,
                    last_error = NULL, scanned_at = NOW(), rewritten_at = CASE WHEN $9 THEN NOW() END,
                    updated_at = NOW()
                """, sid, file_hash, verdict, json.dumps(details) if details is not None else None, old_title,
                new_title, removed, kept, rewritten)

    async def fail(self, sid: str, file_hash: str | None, error: str, final: bool, max_attempts: int) -> None:
        """Unusable answer or unreadable original: one more failed attempt (`final`: no more attempts)."""
        async with self.pool.acquire() as con:
            await con.execute(
                """
                INSERT INTO alice.sheet_music_scan (source_id, file_hash, attempts, last_error, updated_at)
                VALUES ($1, $2, CASE WHEN $4 THEN $5 ELSE 1 END, $3, NOW())
                ON CONFLICT (source_id) DO UPDATE SET
                    attempts = CASE WHEN $4 THEN $5 WHEN alice.sheet_music_scan.file_hash IS NOT DISTINCT FROM $2
                                    THEN alice.sheet_music_scan.attempts + 1 ELSE 1 END,
                    file_hash = $2, verdict = NULL, details = NULL, last_error = $3, updated_at = NOW()
                """, sid, file_hash, error[:500], final, max_attempts)

    async def set_excluded(self, sid: str, flag: bool) -> None:
        """Excluding keeps everything else. Taking it back voids the old result: the document is looked at again."""
        async with self.pool.acquire() as con:
            if flag:
                await con.execute("INSERT INTO alice.sheet_music_scan (source_id, excluded) VALUES ($1, TRUE) "
                                  "ON CONFLICT (source_id) DO UPDATE SET excluded = TRUE, updated_at = NOW()", sid)
            else:
                await con.execute("UPDATE alice.sheet_music_scan SET excluded = FALSE, file_hash = NULL, "
                                  "verdict = NULL, details = NULL, attempts = 0, updated_at = NOW() "
                                  "WHERE source_id = $1", sid)

    async def mark_rewritten(self, sid: str) -> None:
        async with self.pool.acquire() as con:
            await con.execute("UPDATE alice.sheet_music_scan SET rewritten_at = NOW(), updated_at = NOW() "
                              "WHERE source_id = $1", sid)

    async def open_docs(self, limit: int, max_attempts: int) -> list[dict]:
        async with self.pool.acquire() as con:
            rows = await con.fetch(f"SELECT s.id AS source_id, s.hash, s.title {OPEN} "
                                   "ORDER BY COALESCE(r.attempts, 0), s.id LIMIT $2", max_attempts, limit)
        return [dict(r) for r in rows]

    async def counts(self, max_attempts: int) -> dict:
        async with self.pool.acquire() as con:
            opened = await con.fetchval(f"SELECT count(*) {OPEN}", max_attempts)
            rec = await con.fetchrow(
                """
                SELECT count(*) FILTER (WHERE r.verdict IN ('sheet', 'not_sheet')) AS candidates_checked,
                       count(*) FILTER (WHERE r.verdict = 'sheet') AS sheet_music,
                       count(*) FILTER (WHERE r.verdict = 'sheet' AND r.rewritten_at IS NOT NULL) AS rewritten,
                       count(*) FILTER (WHERE r.verdict IS NULL AND NOT r.excluded AND r.attempts >= $1) AS failed
                FROM alice.sheet_music_scan r JOIN alice.sources s ON s.id = r.source_id
                WHERE r.file_hash = s.hash AND NOT s.deleted
                """, max_attempts)
            excluded_all = await con.fetchval("SELECT count(*) FROM alice.sheet_music_scan WHERE excluded")
        out = {k: int(v) for k, v in dict(rec).items()}
        out["open"] = int(opened)
        out["excluded"] = int(excluded_all)
        return out

    async def sheets(self) -> list[dict]:
        """All recognised sheets with a valid result, excluded ones included (they can be taken back)."""
        async with self.pool.acquire() as con:
            rows = await con.fetch(f"SELECT r.* {SHEETS} ORDER BY r.source_id")
        return [_row(r) for r in rows]

    async def releasable(self, limit: int) -> list[dict]:
        async with self.pool.acquire() as con:
            rows = await con.fetch(
                f"SELECT r.* {SHEETS} AND NOT r.excluded AND r.rewritten_at IS NULL "
                "AND EXISTS (SELECT 1 FROM alice.source_stages ss WHERE ss.source_id = s.id AND ss.stage = 'extract' "
                "AND ss.state = 'done') ORDER BY r.source_id LIMIT $1", limit)
        return [_row(r) for r in rows]

    async def state(self, name: str) -> dict | None:
        async with self.pool.acquire() as con:
            rec = await con.fetchrow("SELECT name, done_at, started_at FROM alice.text_extraction_state "
                                     "WHERE name = $1", name)
        return dict(rec) if rec else None

    async def start(self, name: str) -> None:
        async with self.pool.acquire() as con:
            await con.execute("INSERT INTO alice.text_extraction_state (name) VALUES ($1) ON CONFLICT DO NOTHING", name)

    async def finish(self, name: str) -> None:
        async with self.pool.acquire() as con:
            await con.execute("UPDATE alice.text_extraction_state SET done_at = COALESCE(done_at, NOW()) "
                              "WHERE name = $1", name)
