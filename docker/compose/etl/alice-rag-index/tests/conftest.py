"""
Shared fixtures.

End-to-end environment: the real register code (alice-source-registry, loaded in-process) with the
throwaway PostgreSQL (TEST_POSTGRES_DSN, set by scripts/test-services.sh) and a temporary git repo;
the rag worker talks to the register over its HTTP interface (ASGI transport). Weaviate is replaced by
`FakeIndex` (same interface as app.index.Index, errors can be injected); tests against a real Weaviate
are in test_weaviate_live.py (TEST_WEAVIATE_URL). No LLM: extraction and classification results are
written through the register like the stage services do.
"""
from __future__ import annotations

import importlib.util
import os
import pathlib
import subprocess
import sys
from datetime import datetime, timezone

import httpx
import pytest

from app.config import Settings
from app.index import Rejected, Unavailable, chunk_id
from app.registry import RegistryClient
from app.source import HEAD
from app.store import Store
from app.worker import Worker

DSN = os.environ.get("TEST_POSTGRES_DSN")
REGISTRY_DIR = pathlib.Path(__file__).resolve().parents[2] / "alice-source-registry" / "app"
NOV = datetime(2026, 11, 5, 10, 0, tzinfo=timezone.utc)
COLLECTIONS = {"document": "DocumentChunk", "email": "EmailChunk", "image": "ImageChunk"}


def load_registry():
    if "registry_app" not in sys.modules:
        spec = importlib.util.spec_from_file_location("registry_app", REGISTRY_DIR / "__init__.py",
                                                      submodule_search_locations=[str(REGISTRY_DIR)])
        mod = importlib.util.module_from_spec(spec)
        sys.modules["registry_app"] = mod
        spec.loader.exec_module(mod)
    import registry_app.config as rconfig
    import registry_app.main as rmain
    import registry_app.markdown as rmd
    import registry_app.service as rservice
    return rmain, rconfig, rservice, rmd


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), "-c", "safe.directory=*", *args], capture_output=True,
                          text=True, check=True).stdout


class FakeIndex:
    """In-memory stand-in for app.index.Index: objects per collection by id.
    `down`: every call raises Unavailable. `reject_after`: the n-th write call (0-based) raises Rejected.
    `on_write`: awaited before each write (e.g. to stop the service mid-replacement)."""

    def __init__(self, collections=COLLECTIONS):
        self.data: dict[str, dict[str, dict]] = {c: {} for c in collections.values()}
        self.down = False
        self.reject_after: int | None = None
        self.writes = 0
        self.on_write = None
        self.max_batch = 0
        self.known: set[str] = set()

    def _check(self):
        if self.down:
            raise Unavailable("Weaviate nicht erreichbar: ConnectError")

    async def close(self):
        pass

    async def ping(self):
        self._check()

    async def missing(self, collections):
        self._check()
        return [c for c in collections if c not in self.data]

    def objects(self, collection, source_id=None):
        return [o for o in self.data[collection].values() if source_id is None or o["source_id"] == source_id]

    async def generations(self, collection, source_id):
        self._check()
        out = {}
        for o in self.objects(collection, source_id):
            out[o["generation"]] = out.get(o["generation"], 0) + 1
        return out

    async def sources(self, collection):
        self._check()
        counts, heads = {}, set()
        for o in self.objects(collection):
            counts[o["source_id"]] = counts.get(o["source_id"], 0) + 1
            if o["chunk_kind"] == HEAD:
                heads.add(o["source_id"])
        return counts, heads

    async def write(self, collection, source_id, built, chunks, now=None):
        self._check()
        if self.on_write:
            await self.on_write(self.writes)
        n, self.writes = self.writes, self.writes + 1
        if self.reject_after is not None and n >= self.reject_after:
            raise Rejected("Weaviate hat 1 Chunk(s) abgelehnt: test rejection")
        self.max_batch = max(self.max_batch, len(chunks))
        gen = built.generation
        for c in chunks:
            props = {**built.metadata, "text": c.text, "source_id": source_id, "chunk_kind": c.kind,
                     "chunk_index": c.index, "page_type": c.page_type, "page": c.page, "page_number": c.page_number,
                     "generation": gen, "indexed_at": "now"}
            if built.kind == "image":
                props["section"] = c.section
            self.data[collection][chunk_id(collection, source_id, gen, c.index)] = {
                k: v for k, v in props.items() if v is not None}

    async def delete(self, collection, source_id, *, keep=None, only=None):
        self._check()
        gone = [i for i, o in self.data[collection].items() if o["source_id"] == source_id
                and (keep is None or o["generation"] != keep) and (only is None or o["generation"] == only)]
        for i in gone:
            del self.data[collection][i]
        return len(gone)


@pytest.fixture
def settings():
    s = Settings(registry_url="http://registry", postgres_dsn=DSN or "", concurrency=2, poll_seconds=0.01,
                 heartbeat_seconds=30, weaviate_retry_seconds=0, batch_size=50)
    return s


