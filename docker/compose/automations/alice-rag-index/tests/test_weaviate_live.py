"""Against a real Weaviate (test-weaviate, vectorizer none): the collections from schemas/*-chunk.json, a
small test vectorizer (bag of words) instead of text2vec-transformers. Skipped without TEST_WEAVIATE_URL:

  docker compose -p sf-alice-test -f docker/test/compose.test.yml --profile weaviate up -d --wait test-weaviate
  TEST_WEAVIATE_URL=http://test-weaviate:8080 pytest tests/test_weaviate_live.py
"""
import hashlib
import json
import math
import os
import pathlib
import re
import shutil
import subprocess

import httpx
import pytest

from app.index import Index, Rejected, Unavailable
from app.source import HEAD, Settings, build

URL = os.environ.get("TEST_WEAVIATE_URL")
ROOT = pathlib.Path(__file__).resolve().parents[5]
SCHEMAS = {"document": "document-chunk.json", "email": "email-chunk.json", "image": "image-chunk.json"}
S = Settings()


def vectorize(texts):
    """Bag-of-words test vectorizer (stands in for text2vec-transformers)."""
    out = []
    for t in texts:
        v = [0.0] * 64
        for w in re.findall(r"\w+", t.lower()):
            v[int(hashlib.md5(w.encode()).hexdigest(), 16) % 64] += 1.0
        n = math.sqrt(sum(x * x for x in v)) or 1.0
        out.append([x / n for x in v])
    return out


def chunk_schema(name):
    schema = json.loads((ROOT / "schemas" / name).read_text())
    schema["vectorizer"] = "none"
    schema.pop("moduleConfig", None)
    for p in schema["properties"]:
        p.pop("moduleConfig", None)
    return schema


@pytest.fixture
async def live():
    if not URL:
        pytest.skip("TEST_WEAVIATE_URL not set")
    async with httpx.AsyncClient(base_url=URL, timeout=30) as c:
        for name in SCHEMAS.values():
            schema = chunk_schema(name)
            await c.delete(f"/v1/schema/{schema['class']}")
            r = await c.post("/v1/schema", json=schema)
            assert r.status_code == 200, r.text
        idx = Index(URL, 30, vectorize=vectorize)
        idx.http_raw = c
        yield idx
        await idx.close()
        for name in SCHEMAS.values():
            await c.delete(f"/v1/schema/{json.loads((ROOT / 'schemas' / name).read_text())['class']}")


async def put(idx, coll, sid, built):
    await idx.write(coll, sid, built, [c for c in built.chunks if c.kind != HEAD])
    await idx.write(coll, sid, built, [c for c in built.chunks if c.kind == HEAD])
    await idx.delete(coll, sid, keep=built.generation)


async def gql(idx, query):
    r = await idx.http_raw.post("/v1/graphql", json={"query": query})
    data = r.json()
    assert not data.get("errors"), data
    return data["data"]


def contract(pages=12):
    return "\n\n".join(f"## Seite {p}\n\n" + " ".join(
        f"Absatz {p}.{i}: Die Vertragsparteien vereinbaren Regelung {p}-{i} zur Laufzeit." for i in range(12))
        for p in range(1, pages + 1)) + "\n"


async def test_hybrid_finds_page_seven(live):  # AK-26
    sentence = "Die Kündigungsfrist für das Ferienhaus am Gardasee beträgt drei Monate zum Quartalsende."
    text = contract().replace("## Seite 7\n\n", "## Seite 7\n\n" + "Einleitung der Seite sieben. " * 6 + sentence + " ")
    sid = "contract0007"
    await put(live, "DocumentChunk", sid, build("document", {"title": "Mietvertrag", "type": "Contract"}, text, S))
    await put(live, "DocumentChunk", "otherdoc0001", build("document", {"title": "Anderes"}, contract(3), S))
    vec = json.dumps(vectorize([sentence])[0])
    data = await gql(live, '{ Get { DocumentChunk(hybrid: {query: %s, vector: %s, alpha: 0.5}, limit: 3) '
                           '{ source_id page page_type text } } }' % (json.dumps(sentence), vec))
    top = data["Get"]["DocumentChunk"][0]
    assert top["source_id"] == sid and top["page"] == "7" and top["page_type"] == "Seite" and "Gardasee" in top["text"]
    bm25 = await gql(live, '{ Get { DocumentChunk(bm25: {query: "Gardasee Ferienhaus"}, limit: 1) { source_id page } } }')
    assert bm25["Get"]["DocumentChunk"][0] == {"source_id": sid, "page": "7"}


