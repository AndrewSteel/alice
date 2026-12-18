"""Wiki cache: pages parsed from the files of the register (blob ids tell what changed), name lookup,
source → pages, the fixed files (SCHEMA.md, README.md, index pages) and the first start of the stage."""
from __future__ import annotations

import asyncio
import logging
import pathlib
from datetime import datetime

import asyncpg

from . import pages as P

logger = logging.getLogger("alice-wiki-ingest")
TEMPLATES = pathlib.Path(__file__).parent / "templates"
SCHEMA_PATH, README_PATH, START_PATH = "wiki/SCHEMA.md", "wiki/README.md", "wiki/index.md"
LINT_PATH = "wiki/LINT.md"  # report of the nightly lint (PROJ-130): a fixed file, not a page
FIXED = {SCHEMA_PATH, README_PATH, START_PATH, LINT_PATH, *(f"wiki/{f}/index.md" for f in P.TYPES.values())}
UNAVAILABLE = (OSError, asyncio.TimeoutError, asyncpg.PostgresConnectionError, asyncpg.InterfaceError,
               asyncpg.CannotConnectNowError, asyncpg.TooManyConnectionsError)


class Broken:
    def __init__(self, path: str, reason: str, text: str):
        self.path, self.reason, self.text = path, reason, text or ""
        self.title = P.norm(path.rsplit("/", 1)[-1].removesuffix(".md").rsplit("-", 1)[0].replace("-", " "))
        import re
        self.ids = set(re.findall(r"p-[a-z0-9]{10}", self.text))
        self.sources = set(re.findall(r"\b[a-z0-9]{12}\b", self.text))


