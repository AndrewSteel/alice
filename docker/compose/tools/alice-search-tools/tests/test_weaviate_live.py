"""Against a real Weaviate (test-weaviate, vectorizer none): collections from schemas/*-chunk.json, test vectors
instead of text2vec-transformers. Checks the GraphQL translation (filters, hybrid, sort, counts) and AK-58.
Skipped without TEST_WEAVIATE_URL:

  docker compose -p sf-alice-test -f docker/test/compose.test.yml --profile weaviate up -d --wait test-weaviate
  TEST_WEAVIATE_URL=http://test-weaviate:8080 pytest tests/test_weaviate_live.py
"""
import hashlib
import json
import math
import os
import pathlib
import re
import statistics
import time
import uuid
from datetime import date

import httpx
import pytest

from app.config import Settings
from app.main import App
from app.store import Store
from app.weaviate import Weaviate
from tests.conftest import DSN, FakeRegistry, dt

URL = os.environ.get("TEST_WEAVIATE_URL")
ROOT = pathlib.Path(__file__).resolve().parents[5]
SCHEMAS = {"document": "document-chunk.json", "email": "email-chunk.json", "image": "image-chunk.json"}


def vectorize(texts):
    out = []
    for t in texts:
        v = [0.0] * 64
        for w in re.findall(r"\w+", t.lower()):
            v[int(hashlib.md5(w.encode()).hexdigest(), 16) % 64] += 1.0
        n = math.sqrt(sum(x * x for x in v)) or 1.0
        out.append([x / n for x in v])
    return out


def schema(name):
    s = json.loads((ROOT / "schemas" / name).read_text())
    s["vectorizer"] = "none"
    s.pop("moduleConfig", None)
    for p in s["properties"]:
        p.pop("moduleConfig", None)
    return s


@pytest.fixture
async def live(pool):
    if not URL:
        pytest.skip("TEST_WEAVIATE_URL not set")
    http = httpx.AsyncClient(base_url=URL, timeout=60)
    for f in SCHEMAS.values():
        sc = schema(f)
        await http.delete(f"/v1/schema/{sc['class']}")
        assert (await http.post("/v1/schema", json=sc)).status_code == 200
    w = Weaviate(URL, 5, client=http, vectorize=vectorize)
    s = Settings(collections={"document": "DocumentChunk", "email": "EmailChunk", "image": "ImageChunk"})
    registry = FakeRegistry()
    app = App(s, Store(pool, 5), w, registry)

    async def put(kind, objects):
        cls = s.collections[kind]
        body = [{"class": cls, "id": str(uuid.uuid4()), "properties": {k: v for k, v in o.items() if v is not None},
                 "vector": vectorize([o["text"]])[0]} for o in objects]
        for i in range(0, len(body), 100):
            r = await http.post("/v1/batch/objects", json={"objects": body[i:i + 100]})
            assert r.status_code == 200 and not any(((x.get("result") or {}).get("errors")) for x in r.json()), r.text[:300]
    app.put = put
    yield app
    for f in SCHEMAS.values():
        await http.delete(f"/v1/schema/{schema(f)['class']}")
    await http.aclose()


def chunks(sid, head, texts, **meta):
    rows = [{"source_id": sid, "chunk_kind": "head", "chunk_index": 0, "text": head, **meta}]
    for i, (t, page) in enumerate(texts, 1):
        rows.append({"source_id": sid, "chunk_kind": "text", "chunk_index": i, "text": t, "page": page,
                     "page_type": "Seite" if page else None, "page_number": int(page) if page else None, **meta})
    return rows


async def test_document_search_and_filters_live(live, data, user):
    await data.doc("doc000000001", "Contract", "Mietvertrag", "Vermieter GmbH", None, date(2023, 5, 1))
    await data.doc("doc000000002", "Invoice", "Rechnung", "Stadtwerke Nord", None, date(2024, 5, 1), tags=["Strom"])
    await live.put("document", chunks("doc000000001", "Mietvertrag\nZusammenfassung", [("Die Kündigungsfrist beträgt drei Monate", "7"),
                   ("Allgemeine Bedingungen", "1")], title="Mietvertrag", doc_type="Contract", sender="Vermieter GmbH",
                   document_date=dt(2023, 5, 1), tags=["Wohnen"], parents=[]))
    await live.put("document", chunks("doc000000002", "Rechnung\nStrom", [("Stromverbrauch 2024", None)], title="Rechnung",
                   doc_type="Invoice", sender="Stadtwerke Nord", document_date=dt(2024, 5, 1), tags=["Strom"], parents=[]))
    r = await live.call("search_documents", user, {"query": "Kündigungsfrist"})
    assert r["results"][0]["source_id"] == "doc000000001" and r["results"][0]["page"] == "7"
    assert r["results"][0]["summary"] == "Zusammenfassung"
    for extra, expected in [({"doc_type": "Invoice"}, "doc000000002"), ({"sender": "vermieter"}, "doc000000001"),
                            ({"date_from": "2024-01-01"}, "doc000000002"), ({"date_to": "2023-12-31"}, "doc000000001"),
                            ({"tags": "wohnen"}, "doc000000001")]:
        r = await live.call("search_documents", user, {"query": "Strom Kündigungsfrist Mietvertrag", **extra})
        assert [h["source_id"] for h in r["results"]] == [expected], extra