async def test_image_search(live):  # AK-21, AK-22, AK-27
    imgs = {
        "img000000001": ({"title": "Strand", "taken": "2024-07-15T14:22:00", "location": {
            "city": "Rimini", "district": "Marina Centro", "country": "Italien", "country_code": "IT"}},
            "Ein Sandstrand mit bunten Sonnenschirmen."),
        "img000000002": ({"title": "Hafen", "taken": "2024-08-02T09:00:00", "location": {
            "city": "Cesenatico", "district": "Rimini-Nord", "country": "Italien", "country_code": "IT"}},
            "Fischerboote im Hafen am Morgen."),
        "img000000003": ({"title": "Berge", "taken": "2023-01-05T12:00:00", "location": {
            "city": "Innsbruck", "district": None, "country": "Österreich", "country_code": "AT"}},
            "Verschneite Berge und Sonnenschirmen-Verleih."),
        "img000000004": ({"title": "Ohne EXIF"}, "Sonnenschirmen auf einer Terrasse."),
    }
    for sid, (fm, desc) in imgs.items():
        await put(live, "ImageChunk", sid, build("image", fm, desc + "\n", S))
    # content search (keyword) incl. the image without EXIF/GPS (AK-22)
    hits = await gql(live, '{ Get { ImageChunk(bm25: {query: "Sonnenschirmen"}, where: {path: ["chunk_kind"], '
                           'operator: Equal, valueText: "text"}) { source_id } } }')
    assert {h["source_id"] for h in hits["Get"]["ImageChunk"]} == {"img000000001", "img000000003", "img000000004"}
    # place by substring over city, district, country (AK-21)
    place = ('{operator: Or, operands: [{path: ["city"], operator: Like, valueText: "*rimi*"}, '
             '{path: ["district"], operator: Like, valueText: "*rimi*"}, '
             '{path: ["country"], operator: Like, valueText: "*rimi*"}]}')
    q = ('{ Get { ImageChunk(where: {operator: And, operands: [%s, {path: ["chunk_kind"], operator: Equal, '
         'valueText: "head"}]}, sort: [{path: ["taken"], order: desc}]) { source_id taken } } }' % place)
    rows = (await gql(live, q))["Get"]["ImageChunk"]
    assert [r["source_id"] for r in rows] == ["img000000002", "img000000001"]  # by capture time, newest first
    # exact count from the head chunks (AK-27)
    agg = await gql(live, '{ Aggregate { ImageChunk(where: {operator: And, operands: [%s, {path: ["chunk_kind"], '
                          'operator: Equal, valueText: "head"}]}) { meta { count } } } }' % place)
    assert agg["Aggregate"]["ImageChunk"][0]["meta"]["count"] == 2
    count = await gql(live, '{ Aggregate { ImageChunk(where: {path: ["chunk_kind"], operator: Equal, '
                            'valueText: "head"}) { meta { count } } } }')
    assert count["Aggregate"]["ImageChunk"][0]["meta"]["count"] == 4
    # date range on documents works the same way (AK-19): taken in summer 2024
    summer = await gql(live, '{ Aggregate { ImageChunk(where: {operator: And, operands: [{path: ["taken"], '
                             'operator: GreaterThanEqual, valueDate: "2024-06-01T00:00:00Z"}, {path: ["chunk_kind"], '
                             'operator: Equal, valueText: "head"}]}) { meta { count } } } }')
    assert summer["Aggregate"]["ImageChunk"][0]["meta"]["count"] == 2


async def test_document_and_mail_filters(live):  # AK-19, AK-20
    await put(live, "DocumentChunk", "invoice00001", build("document", {
        "title": "Stromrechnung", "type": "Invoice", "fields": {"document_date": "2026-10-14", "tags": ["strom"]}},
        "Arbeitspreis\n", S))
    await put(live, "DocumentChunk", "contract0001", build("document", {
        "title": "Vertrag", "type": "Contract", "fields": {"document_date": "2025-01-01"}}, "Laufzeit\n", S))
    q = ('{ Get { DocumentChunk(where: {operator: And, operands: [{path: ["doc_type"], operator: Equal, '
         'valueText: "Invoice"}, {path: ["document_date"], operator: GreaterThanEqual, valueDate: "2026-10-01T00:00:00Z"}, '
         '{path: ["chunk_kind"], operator: Equal, valueText: "head"}]}) { source_id tags } } }')
    assert (await gql(live, q))["Get"]["DocumentChunk"] == [{"source_id": "invoice00001", "tags": ["strom"]}]
    srt = await gql(live, '{ Get { DocumentChunk(where: {path: ["chunk_kind"], operator: Equal, valueText: "head"}, '
                          'sort: [{path: ["document_date"], order: asc}]) { source_id } } }')
    assert [r["source_id"] for r in srt["Get"]["DocumentChunk"]] == ["contract0001", "invoice00001"]
    await put(live, "EmailChunk", "mail00000001", build("email", {
        "title": "Angebot", "category": "Wichtig", "date": "2026-10-03T09:15:00+02:00",
        "from": {"name": "Erika", "address": "erika@example.invalid"}, "attachments": [{"filename": "a.pdf"}]},
        "Hallo\n", S))
    q = ('{ Get { EmailChunk(where: {operator: And, operands: [{path: ["category"], operator: Equal, valueText: "Wichtig"}, '
         '{path: ["date"], operator: LessThan, valueDate: "2026-10-04T00:00:00Z"}]}) { source_id has_attachments from_name } } }')
    rows = (await gql(live, q))["Get"]["EmailChunk"]
    assert rows and all(r == {"source_id": "mail00000001", "has_attachments": True, "from_name": "Erika"} for r in rows)


