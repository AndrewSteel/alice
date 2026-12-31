"""Error classification of the Weaviate client without a Weaviate (httpx MockTransport)."""
import json

import httpx
import pytest

from app.index import Index, Rejected, Unavailable, chunk_id
from app.source import Settings, build

BUILT = build("document", {"title": "t"}, "Text\n", Settings())


def index(handler):
    return Index("http://w", client=httpx.AsyncClient(base_url="http://w", transport=httpx.MockTransport(handler)))


def batch_result(*errors):
    return httpx.Response(200, json=[{"result": {"errors": {"error": [{"message": e}]}}} if e else {"result": {}}
                                     for e in errors])


async def test_object_rejected():
    with pytest.raises(Rejected, match="1 Chunk"):
        await index(lambda r: batch_result(None, "invalid date property 'document_date'")).write(
            "DocumentChunk", "s", BUILT, BUILT.chunks)


async def test_vectorizer_down_is_unavailable():
    msg = "update vector: send POST request: Post \"http://t2v:8080/vectors\": dial tcp: connection refused"
    with pytest.raises(Unavailable):
        await index(lambda r: batch_result(msg, msg)).write("DocumentChunk", "s", BUILT, BUILT.chunks)
    with pytest.raises(Unavailable):
        await index(lambda r: httpx.Response(500, text=msg)).write("DocumentChunk", "s", BUILT, BUILT.chunks)


async def test_connection_and_timeouts():
    def refused(r):
        raise httpx.ConnectError("refused")

    def slow(r):
        raise httpx.ReadTimeout("slow")
    with pytest.raises(Unavailable):
        await index(refused).write("DocumentChunk", "s", BUILT, BUILT.chunks)
    with pytest.raises(Rejected, match="Zeitüberschreitung"):  # a write that times out fails (backoff)
        await index(slow).write("DocumentChunk", "s", BUILT, BUILT.chunks)
    with pytest.raises(Unavailable):  # a read that times out: Weaviate not answering
        await index(slow).generations("DocumentChunk", "s")
    with pytest.raises(Unavailable):
        await index(lambda r: httpx.Response(503)).ping()


async def test_write_body_and_ids():
    seen = {}

    def handler(r):
        seen.update(json.loads(r.content))
        return batch_result(None, None)
    await index(handler).write("DocumentChunk", "abcdefabcdef", BUILT, BUILT.chunks)
    objs = seen["objects"]
    assert [o["id"] for o in objs] == [chunk_id("DocumentChunk", "abcdefabcdef", BUILT.generation, i) for i in (0, 1)]
    assert all("vector" not in o for o in objs)  # production: Weaviate vectorizes
    assert objs[0]["properties"]["chunk_kind"] == "head" and "doc_type" not in objs[0]["properties"]  # null left out
    assert chunk_id("A", "s", "g", 1) == chunk_id("A", "s", "g", 1) != chunk_id("A", "s", "g", 2)


async def test_write_adds_folded_twins():
    """PROJ-185 AK-19: a new source carries the `_fold` properties from the first write."""
    seen = {}

    def handler(r):
        seen.update(json.loads(r.content))
        return batch_result(None)
    built = build("document", {"title": "Café Müller", "fields": {"sender": "Müller", "tags": ["Café"]}},
                  "Peñíscola\n", Settings())
    await index(handler).write("DocumentChunk", "abcdefabcdef", built, built.chunks)
    props = seen["objects"][0]["properties"]
    assert props["sender_fold"] == "muller mueller" and props["tags_fold"] == ["cafe"]
    assert props["title_fold"].startswith("cafe muller")
    assert any("peniscola" in o["properties"]["text_fold"] for o in seen["objects"])


async def test_delete_loops_until_done():
    calls = []

    def handler(r):
        calls.append(json.loads(r.content))
        left = 25000 - 10000 * (len(calls) - 1)
        n = min(left, 10000)
        return httpx.Response(200, json={"results": {"matches": left, "limit": 10000, "successful": n, "failed": 0}})
    assert await index(handler).delete("DocumentChunk", "s", keep="g") == 25000
    assert len(calls) == 3
    where = calls[0]["match"]["where"]
    assert where["operator"] == "And" and where["operands"][1] == {"path": ["generation"], "operator": "NotEqual",
                                                                    "valueText": "g"}
