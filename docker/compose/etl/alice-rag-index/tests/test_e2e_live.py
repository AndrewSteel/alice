"""End to end with the real register (in-process) AND a real Weaviate (test-weaviate, collections from
schemas/*-chunk.json with vectorizer none, test vectorizer). Skipped without TEST_POSTGRES_DSN and
TEST_WEAVIATE_URL."""
import os

import httpx
import pytest

from app.index import Index

from .test_weaviate_live import SCHEMAS, chunk_schema, gql, vectorize

URL = os.environ.get("TEST_WEAVIATE_URL")


@pytest.fixture
async def live_env(env):
    if not URL:
        pytest.skip("TEST_WEAVIATE_URL not set")
    c = httpx.AsyncClient(base_url=URL, timeout=30)
    for name in SCHEMAS.values():
        schema = chunk_schema(name)
        await c.delete(f"/v1/schema/{schema['class']}")
        assert (await c.post("/v1/schema", json=schema)).status_code == 200
    env.worker.index = Index(URL, 30, vectorize=vectorize)
    env.worker.index.http_raw = c
    yield env
    await env.worker.index.close()
    for name in SCHEMAS.values():
        await c.delete(f"/v1/schema/{chunk_schema(name)['class']}")
    await c.aclose()


async def test_document_mail_image_live(live_env):  # AK-1, AK-2, AK-26, AK-35 against real Weaviate
    env = live_env
    idx = env.worker.index
    text = "\n\n".join(f"## Seite {p}\n\n" + "Allgemeine Vertragsbedingungen und Regelungen. " * 15 for p in range(1, 9))
    text = text.replace("## Seite 7\n\n", "## Seite 7\n\nDer Winterdienst für den Carport obliegt dem Mieter. ")
    doc = await env.document(text + "\n", doc_type="Contract", fields={"document_date": "2026-01-02"})
    mail = await env.email("Hallo,\n\nder Termin für die Zahnreinigung ist am Montag.\n")
    img = await env.image("Ein Leuchtturm an der Küste bei Sonnenuntergang.", fields={
        "location": {"city": "Rimini", "district": None, "country": "Italien", "country_code": "IT"}})
    await env.run()
    assert [(await env.stage(s))["state"] for s in (doc, mail, img)] == ["done"] * 3
    q = "Winterdienst Carport"
    hit = (await gql(idx, '{ Get { DocumentChunk(hybrid: {query: "%s", vector: %s}, limit: 1) { source_id page } } }'
                     % (q, vectorize([q])[0])))["Get"]["DocumentChunk"][0]
    assert hit == {"source_id": doc, "page": "7"}
    m = await gql(idx, '{ Get { EmailChunk(bm25: {query: "Zahnreinigung"}) { source_id category } } }')
    assert m["Get"]["EmailChunk"][0] == {"source_id": mail, "category": "Wichtig"}
    i = await gql(idx, '{ Get { ImageChunk(where: {path: ["city"], operator: Like, valueText: "*rimi*"}) { source_id } } }')
    assert {r["source_id"] for r in i["Get"]["ImageChunk"]} == {img}
    await env.delete(doc)
    await env.run()
    assert await idx.generations("DocumentChunk", doc) == {}
    listing = await env.worker.index_sources()
    assert listing["document"]["sources"] == [] and listing["email"]["heads"] == [mail]
