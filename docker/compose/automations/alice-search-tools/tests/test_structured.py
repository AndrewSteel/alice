"""AK-32..41, AK-43, AK-45, EC-10: structured queries."""
from datetime import date
from decimal import Decimal

from tests.conftest import dt


async def bookings(data):
    # two statements of one account: the booking 2024-01-31 'Strom' appears in both, the second one is the duplicate
    first = await data.statement("sta000000001", "DE001", date(2024, 1, 1), date(2024, 1, 31), 1000, 800, txs=[
        (date(2024, 1, 10), "Stadtwerke", "Abschlag Strom", Decimal("-50.10")),
        (date(2024, 1, 31), "Stadtwerke", "Abschlag Strom", Decimal("-50.10")),
        (date(2024, 1, 15), "Arbeitgeber", "Gehalt", Decimal("2500.00")),
    ])
    await data.statement("sta000000002", "DE001", date(2024, 1, 15), date(2024, 2, 28), 800, 600, txs=[
        (date(2024, 1, 31), "Stadtwerke", "Abschlag Strom", Decimal("-50.10"), first[1]),   # duplicate of booking #2 of the first statement
        (date(2024, 2, 10), "Stadtwerke", "Abschlag Strom", Decimal("-50.10")),
        (date(2024, 2, 12), "Supermarkt", "Einkauf", Decimal("-80.33")),
    ])
    await data.statement("sta000000003", "US999", date(2024, 2, 1), date(2024, 2, 29), 0, 0, bank="Chase", currency="USD", txs=[
        (date(2024, 2, 5), "Stadtwerke Inc", "Power", Decimal("-20.00")),
    ])


async def test_sum_counts_every_booking_once_and_is_exact(app, data, user):
    """AK-32"""
    await bookings(data)
    args = {"mode": "summary", "direction": "debit", "counterparty": "stadtwerke", "date_from": "2024-01-01",
            "date_to": "2024-12-31", "account": "DE001"}
    r = await app.call("query_bookings", user, args)
    assert r["totals"] == [{"currency": "EUR", "sum": "-150.30", "count": 3}]
    r = await app.call("query_bookings", user, {**args, "include_duplicates": True})
    assert r["totals"] == [{"currency": "EUR", "sum": "-200.40", "count": 4}]


async def test_group_by_month_with_sum_count_average(app, data, user):
    """AK-33"""
    await bookings(data)
    r = await app.call("query_bookings", user, {"mode": "summary", "group_by": "month", "counterparty": "stadtwerke",
                                                "account": "DE001"})
    g = {x["group"]: x for x in r["groups"]}
    assert g["2024-01"]["sum"] == "-100.20" and g["2024-01"]["count"] == 2 and Decimal(g["2024-01"]["average"]) == Decimal("-50.10")
    assert g["2024-02"]["sum"] == "-50.10" and g["2024-02"]["count"] == 1
    r = await app.call("query_bookings", user, {"mode": "summary", "group_by": "counterparty", "direction": "debit"})
    assert {x["group"] for x in r["groups"]} == {"Stadtwerke", "Supermarkt", "Stadtwerke Inc"}
    r = await app.call("query_bookings", user, {"mode": "summary", "group_by": "year", "direction": "credit"})
    assert r["groups"][0]["group"] == "2024" and r["groups"][0]["sum"] == "2500.00"


async def test_currencies_are_never_added(app, data, user):
    """AK-34"""
    await bookings(data)
    r = await app.call("query_bookings", user, {"mode": "summary", "counterparty": "stadtwerke"})
    assert sorted((t["currency"], t["sum"]) for t in r["totals"]) == [("EUR", "-150.30"), ("USD", "-20.00")]


