"""PROJ-176: review needs (counts, list, detail, check/uncheck, access, load)."""
import time
from datetime import date

import pytest

from tests.conftest import USERS


async def doc(env, n, dtype="Document", title=None, doc_date=date(2026, 11, 1), deleted=False, uncertain=None,
              lang_uncertain=None, summary="Zusammenfassung", confidence=0.55, states=None):
    """Source t<n> with a doc_documents row."""
    sid = await env.source(n, title=title, deleted=deleted, states=states)
    await env.execute(
        "INSERT INTO alice.doc_documents (id, type, title, summary, document_date, classification_confidence, "
        "classification_uncertain, summary_language_uncertain, markdown_path) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, 'x.md')",
        sid, dtype, title, summary, doc_date, confidence, uncertain, lang_uncertain)
    return sid


async def statement(env, n, difference=50, opening=1000, closing=900, mismatch=True, bookings=(-200, 50), **kw):
    sid = await doc(env, n, "BankStatement", **kw)
    await env.execute("INSERT INTO alice.doc_bank_statements (document_id, opening_balance, closing_balance, currency, "
                      "balance_mismatch, balance_difference) VALUES ($1, $2, $3, 'EUR', $4, $5)",
                      sid, opening, closing, mismatch, difference)
    for i, a in enumerate(bookings, 1):
        await env.execute("INSERT INTO alice.doc_bank_transactions (document_id, position, amount) VALUES ($1, $2, $3)",
                          sid, i, a)
    return sid


async def settlement(env, n, mismatch=False, difference=None, with_tx=False, **kw):
    sid = await doc(env, n, "SecuritySettlement", **kw)
    await env.execute(
        "INSERT INTO alice.doc_security_settlements (document_id, transaction_type, quantity, currency, amount_mismatch, "
        "amount_difference, depot_number, isin, transaction_date, gross_amount) "
        "VALUES ($1, 'buy', 10, 'EUR', $2, $3, 'D1', 'DE0001', '2026-01-01', 100)", sid, mismatch, difference)
    if with_tx:
        await tx(env, sid)
    return sid


async def tx(env, sid, action="buy", unmatched=False, cancelled_order=None, order="A1"):
    dep = await env.fetchval("INSERT INTO alice.fin_depots (bank, depot_number) VALUES ('B', 'D1') "
                             "ON CONFLICT (COALESCE(bank, ''), depot_number) DO UPDATE SET bank = 'B' RETURNING id")
    await env.execute("INSERT INTO alice.fin_instruments (isin) VALUES ('DE0001') ON CONFLICT DO NOTHING")
    await env.execute(
        "INSERT INTO alice.fin_transactions (document_id, depot_id, isin, action, quantity, trade_date, gross_amount, "
        "order_number, cancelled_order_number, cancellation_unmatched) VALUES ($1, $2, 'DE0001', $3, 1, '2026-01-01', 5, "
        "$4, $5, $6)", sid, dep, action, order, cancelled_order, unmatched)


@pytest.fixture
async def renv(env):
    await env.execute("TRUNCATE alice.etl_review_checks, alice.fin_transactions, alice.fin_depots, "
                      "alice.fin_instruments CASCADE")
    return env


async def test_counts_per_flag_including_zero(renv):
    await statement(renv, 1)
    await statement(renv, 2)
    await doc(renv, 3, uncertain=True)
    await doc(renv, 4, lang_uncertain=True)
    s = await settlement(renv, 5, mismatch=True, difference=3, with_tx=True)
    await tx(renv, await settlement(renv, 6), action="cancellation", unmatched=True, cancelled_order="X9", order="S1")
    r = (await renv.get("/etl/review")).json()
    assert r["open"] == 6 and set(r["flags"]) == {
        "balance_mismatch", "line_items_mismatch", "amount_mismatch", "settlement_without_transaction",
        "cancellation_unmatched", "classification_uncertain", "summary_language_uncertain"}
    f = {k: v["open"] for k, v in r["flags"].items()}
    assert f == {"balance_mismatch": 2, "line_items_mismatch": 0, "amount_mismatch": 1,
                 "settlement_without_transaction": 0, "cancellation_unmatched": 1, "classification_uncertain": 1,
                 "summary_language_uncertain": 1}, s  # AK-2
    assert (await renv.get("/etl/state")).json()["review"]["open"] == 6


