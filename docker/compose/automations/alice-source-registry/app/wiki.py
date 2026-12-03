"""Wiki access of the register (PROJ-129): the wiki lives in wiki/ of the source-of-truth repo and, like
the source markdowns, is only ever written here (one process, one lock, every commit has its own paths).

- `wiki_commit`: write/delete files and commit them in one step (all or nothing, journal for crashes), or
  keep them uncommitted for a batch commit (mass runs)
- hand changes below wiki/ are committed under the hand-correction author; they never reset a stage and
  never become `manual` (the wiki is not protected)
"""
from __future__ import annotations

import json
import logging
import re

from .gitrepo import HAND, PIPELINE

logger = logging.getLogger("alice-source-registry")

JOURNAL = ".git/alice-wiki-journal.json"
KEEP = ("wiki/SCHEMA.md", "wiki/README.md")
PATH = re.compile(r"^wiki/[A-Za-z0-9._ \-/]+\.md$")


class WikiPathInvalid(ValueError):
    pass


def check_path(path: str) -> str:
    if not PATH.match(path) or ".." in path.split("/") or "//" in path:
        raise WikiPathInvalid(f"Ungültiger Wiki-Pfad: {path}")
    return path


class WikiMixin:
    # ---------------------------------------------------------------- journal
    def _journal(self) -> dict:
        text = self.repo.read(JOURNAL)
        if not text:
            return {"pending": [], "batched": []}
        try:
            data = json.loads(text)
            return {"pending": list(data.get("pending", [])), "batched": list(data.get("batched", []))}
        except ValueError:
            return {"pending": [], "batched": []}

    def _save_journal(self, data: dict) -> None:
        if data["pending"] or data["batched"]:
            self.repo.write(JOURNAL, json.dumps(data))
        else:
            self.repo.remove(JOURNAL)

    async def wiki_recover(self) -> dict:
        """After a crash: a write that was in flight is reverted (no half written ingest, AK-42); batched
        files that were completely written are committed."""
        async with self.lock:
            data = self._journal()
            if not data["pending"] and not data["batched"]:
                return {"reverted": 0, "committed": 0}
            for p in data["pending"]:
                await self._io(self.repo.restore, p)
            committed = 0
            if data["batched"]:
                await self._io(self.repo.commit, data["batched"],
                               f"rebuild: wiki recovered {len(data['batched'])} files", PIPELINE)
                committed = len(data["batched"])
            await self._io(self._save_journal, {"pending": [], "batched": []})
            logger.warning("Wiki write interrupted: %d files reverted, %d committed", len(data["pending"]), committed)
            return {"reverted": len(data["pending"]), "committed": committed}

    # ---------------------------------------------------------------- hand changes
    def _wiki_batch_paths(self) -> set[str]:
        b = self.batches.get("wiki")
        return {p for ps in b["ids"].values() for p in ps} if b else set()

    async def _wiki_scan_locked(self) -> int:
        """Commit uncommitted changes below wiki/ that are not part of a running batch (AK-46, AK-54)."""
        batched = set(self._journal()["batched"]) | self._wiki_batch_paths()
        paths = [p for p in await self._io(self.repo.wiki_status) if p.endswith(".md") and p not in batched]
        if not paths:
            return 0
        schema = [p for p in paths if p == "wiki/SCHEMA.md"]
        rest = [p for p in paths if p != "wiki/SCHEMA.md"]
        if schema:
            await self._io(self.repo.commit, schema, "manual: wiki/SCHEMA.md", HAND)
        for i in range(0, len(rest), self.s.batch_max_files):
            chunk = rest[i:i + self.s.batch_max_files]
            await self._io(self.repo.commit, chunk, f"manual: wiki {len(chunk)} files", HAND)
        logger.info("Hand changes below wiki/ committed: %d files", len(paths))
        return len(paths)

    async def wiki_scan(self) -> int:
        self.require_available()
        async with self.lock:
            return await self._wiki_scan_locked()

    # ---------------------------------------------------------------- read
    async def wiki_tree(self, scan: bool = True) -> dict:
        """{path: blob id} of every file below wiki/ as it is now; hand changes are committed first
        (`scan=False`: pure read, for the read-only view of PROJ-131)."""
        self.require_available()
        async with self.lock:
            if scan:
                await self._wiki_scan_locked()
            files = await self._io(self.repo.wiki_files)
            blobs = await self._io(self.repo.hash_paths, files)
            return {"files": blobs, "head": await self._io(self.repo.head)}

    async def wiki_read(self, paths: list[str]) -> dict:
        self.require_available()
        out = {}
        async with self.lock:
            for p in paths:
                out[p] = await self._io(self.repo.read, check_path(p))
        return {"files": out}

    # ---------------------------------------------------------------- write
    async def wiki_commit(self, files: dict[str, str | None], message: str, batch: bool = False,
                          key: str = "wiki") -> dict:
        """Write (text) or delete (None) files below wiki/ and commit them as one commit of the pipeline
        author; with `batch` the files are written and committed later in a batch commit."""
        self.require_available()
        paths = sorted(check_path(p) for p in files)
        if not paths:
            return {"commit": None, "files": 0}
        async with self.lock:
            if "wiki" in self.batches and not batch:  # an exact commit must not swallow batched files
                await self._flush_stage("wiki")
                await self._io(self._save_journal, {**self._journal(), "batched": []})
            journal = self._journal()
            await self._io(self._save_journal, {**journal, "pending": paths})
            try:
                for p in paths:
                    if files[p] is None:
                        await self._io(self.repo.remove, p)
                    else:
                        await self._io(self.repo.write, p, files[p])
                if batch:
                    self._add_to_batch("wiki", key, paths)
                    journal["batched"] = sorted({*journal["batched"], *paths})
                    await self._io(self._save_journal, {**journal, "pending": []})
                    if len(self.batches["wiki"]["ids"]) >= self.s.batch_max_files:
                        await self._flush_stage("wiki")
                        await self._io(self._save_journal, {"pending": [], "batched": []})
                    return {"commit": None, "files": len(paths), "batched": True}
                commit = await self._io(self.repo.commit, paths, message, PIPELINE)
            except BaseException:
                for p in paths:
                    try:
                        await self._io(self.repo.restore, p)
                    except Exception:
                        pass
                await self._io(self._save_journal, {**journal, "pending": []})
                raise
            await self._io(self._save_journal, {**journal, "pending": []})
            return {"commit": commit, "files": len(paths), "batched": False}

    async def wiki_flush_done(self) -> None:
        """After a batch commit by `flush_due`: nothing batched any more → clear the journal."""
        if "wiki" not in self.batches and self._journal()["batched"]:
            await self._io(self._save_journal, {**self._journal(), "batched": []})

    async def wiki_reset(self) -> dict:
        """Rebuild from `wiki`: remove everything below wiki/ except SCHEMA.md and README.md in one commit."""
        self.require_available()
        async with self.lock:
            await self._wiki_scan_locked()
            if "wiki" in self.batches:
                await self._flush_stage("wiki")
                await self._io(self._save_journal, {"pending": [], "batched": []})
            tracked = [p for p in await self._io(self.repo.tracked_wiki) if p not in KEEP]
            for p in tracked:
                await self._io(self.repo.remove, p)
            commit = await self._io(self.repo.commit, tracked, "wiki: reset for rebuild", PIPELINE)
            return {"removed": len(tracked), "commit": commit}

    # ---------------------------------------------------------------- listing for the backlog order
    async def stage_ids(self, stage: str, kinds: list[str] | None, after: str | None, limit: int) -> dict:
        """Ids of sources whose `stage` is pending or failed (no claim), for the order of a backlog."""
        async with self.pool.acquire() as con:
            await self._require_stage(con, stage)
            rows = await con.fetch(
                "SELECT ss.source_id FROM alice.source_stages ss JOIN alice.sources s ON s.id = ss.source_id "
                "WHERE ss.stage = $1 AND ss.state IN ('pending', 'failed') "
                "AND ($2::text[] IS NULL OR s.kind = ANY($2::text[])) AND ($3::text IS NULL OR ss.source_id > $3) "
                "ORDER BY ss.source_id LIMIT $4", stage, kinds or None, after, limit)
        return {"ids": [r["source_id"] for r in rows]}
