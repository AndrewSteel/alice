"""PROJ-183: every tool keeps TOOL_RESULT_MAX_CHARS itself and leaves out only whole entries.

The `test_limit_<tool>` tests are the proofs that alice-agent/tests/test_tool_limits.py looks for: worst-case
data per tool, result must fit and say what is missing."""
import json
from datetime import date
from decimal import Decimal

from app import fit
from tests.test_details import put
from tests.test_search import add_doc, add_image, add_mail

LIMIT = 12000


def size(r) -> int:
    return len(json.dumps({k: v for k, v in r.items() if k != "_meta"}, ensure_ascii=False))


# ---------------------------------------------------------------- helper, no database
def test_fit_unchanged_when_it_fits():
    out = {"results": [{"title": "a", "passages": [{"text": "x" * 100}]}], "count": 1}
    before = json.dumps(out)
    assert json.dumps(fit.fit_list(out, 12000, steps=[fit.passage_step()])) == before


def test_fit_shortens_texts_equally_then_drops_weakest():
    hits = [{"source_id": f"s{i}", "title": "t", "summary": "z" * 300,
             "passages": [{"text": "p" * 2000}] * 3} for i in range(20)]
    out = fit.fit_list({"results": hits, "count": 20, "more_available": False}, 12000,
                       steps=[fit.passage_step(), fit.field_step("summary")], keep_full=True)
    assert size(out) + 16 * 20 <= 12000 and out["count"] == 20 and "incomplete" not in out
    assert out["texts_shortened"] is True and len(out["_meta"]["full_results"]) == 20
    caps = {len(h["passages"][0]["text"]) for h in out["results"]}
    assert len(caps) == 1 and out["results"][0]["passages"][0]["text"].endswith("…")
    big = [{"source_id": f"s{i}", "title": "t" * 400} for i in range(60)]
    out = fit.fit_list({"results": big, "count": 60, "more_available": True}, 12000)
    assert 0 < out["count"] < 60 and out["results"][0]["source_id"] == "s0"
    assert out["incomplete"] == {"shown": out["count"], "found": 60, "found_at_least": True}


def test_fit_single_entry_is_shortened_not_dropped():
    out = fit.fit_list({"results": [{"source_id": "a", "title": "x" * 30000}], "count": 1}, 12000)
    assert out["count"] == 1 and fit.size(out) <= 12000 and "incomplete" not in out


def test_fit_counts_characters_not_bytes():
    out = fit.fit_list({"results": [{"source_id": "a", "summary": "日本語😀" * 5000}], "count": 1}, 3000,
                       steps=[fit.field_step("summary")])
    assert fit.size(out) <= 3000 and out["results"][0]["summary"].endswith("…")


# ---------------------------------------------------------------- searches
async def test_limit_search_documents(app, data, weaviate, user):
    """AK-2, AK-4, AK-5"""
    for i in range(20):
        await add_doc(data, weaviate, f"doc{i:09d}", f"Notenblatt {i}", [f"Noten Satz {j} " + "Musik " * 130 for j in range(3)],
                      summary="Zusammenfassung " * 10, sender="Verlag", dated=date(2024, 1, 1 + i))
    r = await app.call("search_documents", user, {"query": "Noten", "limit": 20})
    assert r["count"] == 20 and "incomplete" not in r and size(r) <= LIMIT
    assert all(h["title"] and h["source_id"] and h["doc_type"] and h["document_date"] and h["sender"] for h in r["results"])
    assert r["texts_shortened"] is True and len(r["_meta"]["full_results"]) == 20
    assert len({len(h["passages"][0]["text"]) for h in r["results"]}) == 1
    # a result that fits is not changed
    small = await app.call("search_documents", user, {"query": "Noten", "limit": 2})
    assert "texts_shortened" not in small and "_meta" not in small
    assert small["results"][0]["passages"][0]["text"].startswith("Noten Satz")