class Env:
    async def register(self, title="scan.pdf", kind="document", parents=None, location=None, captured=NOV):
        self.counter += 1
        loc = location or {"path": f"/mnt/nas/share/{self.counter}-{title}"}
        res = await self.reg.register(kind=kind, hash=f"sha256:{self.counter:016d}", title=title, location=loc,
                                      size=1, modified=captured, captured=captured, parents=parents, complete=True)
        return res["id"]

    async def _claim(self, stage, sid, kind):
        items = (await self.reg.claim(stage, 100, [kind]))["items"]
        token = None
        for it in items:
            if it["source_id"] == sid:
                token = it["token"]
            else:
                await self.reg.release(it["source_id"], stage, it["token"])
        assert token, f"{stage} of {sid} not claimable"
        return token

    async def stage_write(self, sid, stage, kind, *, fields=None, content=None, fail_permanent=False):
        tok = await self._claim(stage, sid, kind)
        if fail_permanent:
            await self.reg.fail(sid, stage, tok, "kaputt", permanent=True)
            return
        res = await self.reg.write_document(sid, stage=stage, token=tok, fields=fields or {}, content=content)
        assert not res.get("discarded")
        await self.reg.complete(sid, stage, tok)

    async def document(self, content="## Seite 1\n\nText\n", *, doc_type="Invoice", fields=None, title="Testdokument",
                       summary="Eine Zusammenfassung.", classify=True, parents=None, extraction=None,
                       uncertain=False):
        sid = await self.register(parents=parents)
        await self.stage_write(sid, "extract", "document", content=content,
                               fields={"language": "de", "extraction": extraction or {"method": "text", "empty": False}})
        if classify is True:
            await self.stage_write(sid, "classify", "document", fields={
                "type": doc_type, "title": title, "summary": summary,
                "classification": {"confidence": 0.9, "uncertain": uncertain}, "fields": fields or {}})
        elif classify == "failed_permanent":
            await self.stage_write(sid, "classify", "document", fail_permanent=True)
        return sid

    async def email(self, content, *, fields=None, category="Wichtig", summary="Kurz gesagt."):
        self.counter += 1
        mid = f"<m{self.counter}@example.invalid>"
        sid = await self.register(title="Betreff", kind="email",
                                  location={"mailbox": "inbox", "folder": "INBOX", "message_id": mid})
        base = {"title": "Angebot Dachsanierung", "language": "de", "message_id": mid,
                "from": {"name": "Erika Muster", "address": "erika@example.invalid"},
                "to": [{"name": "Max Muster", "address": "max@example.invalid"}],
                "cc": [{"name": None, "address": "cc@example.invalid"}], "date": "2026-10-03T09:15:00+02:00",
                "in_reply_to": "<prev@example.invalid>", "attachments": []}
        await self.stage_write(sid, "extract", "email", fields={**base, **(fields or {})}, content=content)
        await self.stage_write(sid, "classify", "email", fields={"category": category, "summary": summary})
        return sid

    async def image(self, description="Ein Strand mit Sonnenschirmen.", text_in_image="", *, fields=None,
                    title="2024-07-15 14.22.00 Strand", describe=True):
        sid = await self.register(title="IMG_0001.jpg", kind="image")
        if describe:
            content = description + "\n"
            if text_in_image:
                content += f"\n## Text im Bild\n\n```text\n{text_in_image}\n```\n"
            base = {"title": title, "language": "de", "description_model": "test-vision",
                    "taken": "2024-07-15T14:22:00", "gps": None, "camera": None, "location": None}
            await self.stage_write(sid, "extract", "image", fields={**base, **(fields or {})}, content=content)
        return sid

    async def reclassify(self, sid, doc_type="Invoice", title="Testdokument", summary="Eine Zusammenfassung."):
        """A content change resets classify (PROJ-118); rag waits for it, then runs (AK-28)."""
        assert (await self.stage(sid, "classify"))["state"] == "pending"
        await self.stage_write(sid, "classify", "document", fields={"type": doc_type, "title": title,
                                                                    "summary": summary, "fields": {}})

    async def run(self, rounds=200):
        for _ in range(rounds):
            n = await self.worker.step()
            await self.worker.wait_idle()
            if n == 0 and not self.worker.active:
                return

    async def stage(self, sid, name="rag"):
        return (await self.reg.get_source(sid))["stages"][name]

    def chunks(self, sid, kind="document"):
        return sorted(self.index.objects(COLLECTIONS[kind], sid), key=lambda o: (o["generation"], o["chunk_index"]))

    async def hand_edit_text(self, sid, old, new):
        path = self.repo / (await self.reg.get_source(sid))["path"]
        text = path.read_text()
        assert old in text, old
        path.write_text(text.replace(old, new, 1))
        await self.reg.scan()

    async def delete(self, sid):
        src = await self.reg.get_source(sid)
        for loc in src["locations"]:
            if loc["present"]:
                await self.reg.remove_location(sid, {k: loc[k] for k in ("path", "mailbox", "folder", "message_id")
                                                     if loc.get(k) is not None})


@pytest.fixture
async def env(tmp_path, settings):
    if not DSN:
        pytest.skip("TEST_POSTGRES_DSN not set")
    import asyncpg

    rmain, rconfig, rservice, rmd = load_registry()
    pool = await asyncpg.create_pool(dsn=DSN, min_size=1, max_size=10)
    async with pool.acquire() as con:
        await con.execute("TRUNCATE alice.sources CASCADE")
        await con.execute("DELETE FROM alice.rag_state")
    repo = tmp_path / "sot"
    repo.mkdir()
    reg = rservice.Registry(rconfig.Settings(repo_path=str(repo), postgres_dsn=DSN), pool, None)
    await reg.startup()
    rmain.app.state.reg = reg
    http = httpx.AsyncClient(transport=httpx.ASGITransport(app=rmain.app), base_url="http://registry")
    e = Env()
    e.reg, e.repo, e.pool, e.md, e.counter = reg, repo, pool, rmd, 0
    e.client = RegistryClient("http://registry", client=http)
    e.index = FakeIndex()
    e.store = Store(DSN)
    e.worker = Worker(settings, e.client, e.index, e.store)
    yield e
    await e.worker.stop()
    await e.store.close()
    await http.aclose()
    await pool.close()
