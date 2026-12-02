#!/usr/bin/env bash
# Container smoke test (scripts/test-containers.sh):
# 1. the service runs and reports the unreachable register (no register in the container test) with its
#    reason: as a warning within WIKI_REGISTRY_GRACE_SECONDS (60 s), afterwards as unhealthy;
#    /status answers with concurrency 1 and the backlog locked;
# 2. inside the image: one source is ingested end to end against an in-memory fake register and a fake
#    OpenAI compatible gateway (httpx MockTransport), with the installed packages only; a second ingest of
#    the same source after a change replaces its statements; a deletion removes them without an LLM call.
set -euo pipefail
docker exec -i "$CT_CONTAINER" python - <<'PY'
import json, time, urllib.error, urllib.request

def call(path):
    try:
        with urllib.request.urlopen("http://localhost:8024" + path, timeout=10) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())

for _ in range(30):
    status, health = call("/health")
    if health["warnings"] or health["errors"]:
        break
    time.sleep(1)
assert (status, health["status"]) in ((200, "warning"), (503, "unhealthy")), health
assert any("Register nicht erreichbar" in w for w in health["warnings"] + health["errors"]), health
status, body = call("/status")
assert status == 200 and body["active"] == [] and body["concurrency"] == 1 and body["backlog_released"] is False, body
print("smoke ok: health", health["status"])
PY
docker exec -i "$CT_CONTAINER" python - <<'PY'
import asyncio, json
import httpx
from app.config import Settings
from app.ingest import Ingest, SourceInput
from app.llm import LlmClient
from app.store import WikiStore

class FakeRegistry:
    def __init__(self):
        self.files, self.commits = {}, []
    async def tree(self):
        return {"files": {p: str(hash(t)) for p, t in self.files.items()}}
    async def read_files(self, paths):
        return {p: self.files.get(p) for p in paths}
    async def commit(self, files, message, batch=False, key="wiki"):
        for p, t in files.items():
            if t is None:
                self.files.pop(p, None)
            else:
                self.files[p] = t
        self.commits.append(message)
        return {"commit": "c%d" % len(self.commits)}

SID = "smoketest001"
calls = []
def gateway(req):
    body = json.loads(req.content)
    calls.append(body)
    assert body["chat_template_kwargs"] == {"enable_thinking": False} and "Authorization" in req.headers
    n = len(calls)
    ops = [{"op": "add", "section": "Chronik", "text": f"Rechnung Nummer {n}", "sources": [SID]}]
    out = {"pages": [{"page": None, "type": "organization", "title": "Stadtwerke Beispiel", "aliases": ["SWB"], "operations": ops}]}
    return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(out)}}]})

async def main():
    s = Settings(language="de")
    reg = FakeRegistry()
    store = WikiStore(reg, "de")
    await store.ensure_structure()
    assert {"wiki/SCHEMA.md", "wiki/README.md", "wiki/index.md", "wiki/organizations/index.md"} <= set(reg.files)
    llm = LlmClient("http://gw", "key", "", 30, 1000,
                    client=httpx.AsyncClient(transport=httpx.MockTransport(gateway), base_url="http://gw"))
    ing = Ingest(s, store, llm, reg)
    src = SourceInput(SID, "document", "Rechnung", {"language": "de"}, "Stadtwerke Beispiel Rechnung\n")
    res = await ing.run(src, False)
    assert res.created == ["Stadtwerke Beispiel"] and reg.commits[-1] == f"wiki: {SID} Rechnung", (res, reg.commits)
    page = next(t for p, t in reg.files.items() if p.startswith("wiki/organizations/") and not p.endswith("index.md"))
    assert f"(src:{SID})" in page and "Rechnung Nummer 1" in page
    res = await ing.run(src, False)  # changed source: the old statement is replaced, not duplicated
    page = next(t for p, t in reg.files.items() if p.startswith("wiki/organizations/") and not p.endswith("index.md"))
    assert res.changed == ["Stadtwerke Beispiel"] and "Rechnung Nummer 1" not in page and "Rechnung Nummer 2" in page
    n = len(calls)
    res = await ing.remove(SID, "Rechnung", False)  # deleted source: no LLM call
    page = next(t for p, t in reg.files.items() if p.startswith("wiki/organizations/") and not p.endswith("index.md"))
    assert len(calls) == n and SID not in page and res.changed == ["Stadtwerke Beispiel"]
    await llm.close()
    print("selftest ok: ingested, replaced, removed")

asyncio.run(main())
PY