async def test_replace_delete_and_listing(live):  # AK-29, AK-30, AK-35, AK-47 (listing)
    sid = "replace00001"
    long = build("document", {"title": "Lang"}, contract(20), S)
    await put(live, "DocumentChunk", sid, long)
    assert await live.generations("DocumentChunk", sid) == {long.generation: len(long.chunks)}
    await put(live, "DocumentChunk", sid, long)  # unchanged again: same objects
    assert await live.generations("DocumentChunk", sid) == {long.generation: len(long.chunks)}
    short = build("document", {"title": "Kurz"}, contract(14), S)
    await put(live, "DocumentChunk", sid, short)
    assert await live.generations("DocumentChunk", sid) == {short.generation: len(short.chunks)}
    counts, heads = await live.sources("DocumentChunk")
    assert counts == {sid: len(short.chunks)} and heads == {sid}
    assert await live.delete("DocumentChunk", sid) == len(short.chunks)
    assert await live.sources("DocumentChunk") == ({}, set())


async def test_many_chunks_deleted_completely(live):  # EC-1: more chunks than one delete call removes
    sid = "manychunks01"
    big = build("document", {"title": "Groß"}, "Wort " * 120000, Settings(size=100, overlap=10, min_len=10))
    assert len(big.chunks) > 5000
    for i in range(0, len(big.chunks), 500):
        await live.write("DocumentChunk", sid, big, big.chunks[i:i + 500])
    assert (await live.generations("DocumentChunk", sid))[big.generation] == len(big.chunks)
    assert await live.delete("DocumentChunk", sid) == len(big.chunks)
    assert await live.generations("DocumentChunk", sid) == {}


async def test_rejected_and_unavailable(live):  # AK-42, AK-43
    built = build("document", {"title": "x"}, "Text\n", S)
    built.metadata["document_date"] = "kein Datum"  # Weaviate rejects the object
    with pytest.raises(Rejected):
        await live.write("DocumentChunk", "rejected0001", built, built.chunks)
    assert await live.missing(["DocumentChunk", "GibtEsNicht"]) == ["GibtEsNicht"]
    down = Index("http://127.0.0.1:9", 2)
    with pytest.raises(Unavailable):
        await down.ping()
    with pytest.raises(Unavailable):
        await down.write("DocumentChunk", "x", built, built.chunks)
    await down.close()


async def test_old_collections_untouched_and_names(live):  # AK-51
    r = await live.http_raw.get("/v1/schema")
    names = {c["class"] for c in r.json()["classes"]}
    assert {"DocumentChunk", "EmailChunk", "ImageChunk"} <= names
    old = {"Document", "Email", "Image", "Invoice", "BankStatement", "BankTransaction", "Contract", "SecuritySettlement"}
    assert not old & {"DocumentChunk", "EmailChunk", "ImageChunk"}


def test_setup_script_idempotent(tmp_path):  # AK-52
    if not URL:
        pytest.skip("TEST_WEAVIATE_URL not set")
    if not shutil.which("jq") or not shutil.which("curl"):
        pytest.skip("curl/jq not installed")
    (tmp_path / "scripts").mkdir()
    (tmp_path / "schemas").mkdir()
    shutil.copy(ROOT / "scripts" / "init-weaviate-schema.sh", tmp_path / "scripts")
    for f in (ROOT / "schemas").glob("*.json"):  # test Weaviate has no vectorizer modules
        (tmp_path / "schemas" / f.name).write_text(json.dumps(_strip(f)))
    c = httpx.Client(base_url=URL, timeout=30)
    try:
        for name in ("DocumentChunk", "EmailChunk", "ImageChunk"):
            c.delete(f"/v1/schema/{name}")
        run = lambda: subprocess.run(["bash", str(tmp_path / "scripts" / "init-weaviate-schema.sh"), URL],
                                     capture_output=True, text=True)
        first = run()
        assert "Creating collection 'DocumentChunk'... \x1b[0;32mOK" in first.stdout, first.stdout
        r = c.post("/v1/objects", json={"class": "ImageChunk", "properties": {"text": "bleibt", "source_id": "keep00000001"},
                                        "vector": [0.1] * 4})
        assert r.status_code == 200, r.text
        before = {n: c.get(f"/v1/schema/{n}").json() for n in ("DocumentChunk", "EmailChunk", "ImageChunk")}
        second = run()
        assert second.stdout.count("already exists") >= 3, second.stdout
        assert {n: c.get(f"/v1/schema/{n}").json() for n in before} == before
        objs = c.get("/v1/objects", params={"class": "ImageChunk"}).json()["objects"]
        assert [o["properties"]["text"] for o in objs] == ["bleibt"]
    finally:
        for f in (ROOT / "schemas").glob("*.json"):
            c.delete(f"/v1/schema/{json.loads(f.read_text())['class']}")
        c.close()


def _strip(path):
    schema = json.loads(path.read_text())
    schema["vectorizer"] = "none"
    schema.pop("moduleConfig", None)
    for p in schema.get("properties", []):
        p.pop("moduleConfig", None)
    return schema
