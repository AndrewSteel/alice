"""
Shared fixtures. End-to-end: the real register code (alice-source-registry, loaded in-process) with the throwaway
PostgreSQL (TEST_POSTGRES_DSN) and a temporary git repo; the wiki worker talks to the register over its HTTP
interface (ASGI transport). The LLM gateway is replaced by `FakeGateway` (httpx MockTransport): every request is
recorded, answers come from a script.
"""
from __future__ import annotations

import importlib.util
import json
import os
import pathlib
import subprocess
import sys
from datetime import datetime, timezone

import httpx
import pytest

from app.config import Settings
from app.llm import LlmClient
from app.registry import RegistryClient
from app.store import StageState, WikiStore
from app.worker import Worker

DSN = os.environ.get("TEST_POSTGRES_DSN")
REGISTRY_DIR = pathlib.Path(__file__).resolve().parents[2] / "alice-source-registry" / "app"
NOV = datetime(2026, 11, 5, 10, 0, tzinfo=timezone.utc)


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


class FakeGateway:
    """Fake OpenAI compatible gateway. `script`: function(request_dict) → answer dict | str | Exception | None
    (None = {"pages": []}). Every request body and header set is kept in `calls`."""

    def __init__(self):
        self.calls: list[dict] = []
        self.headers: list[dict] = []
        self.script = lambda req: {"pages": []}
        self.down = False
        self.slow = False
        self.preempt = 0  # PROJ-154: the next N calls are aborted by the gateway for a chat request

    def handler(self, request: httpx.Request) -> httpx.Response:
        if self.down:
            raise httpx.ConnectError("down")
        if self.slow:
            raise httpx.ReadTimeout("slow")
        body = json.loads(request.content)
        if self.preempt > 0:
            self.preempt -= 1
            self.preempted_calls = getattr(self, "preempted_calls", 0) + 1
            return httpx.Response(503, headers={"x-alice-preempted": "1"}, json={
                "error": {"code": "preempted_by_chat", "message": "x", "type": "preempted"}})
        self.calls.append(body)
        self.headers.append(dict(request.headers))
        out = self.script({"system": body["messages"][0]["content"], "user": body["messages"][1]["content"],
                           "body": body})
        out = {"pages": []} if out is None else out
        text = out if isinstance(out, str) else json.dumps(out)
        return httpx.Response(200, json={"choices": [{"message": {"content": text}}]})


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

    async def document(self, content="## Seite 1\n\nText\n", *, fields=None, title="Testdokument",
                       summary="Eine Zusammenfassung.", classify=True, parents=None, language="de",
                       captured=NOV):
        sid = await self.register(parents=parents, captured=captured)
        await self.stage_write(sid, "extract", "document", content=content,
                               fields={"language": language, "extraction": {"method": "text", "empty": False}})
        if classify is True:
            await self.stage_write(sid, "classify", "document", fields={
                "type": "Invoice", "title": title, "summary": summary,
                "classification": {"confidence": 0.9, "uncertain": False}, "fields": fields or {}})
        elif classify == "failed_permanent":
            await self.stage_write(sid, "classify", "document", fail_permanent=True)
        return sid

    async def email(self, content, *, category="important", classify=True, summary="Kurz gesagt."):
        self.counter += 1
        mid = f"<m{self.counter}@example.invalid>"
        sid = await self.register(title="Betreff", kind="email",
                                  location={"mailbox": "inbox", "folder": "INBOX", "message_id": mid})
        base = {"title": "Angebot Dachsanierung", "language": "de", "message_id": mid,
                "from": {"name": "Erika Muster", "address": "erika@example.invalid"},
                "to": [{"name": "Max Muster", "address": "max@example.invalid"}], "cc": [],
                "date": "2026-10-03T09:15:00+02:00", "in_reply_to": None, "attachments": []}
        await self.stage_write(sid, "extract", "email", fields=base, content=content)
        if classify == "failed_permanent":
            await self.stage_write(sid, "classify", "email", fail_permanent=True)
        else:
            await self.stage_write(sid, "classify", "email", fields={"category": category, "summary": summary})
        return sid

    async def image(self):
        sid = await self.register(title="IMG_0001.jpg", kind="image")
        await self.stage_write(sid, "extract", "image", fields={"title": "Strand", "language": "de"},
                               content="Ein Strand.\n")
        return sid

    async def run(self, rounds=100):
        for _ in range(rounds):
            n = await self.worker.step()
            await self.worker.wait_idle()
            if n == 0 and not self.worker.active:
                return

    async def stage(self, sid, name="wiki"):
        return (await self.reg.get_source(sid))["stages"][name]

    async def events(self, sid):
        return [e["event"] for e in (await self.reg.get_source(sid))["events"]]

    def commits(self, *paths):
        out = git(self.repo, "log", "--format=%an|%s", "--", *paths)
        return [line for line in out.splitlines() if line]

    def wiki_files(self):
        return sorted(str(p.relative_to(self.repo)) for p in (self.repo / "wiki").rglob("*.md"))

    def page_texts(self):
        return {p: (self.repo / p).read_text() for p in self.wiki_files()
                if not p.endswith("index.md") and not p.endswith(("SCHEMA.md", "README.md"))}

    async def edit_source(self, sid, old, new):
        path = self.repo / (await self.reg.get_source(sid))["path"]
        path.write_text(path.read_text().replace(old, new, 1))
        await self.reg.scan()

    async def delete(self, sid):
        src = await self.reg.get_source(sid)
        for loc in src["locations"]:
            if loc["present"]:
                await self.reg.remove_location(sid, {k: loc[k] for k in ("path", "mailbox", "folder", "message_id")
                                                     if loc.get(k) is not None})