async def test_booking_filters_and_source_id(app, data, user):
    """AK-35"""
    await bookings(data)
    r = await app.call("query_bookings", user, {"direction": "credit"})
    assert [b["purpose"] for b in r["results"]] == ["Gehalt"] and r["results"][0]["source_id"] == "sta000000001"
    assert r["results"][0]["amount"] == "2500.00"
    assert {b["counterparty"] for b in (await app.call("query_bookings", user, {"direction": "Ausgang"}))["results"]} == \
        {"Stadtwerke", "Supermarkt", "Stadtwerke Inc"}
    assert [b["counterparty"] for b in (await app.call("query_bookings", user, {"purpose": "einkauf"}))["results"]] == ["Supermarkt"]
    r = await app.call("query_bookings", user, {"amount_min": 60, "amount_max": "100"})
    assert [b["counterparty"] for b in r["results"]] == ["Supermarkt"]
    r = await app.call("query_bookings", user, {"account": "chase"})
    assert [b["source_id"] for b in r["results"]] == ["sta000000003"]
    r = await app.call("query_bookings", user, {"date_from": "2024-02-01", "date_to": "2024-02-11"})
    assert {b["booking_date"] for b in r["results"]} == {"2024-02-10", "2024-02-05"}
    dates = [b["booking_date"] for b in (await app.call("query_bookings", user, {}))["results"]]
    assert dates == sorted(dates, reverse=True)


async def test_statements_per_account(app, data, user):
    """AK-36"""
    await bookings(data)
    r = await app.call("query_statements", user, {"account": "DE001", "date_from": "2024-02-01", "date_to": "2024-02-29"})
    assert [s["source_id"] for s in r["results"]] == ["sta000000002"]
    s = r["results"][0]
    assert (s["period_from"], s["period_to"], s["opening_balance"], s["closing_balance"]) == ("2024-01-15", "2024-02-28", "800", "600")
    assert len((await app.call("query_statements", user, {"account": "DE001"}))["results"]) == 2
    r = await app.call("query_statements", user, {"mode": "summary", "group_by": "account"})
    assert {(g["group"], g["count"]) for g in r["groups"]} == {("DE001", 2), ("US999", 1)}


async def test_invoices_with_item_text(app, data, user):
    """AK-37"""
    await data.invoice("inv000000001", "R1", date(2024, 3, 1), Decimal("119.00"), [("Druckerpatronen schwarz", 80), ("Papier", 39)])
    await data.invoice("inv000000002", "R2", date(2024, 4, 1), Decimal("20.00"), [("Stifte", 20)], sender="Büro")
    await data.invoice("inv000000003", "R3", date(2023, 4, 1), Decimal("10.00"), [("Druckerpatronen farbig", 10)], sender="Büro")
    r = await app.call("query_invoices", user, {"item": "Druckerpatronen"})
    assert [(i["source_id"], i["amount_gross"]) for i in r["results"]] == [("inv000000001", "119.00"), ("inv000000003", "10.00")]
    assert [li["description"] for li in r["results"][0]["line_items"]] == ["Druckerpatronen schwarz", "Papier"]
    r = await app.call("query_invoices", user, {"mode": "summary", "group_by": "year", "sender": "vodafone"})
    assert r["groups"] == [{"group": "2024", "currency": "EUR", "sum": "119.00", "count": 1, "average": "119.0000"}]
    r = await app.call("query_invoices", user, {"amount_min": 15, "amount_max": 50})
    assert [i["source_id"] for i in r["results"]] == ["inv000000002"]
    assert (await app.call("query_invoices", user, {"mode": "summary", "group_by": "sender"}))["groups"][0]["group"] == "Büro"


