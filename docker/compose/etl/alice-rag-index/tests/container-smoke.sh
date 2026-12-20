#!/usr/bin/env bash
# Container smoke test (scripts/test-containers.sh):
# 1. the service runs, Weaviate (test-weaviate) is reachable, the missing collections are reported (the
#    stage takes no work without them, so the register is not even asked); /status answers;
# 2. inside the image: one document is indexed end to end against a fake register (httpx MockTransport)
#    into the throwaway Weaviate of the container test (WEAVIATE_URL, own collection names), found by a
#    keyword search, replaced by a shorter version, then removed as deleted.
set -euo pipefail
docker exec -i "$CT_CONTAINER" python - <<'PY'
import json, time, urllib.error, urllib.request

def call(path):
    try:
        with urllib.request.urlopen("http://localhost:8022" + path, timeout=10) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())

for _ in range(30):
    status, health = call("/health")
    if any("Collections fehlen" in m for m in health["warnings"]):
        break
    time.sleep(1)
assert (status, health["status"]) in ((200, "warning"), (503, "unhealthy")), health
assert not any("Weaviate" in e for e in health["errors"]), health
assert any("Collections fehlen" in w and "DocumentChunk" in w for w in health["warnings"]), health
status, body = call("/status")
assert status == 200 and body["active"] == [] and body["concurrency"] == 2, body
status, body = call("/index/sources")
assert status == 503 and "Collections fehlen" in body["detail"], body
print("smoke ok: health", health["status"])
PY
docker exec -i "$CT_CONTAINER" python - <<'PY'
import asyncio, json, os, uuid
import httpx
from app.config import Settings
from app.index import Index
from app.registry import RegistryClient
from app.worker import Worker

URL = os.environ["WEAVIATE_URL"]
SID = "smoketest001"
COLS = {"document": "SmokeDocumentChunk", "email": "SmokeEmailChunk", "image": "SmokeImageChunk"}
PAGES = "\n\n".join(f"## Seite {p}\n\n" + "Ein Satz über den Vertrag. " * 40 for p in range(1, 4))
state = {"round": 0, "calls": [], "content": PAGES + "\n## Seite 4\n\nDie Gartenlaube kostet 42 Euro.\n"}

def register(req):
    path = req.url.path
    if path.endswith("/claim"):
        body = json.loads(req.content)
        assert body["requires"] == ["extract"] and body["settled"] == ["classify"] and body["include_deleted"], body
        if "changed_since" in body:
            return httpx.Response(200, json={"paused": False, "items": []})
        state["round"] += 1
        items = {1: [{"source_id": SID, "token": str(uuid.uuid4()), "kind": "document", "deleted": False}],
                 2: [{"source_id": SID, "token": str(uuid.uuid4()), "kind": "document", "deleted": False}],
                 3: [{"source_id": SID, "token": str(uuid.uuid4()), "kind": "document", "deleted": True}]}
        return httpx.Response(200, json={"paused": False, "items": items.get(state["round"], [])})
    if path.endswith("/document"):
        return httpx.Response(200, json={"path": "documents/x.md", "content": state["content"], "frontmatter": {
            "title": "Gartenvertrag", "type": "Contract", "summary": "Ein Vertrag.", "language": "de",
            "fields": {"document_date": "2026-10-14", "sender": "Verein"}}})
    state["calls"].append(path.rsplit("/", 1)[1])
    return httpx.Response(200, json={})

async def gql(c, q):
    r = await c.post("/v1/graphql", json={"query": q})
    data = r.json()
    assert not data.get("errors"), data
    return data["data"]

async def main():
    async with httpx.AsyncClient(base_url=URL, timeout=30) as c:
        for name in COLS.values():
            await c.delete(f"/v1/schema/{name}")
            r = await c.post("/v1/schema", json={"class": name, "vectorizer": "none", "properties": [
                {"name": "text", "dataType": ["text"]}, {"name": "source_id", "dataType": ["text"], "tokenization": "field"},
                {"name": "chunk_kind", "dataType": ["text"], "tokenization": "field"},
                {"name": "generation", "dataType": ["text"], "tokenization": "field"},
                {"name": "document_date", "dataType": ["date"]}, {"name": "indexed_at", "dataType": ["date"]}]})
            assert r.status_code == 200, r.text
        s = Settings(poll_seconds=0.01, collections=COLS, batch_size=3)
        reg = RegistryClient("http://r", client=httpx.AsyncClient(base_url="http://r", transport=httpx.MockTransport(register)))
        idx = Index(URL, 30)
        w = Worker(s, reg, idx, None)
        await w.step(); await w.wait_idle()
        hit = await gql(c, '{ Get { SmokeDocumentChunk(bm25: {query: "Gartenlaube"}) { source_id page chunk_kind } } }')
        assert hit["Get"]["SmokeDocumentChunk"] == [{"source_id": SID, "page": "4", "chunk_kind": "text"}], hit
        first = await idx.generations(COLS["document"], SID)
        assert len(first) == 1 and list(first.values())[0] > 4, first
        state["content"] = "Nur noch ein kurzer Text.\n"
        await w.step(); await w.wait_idle()
        second = await idx.generations(COLS["document"], SID)
        assert list(second.values()) == [2] and set(second) != set(first), second
        await w.step(); await w.wait_idle()
        assert await idx.generations(COLS["document"], SID) == {}
        assert state["calls"] == ["done", "done", "done"], state
        for name in COLS.values():
            await c.delete(f"/v1/schema/{name}")
        await idx.close()
    print("selftest ok: indexed, found, replaced, removed")

asyncio.run(main())
PY