async def test_mail_and_image_live(live, data, user):
    for sid, cat, d in [("mail00000001", "spam", date(2024, 1, 1)), ("mail00000002", "promotion", date(2024, 2, 1)),
                        ("mail00000003", None, date(2024, 3, 1))]:
        await data.source(sid, "email")
        await live.put("email", chunks(sid, f"Betreff {sid}", [("Rabatt Aktion", None)], title=f"Betreff {sid}",
                                       category=cat, date=dt(d.year, d.month, d.day), from_name="Anna",
                                       from_address="anna@example.org", has_attachments=False))
    r = await live.call("search_emails", user, {"query": "Rabatt"})
    assert {h["source_id"] for h in r["results"]} == {"mail00000002", "mail00000003"}      # NotEqual includes "no category"
    assert [h["source_id"] for h in (await live.call("search_emails", user, {"query": "Rabatt", "category": "spam"}))["results"]] == ["mail00000001"]
    r = await live.call("search_emails", user, {"sender": "example.org"})
    assert r["total"] == 2 and [h["source_id"] for h in r["results"]] == ["mail00000003", "mail00000002"]
    # images: place substring, time, undated last, exact total
    for i, (city, taken) in enumerate([("Rimini", date(2024, 7, 1)), ("Rimini", date(2024, 8, 1)), ("Rimini", None),
                                       ("Köln", date(2024, 9, 1))]):
        sid = f"img00000000{i}"
        await data.source(sid, "image")
        await live.put("image", chunks(sid, f"Bild {i}\nOrt: {city}", [("Strand am Abend", None)], title=f"Bild {i}", city=city,
                                       **({"taken": dt(taken.year, taken.month, taken.day)} if taken else {})))
    r = await live.call("search_images", user, {"location": "rimin"})
    assert r["total"] == 3 and [h["source_id"] for h in r["results"]] == ["img000000001", "img000000000", "img000000002"]
    r = await live.call("search_images", user, {"location": "Rimini", "date_from": "2024-07-15", "date_to": "2024-08-31"})
    assert [h["source_id"] for h in r["results"]] == ["img000000001"] and r["total"] == 1
    assert r["results"][0]["description"] == "Strand am Abend"


async def test_performance_and_timeout_live(live, data, user):
    """AK-58: 5.000+ chunks, 100 searches, p95 < 1.5 s."""
    words = ["vertrag", "strom", "rechnung", "garten", "auto", "versicherung", "miete", "steuer", "bank", "urlaub"]
    rows = []
    for d in range(500):
        sid = f"perf{d:08d}"
        rows += chunks(sid, f"Dokument {d}", [(f"{words[(d + i) % 10]} {words[(d * 3 + i) % 10]} Text {d} {i}", str(i + 1))
                       for i in range(10)], title=f"Dokument {d}", doc_type="Document", parents=[],
                       document_date=dt(2020 + d % 5, 1 + d % 12, 1))
        await data.source(sid, "document")
    await live.put("document", rows)
    assert len(rows) >= 5000
    times = []
    for i in range(100):
        t0 = time.perf_counter()
        r = await live.call("search_documents", user, {"query": words[i % 10], "limit": 5 + i % 5})
        times.append(time.perf_counter() - t0)
        assert "error" not in r and r["count"] >= 5
    p95 = statistics.quantiles(times, n=20)[18]
    assert p95 < 1.5, f"p95 {p95:.3f}s"
    # a call that exceeds the time limit ends with 'nicht verfügbar'
    live.weaviate.timeout = 0.0001
    r = await live.call("search_documents", user, {"query": "strom"})
    assert r["error"] == "search_unavailable"