async def test_contract_monthly_costs_of_running_contracts(app, data, user):
    """AK-38"""
    await data.contract("con000000001", "Internet", "Telekom", date(2022, 1, 1), None, monthly=Decimal("39.99"))
    await data.contract("con000000002", "Strom", "Stadtwerke", date(2021, 1, 1), date(2030, 1, 1), monthly=Decimal("60.01"))
    await data.contract("con000000003", "Zeitung", "Verlag", date(2018, 1, 1), date(2020, 1, 1), monthly=Decimal("20"))
    await data.contract("con000000004", "Versicherung", "Allianz", date(2020, 1, 1), None, annual=Decimal("240"))
    await data.contract("con000000005", "Wartung", "Heizung GmbH", date(2020, 1, 1), None)
    r = await app.call("query_contracts", user, {"mode": "summary"})
    eur = next(g for g in r["groups"] if g["currency"] == "EUR")
    assert eur["monthly_cost_sum"] == "100.00" and eur["with_monthly_cost"] == 2  # expired one is not included
    assert eur["annual_cost_sum"] == "240" and eur["count"] == 4 and r["without_amount"] == 1
    assert "nicht ineinander umgerechnet" in r["note"]
    r = await app.call("query_contracts", user, {"mode": "summary", "include_expired": True})
    assert next(g for g in r["groups"] if g["currency"] == "EUR")["monthly_cost_sum"] == "120.00"
    r = await app.call("query_contracts", user, {"partner": "telekom"})
    assert [c["source_id"] for c in r["results"]] == ["con000000001"]
    r = await app.call("query_contracts", user, {"running_on": "2019-06-01"})
    assert {c["source_id"] for c in r["results"]} == {"con000000003"}


async def test_securities(app, data, user):
    """AK-39"""
    await data.security("sec000000001", date(2024, 1, 5), "Welt ETF", "IE00B4L5Y983", "buy", 10, Decimal("80.10"), Decimal("801.00"))
    await data.security("sec000000002", date(2024, 3, 5), "Welt ETF", "IE00B4L5Y983", "sell", 5, Decimal("90"), Decimal("450"))
    await data.security("sec000000003", date(2024, 3, 6), "Andere AG", "DE0001", "buy", 1, Decimal("5"), Decimal("5"))
    await data.security("sec000000004", date(2023, 5, 2), "Andere AG", "DE0001", "dividend", 1, Decimal("1"), Decimal("1"))
    await data.security("sec000000005", date(2023, 6, 2), "Andere AG", "DE0001", "distribution", 1, Decimal("2"), Decimal("2"))
    r = await app.call("query_securities", user, {"security": "ie00b4l5y983", "transaction_type": "Kauf",
                                                  "date_from": "2024-01-01", "date_to": "2024-12-31"})
    assert [(s["source_id"], s["quantity"], s["price"], s["settlement_amount"]) for s in r["results"]] == \
        [("sec000000001", "10", "80.10", "801.00")]
    r = await app.call("query_securities", user, {"mode": "summary", "group_by": "security", "transaction_type": "kauf"})
    assert {g["group"]: g["sum"] for g in r["groups"]} == {"IE00B4L5Y983": "801.00", "DE0001": "5"}
    # stored values are the English ones of the classification; German and English wording must both hit them
    for wording, expected in (("buy", 2), ("Kauf", 2), ("purchase", 2), ("sell", 1), ("Verkauf", 1), ("sale", 1),
                              ("Dividende", 1), ("Ausschüttung", 1)):
        r = await app.call("query_securities", user, {"transaction_type": wording})
        assert r["count"] == expected, wording


async def test_document_counts(app, data, user):
    """AK-40"""
    for i, (sender, y) in enumerate([("Vodafone", 2024), ("Vodafone", 2024), ("Vodafone", 2023), ("Telekom", 2024)]):
        await data.invoice(f"inv00000000{i}", f"R{i}", date(y, 5, 1), 10, sender=sender)
    await data.doc("doc000000001", "Document", sender="Vodafone", dated=date(2024, 2, 2))
    r = await app.call("query_documents", user, {"mode": "summary", "doc_type": "Invoice", "sender": "Vodafone",
                                                 "date_from": "2024-01-01", "date_to": "2024-12-31"})
    assert r["total"] == 2
    r = await app.call("query_documents", user, {"mode": "summary", "group_by": "type"})
    assert {g["group"]: g["count"] for g in r["groups"]} == {"Invoice": 4, "Document": 1}
    r = await app.call("query_documents", user, {"mode": "list", "doc_type": "Invoice", "sender": "Telekom"})
    assert [d["source_id"] for d in r["results"]] == ["inv000000003"] and r["total"] == 1