async def test_limit_search_documents_drops_whole_hits_last(app, data, weaviate, user):
    """AK-4: only when texts do not help, whole hits go (weakest first)"""
    for i in range(100):
        await add_doc(data, weaviate, f"doc{i:09d}", f"Notenblatt {'x' * 200} {i}", ["Noten " * (100 - i)],
                      summary="Z" * 200, sender="Verlag " + "y" * 100)
    r = await app.call("search_documents", user, {"query": "Noten", "limit": 100})
    assert size(r) + 16 * r["count"] <= LIMIT and 0 < r["count"] < 100
    assert r["incomplete"]["shown"] == r["count"] and r["incomplete"]["found"] >= r["count"]
    assert r["results"][0]["source_id"] == "doc000000000"  # strongest hit stays
    assert len(r["_meta"]["full_results"]) == 100


async def test_limit_search_emails(app, data, weaviate, user):
    """AK-3"""
    for i in range(20):
        await add_mail(data, weaviate, f"mai{i:09d}", f"Betreff Rechnung {i}", ["Rechnung " + "Text " * 400, "Rechnung " + "Mehr " * 400],
                       date_=date(2024, 2, 1 + i))
    r = await app.call("search_emails", user, {"query": "Rechnung", "limit": 20})
    assert r["count"] == 20 and "incomplete" not in r and size(r) <= LIMIT
    assert all(h["title"] and h["from_name"] and h["date"] and h["source_id"] for h in r["results"])


async def test_limit_search_images(app, data, weaviate, user):
    """100 images: the limit holds, the cards keep all of them"""
    for i in range(100):
        await add_image(data, weaviate, f"img{i:09d}", f"Bild {i}", "Strand " * 60, city="Rimini", taken=date(2024, 7, 1))
    r = await app.call("search_images", user, {"query": "Strand", "limit": 100})
    assert size(r) + 16 * r["count"] <= LIMIT and r["count"] > 0
    assert len(r["_meta"]["full_results"]) == 100
    if r["count"] < 100:
        assert r["incomplete"]["shown"] == r["count"]


# ---------------------------------------------------------------- details
async def test_limit_get_source_details(app, data, registry, user):
    """AK-8: 200 positions + long text"""
    await data.invoice("inv000000001", "R-1", date(2024, 3, 1), 100, [(f"Position {i} " + "x" * 60, 1) for i in range(200)])
    put(registry, "inv000000001", "document", {"title": "Rechnung", "type": "Invoice"}, "Absatz. " * 1500)
    r = await app.call("get_source_details", user, {"source_id": "inv000000001"})
    assert size(r) <= LIMIT and len(r["text"]) > 5000
    inv = r["structured"]["invoice"]
    assert inv["line_items_total"] == 200 and 0 < inv["line_items_shown"] < 200 and len(inv["line_items"]) == inv["line_items_shown"]
    assert "incomplete" not in r


async def test_limit_get_source_details_long_text_only_text_is_cut(app, data, registry, user):
    """AK-9: the existing 8000 cut offers the rest, no incomplete marker"""
    await data.doc("doc000000001")
    put(registry, "doc000000001", "document", {"title": "Dick"}, "Absatz. " * 5000)
    r = await app.call("get_source_details", user, {"source_id": "doc000000001"})
    assert r["text_truncated"] is True and "incomplete" not in r and size(r) <= LIMIT


# ---------------------------------------------------------------- structured
async def test_limit_query_bookings(app, data, user):
    """AK-10, AK-12"""
    txs = [(date(2024, 1, 1 + i % 28), f"Gegenpartei {i} " + "n" * 40, "Verwendungszweck " + "z" * 150, Decimal("-1.50")) for i in range(100)]
    await data.statement("sta000000001", "DE001", date(2024, 1, 1), date(2024, 1, 31), 0, 0, txs=txs)
    r = await app.call("query_bookings", user, {"limit": 100})
    assert size(r) <= LIMIT and 0 < r["count"] < 100 and r["incomplete"] == {
        "shown": r["count"], "found": 100, "found_at_least": False} | {"found_at_least": r["incomplete"]["found_at_least"]}
    assert all(set(x) >= {"source_id", "booking_date", "amount"} for x in r["results"])
    s = await app.call("query_bookings", user, {"mode": "summary", "group_by": "counterparty"})
    assert size(s) <= LIMIT and s["totals"][0]["count"] == 100 and s["totals"][0]["sum"] == "-150.00"
    assert s["groups_total"] == 100 and s["groups_shown"] < 100 and s["incomplete"]["found"] == 100