async def test_list_sort_search_filter_and_two_flags(renv):
    a = await doc(renv, 1, uncertain=True, lang_uncertain=True, title="Alpha Brief", doc_date=date(2026, 5, 1))
    b = await doc(renv, 2, uncertain=True, title="Beta Brief", doc_date=date(2026, 9, 1))
    c = await doc(renv, 3, uncertain=True, title="Gamma", doc_date=None)
    r = (await renv.get("/etl/review/items")).json()
    assert r["total"] == 4  # AK-7: document with two flags twice
    assert [(i["id"], i["flag"]) for i in r["items"]] == [
        (b, "classification_uncertain"), (a, "classification_uncertain"), (a, "summary_language_uncertain"),
        (c, "classification_uncertain")]  # AK-4: newest first, without date last
    it = r["items"][0]
    assert it["title"] == "Beta Brief" and it["type"] == "Document" and it["values"]["confidence"] == 55
    only = (await renv.get("/etl/review/items", flag="summary_language_uncertain")).json()
    assert [i["id"] for i in only["items"]] == [a]
    assert [i["id"] for i in (await renv.get("/etl/review/items", q="gamma")).json()["items"]] == [c]
    assert [i["id"] for i in (await renv.get("/etl/review/items", q=b)).json()["items"]] == [b]  # AK-6
    assert (await renv.get("/etl/review/items", flag="nope")).status_code == 422


async def test_paging_120(renv):
    for n in range(1, 121):
        await doc(renv, n, uncertain=True)
    seen = []
    for off in (0, 50, 100):
        r = (await renv.get("/etl/review/items", limit=50, offset=off)).json()
        assert r["total"] == 120
        seen += [i["id"] for i in r["items"]]
    assert len(set(seen)) == 120  # AK-5


async def test_deleted_source_not_counted(renv):
    await doc(renv, 1, uncertain=True, deleted=True)
    await doc(renv, 2, uncertain=True)
    assert (await renv.get("/etl/review")).json()["open"] == 1  # AK-8
    assert (await renv.get("/etl/review/items")).json()["total"] == 1


@pytest.mark.parametrize("state,expected", [("done", 1), ("pending", 0), ("running", 0), ("failed", 0)])
async def test_settlement_without_transaction_only_with_database_done(renv, state, expected):
    sid = await settlement(renv, 1, states={"database": state})
    await renv.execute("UPDATE alice.doc_security_settlements SET depot_number = NULL, isin = NULL "
                       "WHERE document_id = $1", sid)
    r = (await renv.get("/etl/review/items", flag="settlement_without_transaction")).json()
    assert r["total"] == expected  # AK-9
    if expected:
        assert r["items"][0]["values"]["missing"] == ["depot_number", "isin"]  # AK-12


async def test_settlement_with_transaction_is_not_flagged(renv):
    await settlement(renv, 1, with_tx=True)
    assert (await renv.get("/etl/review")).json()["open"] == 0


async def test_detail_values(renv):
    sid = await statement(renv, 1)
    d = (await renv.get(f"/etl/sources/{sid}")).json()
    v = d["review"][0]["values"]
    assert d["review"][0]["flag"] == "balance_mismatch" and d["review"][0]["checked"] is False
    assert (v["opening_balance"], v["booked_sum"], v["expected_closing"], v["closing_balance"], v["difference"]) == (
        1000, -150, 850, 900, 50)  # AK-11
    plain = await doc(renv, 2)
    assert (await renv.get(f"/etl/sources/{plain}")).json()["review"] == []  # AK-13


async def test_detail_amount_mismatch_and_missing(renv):
    sid = await settlement(renv, 1, mismatch=True, difference=None, with_tx=True)
    v = (await renv.get(f"/etl/sources/{sid}")).json()["review"][0]
    assert v["flag"] == "amount_mismatch" and v["values"]["difference"] is None  # EC-4
    assert v["values"]["action"] == "buy" and v["values"]["fees"] is None
    inv = await doc(renv, 2, "Invoice")
    await renv.execute("INSERT INTO alice.doc_invoices (document_id, amount_net, amount_gross, currency, "
                       "line_items_mismatch, line_items_difference) VALUES ($1, 100, 119, 'EUR', TRUE, 1.5)", inv)
    await renv.execute("INSERT INTO alice.doc_invoice_line_items (document_id, position, amount) VALUES ($1, 1, 60), "
                       "($1, 2, 40)", inv)
    v = (await renv.get(f"/etl/sources/{inv}")).json()["review"][0]["values"]
    assert (v["items_sum"], v["net"], v["gross"], v["difference"]) == (100, 100, 119, 1.5)


