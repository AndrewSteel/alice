"""HTTP interface: health (AK-45), status, index listing and removal for the reconciliation."""
import httpx
import pytest

import app.main as main
from app.config import Settings
from app.worker import Worker

from .conftest import FakeIndex


class NoRegistry:
    pass


@pytest.fixture
def client():
    w = Worker(Settings(poll_seconds=0.01), NoRegistry(), FakeIndex(), None)
    main.app.state.worker = w
    c = httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://rag")
    c.worker = w
    return c


async def test_health(client):
    r = await client.get("/health")
    assert r.status_code == 200 and r.json()["status"] == "healthy"
    client.worker.index.down = True
    r = await client.get("/health")
    assert r.status_code == 503 and any("Weaviate" in e for e in r.json()["errors"])
    client.worker.index.down = False
    client.worker.registry_down_since = -1e9  # register unreachable longer than the grace time
    client.worker.registry_reason = "Register nicht erreichbar: ConnectError"
    r = await client.get("/health")
    assert r.status_code == 503 and "Register nicht erreichbar" in r.json()["errors"][0]


async def test_status(client):
    r = await client.get("/status")
    assert r.status_code == 200 and r.json()["concurrency"] == 2 and r.json()["active"] == []
    assert r.json()["collections"] == {"document": "DocumentChunk", "email": "EmailChunk", "image": "ImageChunk"}


async def test_index_listing_and_remove(client):
    idx = client.worker.index
    idx.data["DocumentChunk"]["1"] = {"source_id": "aaaaaaaaaaaa", "chunk_kind": "head", "generation": "g"}
    idx.data["DocumentChunk"]["2"] = {"source_id": "aaaaaaaaaaaa", "chunk_kind": "text", "generation": "g"}
    idx.data["ImageChunk"]["3"] = {"source_id": "bbbbbbbbbbbb", "chunk_kind": "text", "generation": "g"}
    r = await client.get("/index/sources")
    cols = r.json()["collections"]
    assert cols["document"] == {"collection": "DocumentChunk", "sources": ["aaaaaaaaaaaa"], "heads": ["aaaaaaaaaaaa"],
                                "chunks": 2}
    assert cols["image"]["sources"] == ["bbbbbbbbbbbb"] and cols["image"]["heads"] == []
    r = await client.post("/index/remove", json={"source_ids": ["aaaaaaaaaaaa", "bbbbbbbbbbbb"]})
    assert r.json()["results"] == [{"source_id": "aaaaaaaaaaaa", "removed": 2}, {"source_id": "bbbbbbbbbbbb", "removed": 1}]
    assert (await client.post("/index/remove", json={"source_ids": ["../etc"]})).status_code == 422
    idx.down = True
    assert (await client.get("/index/sources")).status_code == 503
    assert (await client.post("/index/remove", json={"source_ids": ["aaaaaaaaaaaa"]})).status_code == 503
    del idx.data["EmailChunk"]
    idx.down = False
    r = await client.get("/index/sources")
    assert r.status_code == 503 and "EmailChunk" in r.json()["detail"]