async def test_list_limit_and_summary_covers_everything(app, data, user):
    """AK-41"""
    for i in range(30):
        await data.invoice(f"inv0000000{i:02d}", f"R{i}", date(2024, 1, 1 + i % 28), 10)
    r = await app.call("query_invoices", user, {"limit": 10})
    assert r["count"] == 10 and r["more_available"] is True
    assert (await app.call("query_invoices", user, {}))["count"] == 20  # list default
    r = await app.call("query_invoices", user, {"mode": "summary"})
    assert r["totals"] == [{"currency": "EUR", "sum": "300", "count": 30}]


async def test_empty_summary_is_not_an_error(app, data, user):
    """EC-10"""
    r = await app.call("query_bookings", user, {"mode": "summary", "counterparty": "gibtsnicht"})
    assert "error" not in r and r["groups"] == [] and r["totals"] == [] and "Summe 0" in r["note"]
    assert (await app.call("query_bookings", user, {"counterparty": "gibtsnicht"}))["results"] == []


async def test_database_backlog_note(app, data, user):
    """AK-43"""
    for i in range(3):
        await data.source(f"doc00000000{i}", "document")
        await data.stage(f"doc00000000{i}", "database", "pending")
    r = await app.call("query_invoices", user, {"mode": "summary"})
    assert r["database_backlog"]["count"] == 3
    await data.pool.execute("UPDATE alice.source_stages SET state = 'done'")
    assert "database_backlog" not in await app.call("query_invoices", user, {})


async def test_spam_attachments_not_counted_unless_included(app, data, weaviate, user):
    """AK-16 (structured)"""
    await data.source("mail00000001", "email")
    weaviate.add("email", "mail00000001", "Spam", [], category="spam")
    await data.invoice("inv000000001", "R1", date(2024, 1, 1), 10, parents=["mail00000001"])
    await data.invoice("inv000000002", "R2", date(2024, 1, 1), 5)
    r = await app.call("query_invoices", user, {"mode": "summary"})
    assert r["totals"] == [{"currency": "EUR", "sum": "5", "count": 1}]
    r = await app.call("query_invoices", user, {"mode": "summary", "include_spam_attachments": True})
    assert r["totals"] == [{"currency": "EUR", "sum": "15", "count": 2}]


async def test_database_down_is_an_error(app, user, monkeypatch):
    """AK-45"""
    from app.store import DbDown

    async def boom(*a, **k):
        raise DbDown("Die Datenbank ist gerade nicht verfügbar.")
    monkeypatch.setattr(app.store, "fetch", boom)
    for tool in ("query_bookings", "query_invoices", "query_contracts", "query_documents"):
        r = await app.call(tool, user, {"mode": "summary"})
        assert r["error"] == "search_unavailable" and "groups" not in r and "results" not in r


async def test_statement_overlap_is_not_a_filter_error_and_weaviate_down(app, data, weaviate, user):
    """Without Weaviate the spam rule cannot be applied: explicit error instead of silently wrong sums."""
    weaviate.down = True
    assert (await app.call("query_bookings", user, {}))["error"] == "search_unavailable"
    r = await app.call("query_bookings", user, {"include_spam_attachments": True})
    assert "error" not in r


async def test_summary_carries_evidence_documents(app, data, user):
    """PROJ-151 AK-9: a sum names the documents behind it (at most 10) and their total."""
    await bookings(data)
    r = await app.call("query_bookings", user, {"mode": "summary", "counterparty": "stadtwerke", "account": "DE001"})
    assert {e["source_id"] for e in r["evidence"]} == {"sta000000001", "sta000000002"}
    assert r["evidence_total"] == 2 and all("title" in e for e in r["evidence"])
    r = await app.call("query_bookings", user, {"mode": "summary", "counterparty": "gibtesnicht"})
    assert "evidence" not in r