async def test_check_uncheck_event_and_untouched_data(renv):
    a = await doc(renv, 1, uncertain=True, lang_uncertain=True)
    before_doc = await renv.fetch("SELECT * FROM alice.doc_documents ORDER BY id")
    before_st = [tuple(r) for r in await renv.fetch("SELECT source_id, stage, state FROM alice.source_stages ORDER BY 1, 2")]
    item = (await renv.get("/etl/review/items", flag="classification_uncertain")).json()["items"][0]
    r = await renv.post(f"/etl/sources/{a}/review/classification_uncertain/check",
                        json={"compare_value": item["compare_value"]})
    assert r.status_code == 200 and r.json()["changed"] is True
    c = (await renv.get("/etl/review")).json()
    assert c["open"] == 1 and c["flags"]["classification_uncertain"] == {"open": 0, "checked": 1}  # AK-15/16
    assert (await renv.get("/etl/review/items", flag="classification_uncertain")).json()["total"] == 0
    ck = (await renv.get("/etl/review/items", status="checked")).json()["items"]
    assert len(ck) == 1 and ck[0]["checked_by"] == "etl-admin" and ck[0]["checked_at"]  # AK-17
    assert (await renv.get("/etl/review/items", status="all")).json()["total"] == 2
    ev = await renv.fetch("SELECT event, message FROM alice.source_events WHERE source_id = $1", a)
    assert [e["event"] for e in ev] == ["review_checked"] and "classification_uncertain" in ev[0]["message"]
    # a second tab: nothing changes, no error, no second event (EC-3)
    r = await renv.post(f"/etl/sources/{a}/review/classification_uncertain/check",
                        json={"compare_value": item["compare_value"]})
    assert r.status_code == 200 and r.json()["changed"] is False
    assert len(await renv.fetch("SELECT 1 FROM alice.source_events WHERE source_id = $1", a)) == 1
    r = await renv.http.delete(f"/etl/sources/{a}/review/classification_uncertain/check", headers=renv.headers())
    assert r.status_code == 200 and r.json()["changed"] is True  # AK-18
    assert (await renv.get("/etl/review")).json()["open"] == 2
    r = await renv.http.delete(f"/etl/sources/{a}/review/classification_uncertain/check", headers=renv.headers())
    assert r.status_code == 200 and r.json()["changed"] is False
    assert [e["event"] for e in await renv.fetch("SELECT event FROM alice.source_events WHERE source_id = $1 "
                                                 "ORDER BY id", a)] == ["review_checked", "review_unchecked"]
    # AK-23
    assert [tuple(r) for r in await renv.fetch("SELECT * FROM alice.doc_documents ORDER BY id")] == [tuple(r) for r in before_doc]
    assert [tuple(r) for r in await renv.fetch("SELECT source_id, stage, state FROM alice.source_stages ORDER BY 1, 2")] == before_st


async def test_check_survives_rewrite_and_expires_on_change(renv):
    sid = await statement(renv, 1)
    cmp = (await renv.get("/etl/review/items")).json()["items"][0]["compare_value"]
    await renv.post(f"/etl/sources/{sid}/review/balance_mismatch/check", json={"compare_value": cmp})
    # rebuild of the document data: rows are deleted and written again with the same value (AK-19)
    await renv.execute("DELETE FROM alice.doc_documents WHERE id = $1", sid)
    sid2 = await renv.fetchval("SELECT $1::text", sid)
    await renv.execute("INSERT INTO alice.doc_documents (id, type, markdown_path) VALUES ($1, 'BankStatement', 'x.md')", sid2)
    await renv.execute("INSERT INTO alice.doc_bank_statements (document_id, balance_mismatch, balance_difference) "
                       "VALUES ($1, TRUE, 50.00)", sid2)
    assert (await renv.get("/etl/review")).json()["open"] == 0
    # value changes: 50 -> 70 (AK-20); the check is invalid and the old value is rejected (EC-2)
    await renv.execute("UPDATE alice.doc_bank_statements SET balance_difference = 70 WHERE document_id = $1", sid2)
    assert (await renv.get("/etl/review")).json()["open"] == 1
    r = await renv.post(f"/etl/sources/{sid}/review/balance_mismatch/check", json={"compare_value": cmp})
    assert r.status_code == 409 and r.json()["error"] == "changed"
    # back to 50: the check applies again (EC-5)
    await renv.execute("UPDATE alice.doc_bank_statements SET balance_difference = 50 WHERE document_id = $1", sid2)
    assert (await renv.get("/etl/review")).json()["open"] == 0
    # flag gone: in no filter (AK-22)
    await renv.execute("UPDATE alice.doc_bank_statements SET balance_mismatch = FALSE WHERE document_id = $1", sid2)
    assert (await renv.get("/etl/review/items", status="all")).json()["total"] == 0