class WikiStore:
    def __init__(self, registry, language: str):
        self.registry = registry
        self.language = language
        self.blobs: dict[str, str] = {}
        self.pages: dict[str, P.Page] = {}  # page id → page
        self.by_path: dict[str, str] = {}  # path → page id
        self.broken: dict[str, Broken] = {}
        self.texts: dict[str, str] = {}  # fixed files
        self.names: dict[str, set[str]] = {}  # normalized name → page ids
        self.by_source: dict[str, set[str]] = {}
        self.idents: dict[str, set[str]] = {}  # normalized identifier → page ids
        self.lock = asyncio.Lock()  # one writer: refresh → apply → commit

    # ---------------------------------------------------------------- reading
    async def refresh(self) -> bool:
        """Bring the cache in line with the register (hand changes included). True if anything changed."""
        tree = (await self.registry.tree())["files"]
        changed = [p for p, b in tree.items() if self.blobs.get(p) != b]
        gone = [p for p in self.blobs if p not in tree]
        if not changed and not gone:
            return False
        texts = await self.registry.read_files(changed) if changed else {}
        for p in gone:
            self._drop(p)
        for p in changed:
            self._drop(p)
            text = texts.get(p)
            if text is None:
                continue
            if p in FIXED:
                self.texts[p] = text
            elif p.endswith("/index.md") or p == START_PATH:
                pass
            else:
                try:
                    page = P.parse(text, p)
                except P.PageInvalid as exc:
                    logger.warning("Wiki page %s has an invalid frontmatter and is left untouched: %s", p, exc)
                    self.broken[p] = Broken(p, str(exc), text)
                else:
                    page.blob = tree[p]
                    if page.id in self.pages:
                        logger.warning("Wiki page id %s exists twice (%s, %s)", page.id, self.pages[page.id].path, p)
                    self._add(page)
            self.blobs[p] = tree[p]
        for p in gone:
            self.blobs.pop(p, None)
        self._reindex()
        return True

    def merged_target(self, page_id: str) -> str | None:
        """The page that took over `page_id` by a merge through identifier (PROJ-130, `merged_ids`)."""
        for page in self.pages.values():
            if page_id in (page.extra.get("merged_ids") or ()):
                return page.id
        return None

    def _drop(self, path: str) -> None:
        pid = self.by_path.pop(path, None)
        if pid:
            self.pages.pop(pid, None)
        self.broken.pop(path, None)
        self.texts.pop(path, None)

    def _add(self, page: P.Page) -> None:
        self.pages[page.id] = page
        self.by_path[page.path] = page.id

    def _reindex(self) -> None:
        self.names, self.by_source, self.idents = {}, {}, {}
        for page in self.pages.values():
            for i in page.idents:
                self.idents.setdefault(i, set()).add(page.id)
            for n in page.names():
                key = P.norm(n)
                if key:
                    self.names.setdefault(key, set()).add(page.id)
            for s in page.sources:
                self.by_source.setdefault(s, set()).add(page.id)

    def apply_written(self, files: dict[str, str | None], pages: dict[str, P.Page]) -> None:
        """Our own commit: update the cache without reading the files back."""
        for p, text in files.items():
            self._drop(p)
            self.blobs[p] = f"own:{hash(text)}" if text is not None else ""
            if text is None:
                self.blobs.pop(p, None)
            elif p in FIXED:
                self.texts[p] = text
        for page in pages.values():
            self._drop(page.path)
            self._add(page)
        self._reindex()
        self.blobs = {p: b for p, b in self.blobs.items()}

    # ---------------------------------------------------------------- fixed files
    def schema(self) -> str | None:
        """Content of SCHEMA.md; None if missing, empty or unreadable (AK-56)."""
        text = self.texts.get(SCHEMA_PATH)
        return text if text and text.strip() else None

    def template(self, name: str) -> str:
        return (TEMPLATES / name).read_text(encoding="utf-8")

    def structure_files(self) -> dict[str, str]:
        """Files missing or outdated: SCHEMA.md only when absent (never overwritten, AK-55), README.md when
        it differs, start page and index pages when absent (AK-11)."""
        out: dict[str, str] = {}
        if SCHEMA_PATH not in self.blobs:
            out[SCHEMA_PATH] = self.template("SCHEMA.md")
        readme = self.template("README.md")
        if self.texts.get(README_PATH) != readme:
            out[README_PATH] = readme
        for kind in ("start", *P.TYPES):
            path, text = P.render_index(kind, list(self.pages.values()), self.language)
            if path not in self.blobs:
                out[path] = text
        return out

    # ---------------------------------------------------------------- state of the stage
    async def ensure_structure(self) -> dict:
        async with self.lock:
            await self.refresh()
            files = self.structure_files()
            if files:
                await self.registry.commit(files, "wiki: init structure")
                for p, text in files.items():
                    self.texts[p] = text
                    self.blobs[p] = f"own:{hash(text)}"
            return files


class StageState:
    """First start of the stage in PostgreSQL (alice.wiki_state): work due before it is the backlog."""

    def __init__(self, dsn: str, pool=None):
        self.dsn, self.pool = dsn, pool

    async def connect(self):
        if self.pool is None:
            self.pool = await asyncpg.create_pool(dsn=self.dsn, min_size=0, max_size=2, command_timeout=30)
        return self.pool

    async def close(self) -> None:
        if self.pool is not None:
            await self.pool.close()

    async def first_start(self) -> datetime:
        pool = await self.connect()
        async with pool.acquire() as con:
            await con.execute("INSERT INTO alice.wiki_state (id) VALUES (1) ON CONFLICT DO NOTHING")
            return await con.fetchval("SELECT first_start FROM alice.wiki_state WHERE id = 1")

    async def context_overflow_ids(self) -> list[str]:
        """Sources whose `wiki` stage failed because the request exceeded the context window (AK-65)."""
        pool = await self.connect()
        async with pool.acquire() as con:
            rows = await con.fetch(
                "SELECT source_id FROM alice.source_stages WHERE stage = 'wiki' "
                "AND state IN ('failed', 'failed_permanent') "
                "AND last_error ILIKE '%exceeds the available context size%' ORDER BY source_id")
        return [r["source_id"] for r in rows]