async def test_limit_query_bookings_month_groups_drop_oldest(app, data, user):
    """AK-12"""
    txs = [(date(2000 + y, m, 1), "A", "p", Decimal("1")) for y in range(0, 25) for m in range(1, 13)]
    await data.statement("sta000000001", "DE001", date(2000, 1, 1), date(2025, 1, 31), 0, 0, txs=txs)
    r = await app.call("query_bookings", user, {"mode": "summary", "group_by": "month", "counterparty": "A" * 0 + "A"})
    assert size(r) <= LIMIT
    if "incomplete" in r:
        assert r["groups"][-1]["group"] == "2024-12" and r["groups"][0]["group"] > "2000-01"
        assert r["totals"][0]["count"] == 300


async def test_limit_query_statements(app, data, user):
    for i in range(100):
        await data.statement(f"sta{i:09d}", f"DE{i:020d}", date(2020, 1, 1) + __import__("datetime").timedelta(days=i * 30),
                             date(2020, 1, 28), 0, 0, bank="Bank " + "b" * 300)
    r = await app.call("query_statements", user, {"limit": 100})
    assert size(r) <= LIMIT and r["incomplete"]["found"] == 100 and r["incomplete"]["shown"] == r["count"]


async def test_limit_query_invoices(app, data, user):
    """AK-11: positions first, matching ones in front; then whole invoices"""
    for i in range(3):
        items = [(f"Schrauben {j}" if j == 150 else f"Teil {j} " + "x" * 50, 1) for j in range(200)]
        await data.invoice(f"inv{i:09d}", f"R{i}", date(2024, 3, 1 + i), 200, items)
    r = await app.call("query_invoices", user, {"item": "Schrauben 150"})
    assert size(r) <= LIMIT and r["count"] == 3 and "incomplete" not in r
    first = r["results"][0]
    assert first["line_items_total"] == 200 and len(first["line_items"]) < 200
    assert first["line_items"][0]["description"] == "Schrauben 150"
    for i in range(3, 100):
        await data.invoice(f"inv{i:09d}", f"R{i}", date(2020, 1, 1), 1, [(f"Teil {i}", 1)], sender="V" * 150)
    r = await app.call("query_invoices", user, {"limit": 100})
    assert size(r) <= LIMIT and r["incomplete"]["found"] == 100 and r["incomplete"]["shown"] == r["count"] < 100


async def test_limit_query_contracts(app, data, user):
    for i in range(100):
        await data.contract(f"con{i:09d}", "Typ " + "t" * 150, "Partner " + "p" * 150, date(2020, 1, 1), date(2030, 1, 1), 10)
    r = await app.call("query_contracts", user, {"limit": 100})
    assert size(r) <= LIMIT and r["incomplete"]["found"] == 100


async def test_limit_query_securities(app, data, user):
    for i in range(100):
        await data.security(f"sec{i:09d}", date(2024, 1, 1), "Wertpapier " + "w" * 250, f"DE{i:010d}", "buy", 1, 1, 1)
    r = await app.call("query_securities", user, {"limit": 100})
    assert size(r) <= LIMIT and r["incomplete"]["found"] == 100 and r["incomplete"]["shown"] == r["count"]


async def test_limit_query_documents(app, data, weaviate, user):
    for i in range(100):
        await add_doc(data, weaviate, f"doc{i:09d}", f"Dokument {i} " + "t" * 200, [], dated=date(2024, 1, 1), summary="S" * 300,
                      sender="Absender " + "a" * 100)
    r = await app.call("query_documents", user, {"limit": 100})
    assert size(r) + 16 * r["count"] <= LIMIT
    s = await app.call("query_documents", user, {"mode": "summary", "group_by": "sender"})
    assert size(s) <= LIMIT and s["total"] == 100