async def test_classification_check_ignores_confidence_but_not_type(renv):
    sid = await doc(renv, 1, dtype="Invoice", uncertain=True, confidence=0.5)
    await renv.execute("INSERT INTO alice.doc_invoices (document_id) VALUES ($1)", sid)
    await renv.post(f"/etl/sources/{sid}/review/classification_uncertain/check", json={"compare_value": "Invoice"})
    await renv.execute("UPDATE alice.doc_documents SET classification_confidence = 0.6 WHERE id = $1", sid)
    assert (await renv.get("/etl/review")).json()["open"] == 0  # AK-21
    await renv.execute("UPDATE alice.doc_documents SET type = 'Document' WHERE id = $1", sid)
    assert (await renv.get("/etl/review")).json()["open"] == 1


async def test_check_unknown_flag_or_source_404(renv):
    sid = await doc(renv, 1)
    for s, f in ((sid, "balance_mismatch"), ("t99999999999", "classification_uncertain"), (sid, "bogus"), ("x", "bogus")):
        r = await renv.post(f"/etl/sources/{s}/review/{f}/check", json={"compare_value": ""})
        assert r.status_code == 404, (s, f)


async def test_summary_changes_reopen(renv):
    sid = await doc(renv, 1, lang_uncertain=True, summary="eins")
    cmp = (await renv.get("/etl/review/items")).json()["items"][0]["compare_value"]
    await renv.post(f"/etl/sources/{sid}/review/summary_language_uncertain/check", json={"compare_value": cmp})
    assert (await renv.get("/etl/review")).json()["open"] == 0
    await renv.execute("UPDATE alice.doc_documents SET summary = 'zwei' WHERE id = $1", sid)
    assert (await renv.get("/etl/review")).json()["open"] == 1


@pytest.mark.parametrize("role", ["haushalt", "guest", None])
async def test_access(renv, role):
    sid = await doc(renv, 1, uncertain=True)
    calls = [("GET", "/etl/review"), ("GET", "/etl/review/items"),
             ("POST", f"/etl/sources/{sid}/review/classification_uncertain/check"),
             ("DELETE", f"/etl/sources/{sid}/review/classification_uncertain/check")]
    for method, path in calls:
        h = renv.headers(role) if role else {}
        r = await renv.http.request(method, path, headers=h, json={"compare_value": "Document"} if method == "POST" else None)
        assert r.status_code == (403 if role else 401), (method, path)
    assert await renv.fetchval("SELECT count(*) FROM alice.etl_review_checks") == 0
    assert (await renv.get("/etl/review")).json()["open"] == 1


async def test_load_60000_sources_5000_flags(renv):
    async with renv.pool.acquire() as con:
        await con.execute(
            "INSERT INTO alice.sources (id, kind, hash, title, path) SELECT 'z' || lpad(g::text, 11, '0'), 'document', "
            "'sha256:z' || g, 'Quelle ' || g, 'x/z' || g || '.md' FROM generate_series(1, 60000) g")
        await con.execute(
            "INSERT INTO alice.doc_documents (id, type, summary, document_date, classification_uncertain, "
            "summary_language_uncertain, markdown_path) SELECT id, (ARRAY['Invoice','BankStatement','SecuritySettlement',"
            "'Contract','Document'])[1 + (hashtext(id) & 3)], 's' || id, DATE '2020-01-01' + (hashtext(id) & 1023), "
            "hashtext(id) % 25 = 0, hashtext(id) % 29 = 0, 'x.md' FROM alice.sources WHERE id LIKE 'z%'")
        await con.execute("INSERT INTO alice.doc_bank_statements (document_id, balance_mismatch, balance_difference) "
                          "SELECT id, hashtext(id) % 23 = 0, 5 FROM alice.doc_documents WHERE type = 'BankStatement'")
        await con.execute("INSERT INTO alice.doc_security_settlements (document_id, amount_mismatch) "
                          "SELECT id, hashtext(id) % 31 = 0 FROM alice.doc_documents WHERE type = 'SecuritySettlement'")
        await con.execute("INSERT INTO alice.source_stages (source_id, stage, state) SELECT id, 'database', 'done' "
                          "FROM alice.sources WHERE id LIKE 'z%'")
        await con.execute("ANALYZE")
    total = (await renv.get("/etl/review")).json()["open"]
    assert total > 1000
    timings = {}
    for name, path, params in (("counts", "/etl/review", {}), ("state", "/etl/state", {}),
                               ("page", "/etl/review/items", {"limit": 50, "offset": 500}),
                               ("flag", "/etl/review/items", {"flag": "balance_mismatch"}),
                               ("search", "/etl/review/items", {"q": "Quelle 4711"})):
        await renv.get(path, **params)
        t = time.perf_counter()
        r = await renv.get(path, **params)
        timings[name] = time.perf_counter() - t
        assert r.status_code == 200
    print(timings)
    assert all(v < 1.0 for v in timings.values()), timings