@pytest.fixture
def settings():
    return Settings(registry_url="http://registry", postgres_dsn=DSN or "", concurrency=1, poll_seconds=0.01,
                    heartbeat_seconds=30, llm_retry_seconds=0, batch_commits=False, gateway_key="test-key")


@pytest.fixture
async def env(tmp_path, settings):
    if not DSN:
        pytest.skip("TEST_POSTGRES_DSN not set")
    import asyncpg

    rmain, rconfig, rservice, rmd = load_registry()
    pool = await asyncpg.create_pool(dsn=DSN, min_size=1, max_size=10)
    async with pool.acquire() as con:
        await con.execute("TRUNCATE alice.sources CASCADE")
        await con.execute("DELETE FROM alice.wiki_state")
        await con.execute("UPDATE alice.pipeline_stages SET resets_on_fields = '{deleted}' "
                          "WHERE name = 'wiki' AND resets_on_fields = '{}'")
    repo = tmp_path / "sot"
    repo.mkdir()
    reg = rservice.Registry(rconfig.Settings(repo_path=str(repo), postgres_dsn=DSN), pool, None)
    await reg.startup()
    rmain.app.state.reg = reg
    http = httpx.AsyncClient(transport=httpx.ASGITransport(app=rmain.app), base_url="http://registry")
    e = Env()
    e.reg, e.repo, e.pool, e.md, e.counter, e.rmain = reg, repo, pool, rmd, 0, rmain
    e.client = RegistryClient("http://registry", client=http)
    e.gateway = FakeGateway()
    e.llm = LlmClient("http://gw", "test-key", "", 30, 1000,
                      client=httpx.AsyncClient(transport=httpx.MockTransport(e.gateway.handler), base_url="http://gw"))
    e.store = WikiStore(e.client, settings.language)
    e.state = StageState(DSN)
    e.settings = settings
    e.worker = Worker(settings, e.client, e.store, e.llm, e.state)
    # the stage starts before any work exists: everything registered later is "new"
    await e.worker.boundary()
    await e.store.ensure_structure()
    e.worker.structure_ready = True
    yield e
    await e.worker.stop()
    await e.state.close()
    await http.aclose()
    await pool.close()
