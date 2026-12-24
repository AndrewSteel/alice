"""PROJ-173: finance data of securities settlements. Pure rules (finance.resolve) and end to end against
the throwaway PostgreSQL (AK-14–41)."""
import pathlib
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from app import finance
from app.convert import convert

from .conftest import ISIN, NOV, later, make_isin
from .test_convert import fm

SQL = pathlib.Path(__file__).resolve().parents[5] / "sql" / "rebuild-security-settlements.sql"
ISIN2 = make_isin("XS000000002")


def settle(**kw):
    base = {"document_date": "2026-09-01", "sender": "Musterbank", "bank": "Musterbank", "depot_number": "DEP-0001",
            "account_holder": "Erika Muster", "transaction_date": "2026-09-01", "value_date": "2026-09-03",
            "security_name": "Muster Welt ETF", "wkn": "A0TEST", "isin": ISIN, "transaction_type": "buy",
            "quantity": 10, "price": 50.0, "price_currency": "EUR", "gross_amount": 500.0, "gross_currency": "EUR",
            "settlement_amount": 505.0, "currency": "EUR", "exchange": "XETRA", "order_number": "A-1",
            "fees": [{"type": "commission", "amount": 4.0, "currency": "EUR"},
                     {"type": "Fremde Spesen", "amount": 1.0, "currency": "EUR"}]}
    return {**base, **kw}


# ---------------------------------------------------------------- pure rules
def T(i, action="buy", order="A", minutes=0, cancelled="A"):
    """A cancellation has its own order number `order` and names `cancelled` (PROJ-173)."""
    if action == "cancellation" and order == "A":
        order = "N"
    return {"id": i, "action": action, "order_number": order, "document_id": f"d{i:02d}",
            "cancelled_order_number": cancelled if action == "cancellation" else None,
            "captured": NOV + timedelta(minutes=minutes)}


def test_resolve_cancel_and_unmatched():
    r = finance.resolve([T(1, minutes=1), T(2, "cancellation", minutes=2)])
    assert r[1]["cancelled"] and r[1]["cancelled_by"] == 2 and r[2]["cancels"] == 1
    assert r[2]["cancelled"] and not r[2]["cancellation_unmatched"]
    r = finance.resolve([T(2, "cancellation", minutes=1), T(1, minutes=2)])  # storno first
    assert r[1]["cancelled_by"] == 2 and not r[2]["cancellation_unmatched"]
    r = finance.resolve([T(1, minutes=1), T(2, "cancellation", cancelled=None, minutes=2)])
    assert r[2]["cancellation_unmatched"] and not r[2]["cancelled"] and not r[1]["cancelled"]
    # the own order number of the cancellation is not the one of the original
    r = finance.resolve([T(1, minutes=1), T(2, "cancellation", order="A", cancelled="Z", minutes=2)])
    assert r[2]["cancellation_unmatched"] and not r[1]["cancelled"]


def test_resolve_duplicates():
    r = finance.resolve([T(1, minutes=1), T(2, minutes=2), T(3, order=None), T(4, order=None, minutes=1),
                         T(5, "sell", minutes=3)])
    assert r[2]["duplicate_of"] == 1 and r[1]["duplicate_of"] is None
    assert r[4]["duplicate_of"] is None and r[5]["duplicate_of"] is None


def test_resolve_storno_dup_and_correction():
    r = finance.resolve([T(1, minutes=1), T(2, "cancellation", minutes=2), T(3, "cancellation", minutes=3)])
    assert r[3]["duplicate_of"] == 2 and r[3]["cancellation_unmatched"] and r[1]["cancelled_by"] == 2
    r = finance.resolve([T(1, minutes=1), T(2, "cancellation", minutes=2), T(3, minutes=3)])  # correction
    assert r[3]["duplicate_of"] is None and not r[3]["cancelled"]
    r = finance.resolve([T(1, minutes=1), T(2, minutes=2), T(3, "cancellation", minutes=3)])  # AK-35
    assert r[1]["cancelled_by"] == 3 and r[2]["duplicate_of"] == 1 and not r[2]["cancelled"]


# ---------------------------------------------------------------- convert
def test_convert_finance():
    d = convert("abcdefghijkl", "x.md", fm("SecuritySettlement", settle(transaction_type="distribution")))
    assert d.finance["action"] == "dividend" and d.finance["quantity"] == Decimal(10)
    assert [f["fee_type"] for f in d.fees] == ["commission", "Fremde Spesen"]
    d = convert("abcdefghijkl", "x.md", fm("SecuritySettlement", settle(isin=None, quantity=None)))
    assert d.finance is None and "ISIN" in d.finance_skipped and "Stückzahl" in d.finance_skipped
    assert d.detail["depot_number"] == "DEP-0001"  # document tables as before (AK-40)


# ---------------------------------------------------------------- end to end
async def txs(env):
    return await env.fetch("SELECT t.*, d.bank, d.depot_number FROM alice.fin_transactions t "
                           "JOIN alice.fin_depots d ON d.id = t.depot_id ORDER BY t.id")


async def by_doc(env, sid):
    return await env.fetchrow("SELECT * FROM alice.fin_transactions WHERE document_id = $1", sid)


async def active(env):
    return await env.fetchval("SELECT count(*) FROM alice.fin_active_transactions")


async def test_buy_rows(env):  # AK-14, AK-24
    sid = await env.add("SecuritySettlement", settle(amount_mismatch=True, amount_difference=1.5))
    await env.run()
    t = await by_doc(env, sid)
    assert (t["action"], t["quantity"], t["price"], t["trade_date"], t["value_date"]) == (
        "buy", Decimal(10), Decimal("50.0"), date(2026, 9, 1), date(2026, 9, 3))
    assert (t["gross_amount"], t["gross_currency"], t["exchange"], t["order_number"]) == (
        Decimal("500.0"), "EUR", "XETRA", "A-1")
    assert t["amount_mismatch"] is True and t["amount_difference"] == Decimal("1.5")
    fees = await env.fetch("SELECT * FROM alice.fin_fees WHERE transaction_id = $1 ORDER BY position", t["id"])
    assert [(f["fee_type"], f["amount"]) for f in fees] == [("commission", Decimal("4.0")),
                                                            ("Fremde Spesen", Decimal("1.0"))]
    assert await env.fetchval("SELECT count(*) FROM alice.fin_depots") == 1
    inst = await env.fetchrow("SELECT * FROM alice.fin_instruments")
    assert (inst["isin"], inst["wkn"], inst["name"]) == (ISIN, "A0TEST", "Muster Welt ETF")


async def test_depots_instruments_and_master_data(env):  # AK-15, AK-16, EC-5
    await env.add("SecuritySettlement", settle(order_number="A-1", security_name="Alter Name", wkn="OLD",
                                               transaction_date="2026-01-05"))
    await env.add("SecuritySettlement", settle(order_number="A-2", security_name="Neuer Name", wkn="NEW",
                                               transaction_date="2026-08-05"))
    await env.add("SecuritySettlement", settle(order_number="A-3", bank="Andere Bank", transaction_date="2026-02-01"))
    await env.run()
    assert await env.fetchval("SELECT count(*) FROM alice.fin_depots") == 2
    assert await env.fetchval("SELECT count(*) FROM alice.fin_instruments") == 1
    assert await env.fetchval("SELECT count(*) FROM alice.fin_transactions") == 3
    inst = await env.fetchrow("SELECT * FROM alice.fin_instruments")
    assert (inst["wkn"], inst["name"]) == ("NEW", "Neuer Name")


async def test_required_fields_missing(env):  # AK-17, AK-40, EC-7
    sids = [await env.add("SecuritySettlement", settle(**{k: None}), captured=later(i))
            for i, k in enumerate(["isin", "depot_number", "transaction_date", "quantity", "gross_amount",
                                   "transaction_type"])]
    await env.run()
    assert await env.fetchval("SELECT count(*) FROM alice.fin_transactions") == 0
    assert await env.fetchval("SELECT count(*) FROM alice.doc_security_settlements") == 6
    assert all([(await env.stage(s))["state"] == "done" for s in sids])


async def test_dividend_reinvest_distribution(env):  # AK-18, AK-19
    a = await env.add("SecuritySettlement", settle(transaction_type="dividend", dividend_per_unit=1.25,
                                                   dividend_currency="EUR", order_number="D-1"))
    b = await env.add("SecuritySettlement", settle(transaction_type="reinvest", order_number="R-1"))
    c = await env.add("SecuritySettlement", settle(transaction_type="distribution", order_number="D-2"))
    await env.run()
    ta, tb, tc = [await by_doc(env, s) for s in (a, b, c)]
    assert (ta["action"], ta["dividend_per_unit"], tb["action"], tc["action"]) == (
        "dividend", Decimal("1.25"), "reinvest", "dividend")


async def test_hand_correction_delete_and_type_change(env):  # AK-20, AK-21, AK-22, EC-6
    sid = await env.add("SecuritySettlement", settle())
    await env.run()
    await env.hand_edit(sid, lambda f: f["fields"].update(quantity=12))
    await env.run()
    assert (await by_doc(env, sid))["quantity"] == Decimal(12)
    await env.hand_edit(sid, lambda f: f["fields"].update(depot_number="DEP-0002", isin=ISIN2))
    await env.run()
    assert await env.fetchval("SELECT count(*) FROM alice.fin_depots") == 1
    assert await env.fetchval("SELECT depot_number FROM alice.fin_depots") == "DEP-0002"
    assert await env.fetchval("SELECT isin FROM alice.fin_instruments") == ISIN2
    await env.hand_edit(sid, lambda f: f.update(type="Document"))  # classify runs again, then database
    await env.classify(sid, "Document", {"document_date": "2026-09-01"})
    await env.run()
    assert await env.fetchval("SELECT count(*) FROM alice.fin_transactions") == 0
    assert await env.fetchval("SELECT count(*) FROM alice.fin_depots") == 0
    await env.hand_edit(sid, lambda f: f.update(type="SecuritySettlement"))
    await env.classify(sid, "SecuritySettlement", settle())
    await env.run()
    assert await env.fetchval("SELECT count(*) FROM alice.fin_transactions") == 1
    await env.delete(sid)
    await env.run()
    for table in ("fin_transactions", "fin_fees", "fin_depots", "fin_instruments"):
        assert await env.fetchval(f"SELECT count(*) FROM alice.{table}") == 0


async def test_same_source_twice_is_identical(env):  # EC-10
    sid = await env.add("SecuritySettlement", settle())
    await env.run()
    await env.store.replace(convert(sid, "x.md", await env.frontmatter(sid)))
    assert await env.fetchval("SELECT count(*) FROM alice.fin_transactions") == 1
    assert await env.fetchval("SELECT count(*) FROM alice.fin_fees") == 2


async def test_duplicates(env):  # AK-25–29, EC-11
    a = await env.add("SecuritySettlement", settle(), captured=later(1))
    b = await env.add("SecuritySettlement", settle(), captured=later(2))
    await env.run()
    ta, tb = await by_doc(env, a), await by_doc(env, b)
    assert ta["duplicate_of"] is None and tb["duplicate_of"] == ta["id"]
    assert await active(env) == 1
    await env.delete(a)
    await env.run()
    assert (await by_doc(env, b))["duplicate_of"] is None  # AK-26


async def test_no_duplicate_without_order_or_different_keys(env):  # AK-27–29
    await env.add("SecuritySettlement", settle(order_number=None), captured=later(1))
    await env.add("SecuritySettlement", settle(order_number=None), captured=later(2))
    await env.add("SecuritySettlement", settle(order_number="A-1.1"), captured=later(3))
    await env.add("SecuritySettlement", settle(order_number="A-1.2"), captured=later(4))
    await env.add("SecuritySettlement", settle(order_number="X", depot_number="DEP-9"), captured=later(5))
    await env.add("SecuritySettlement", settle(order_number="X", isin=ISIN2), captured=later(6))
    await env.add("SecuritySettlement", settle(order_number="X", transaction_type="sell"), captured=later(7))
    await env.add("SecuritySettlement", settle(order_number="X"), captured=later(8))
    await env.run()
    assert await env.fetchval("SELECT count(*) FROM alice.fin_transactions WHERE duplicate_of IS NOT NULL") == 0


async def test_cancellation_any_order(env):  # AK-30, AK-31, AK-32, AK-33
    for first_storno in (False, True):
        await env.pool.execute("TRUNCATE alice.sources CASCADE")
        await env.pool.execute("TRUNCATE alice.doc_documents CASCADE")
        await env.pool.execute("TRUNCATE alice.fin_depots, alice.fin_instruments CASCADE")
        sto = settle(transaction_type="cancellation", order_number="N-1", cancelled_order_number="A-1")
        if first_storno:
            s = await env.add("SecuritySettlement", sto, captured=later(1))
            await env.run()
            assert (await by_doc(env, s))["cancellation_unmatched"] is True
            a = await env.add("SecuritySettlement", settle(), captured=later(2))
        else:
            a = await env.add("SecuritySettlement", settle(), captured=later(1))
            s = await env.add("SecuritySettlement", sto, captured=later(2))
        await env.run()
        ta, ts = await by_doc(env, a), await by_doc(env, s)
        assert ta["cancelled"] and ts["cancelled"] and ta["cancelled_by"] == ts["id"] and ts["cancels"] == ta["id"]
        assert not ts["cancellation_unmatched"] and await active(env) == 0
        await env.delete(a)
        await env.run()
        ts = await by_doc(env, s)
        assert ts["cancellation_unmatched"] and not ts["cancelled"] and await active(env) == 0


async def test_unmatched_correction_and_two_stornos(env):  # AK-32, AK-34, AK-36, EC-4
    await env.add("SecuritySettlement", settle(transaction_type="cancellation", order_number="N-0"),
                  captured=later(1))
    await env.run()
    assert await env.fetchval("SELECT cancellation_unmatched FROM alice.fin_transactions") is True
    a = await env.add("SecuritySettlement", settle(), captured=later(2))
    sto = settle(transaction_type="cancellation", order_number="N-1", cancelled_order_number="A-1")
    s1 = await env.add("SecuritySettlement", sto, captured=later(3))
    s2 = await env.add("SecuritySettlement", sto, captured=later(4))
    k = await env.add("SecuritySettlement", settle(), captured=later(5))
    await env.run()
    t1, t2, tk = [await by_doc(env, s) for s in (s1, s2, k)]
    assert t1["cancels"] is not None and t2["duplicate_of"] == t1["id"] and t2["cancellation_unmatched"]
    assert not tk["cancelled"] and tk["duplicate_of"] is None
    assert await active(env) == 1


async def test_cancel_hand_correction(env):  # AK-37
    a = await env.add("SecuritySettlement", settle(), captured=later(1))
    s = await env.add("SecuritySettlement", settle(transaction_type="cancellation", order_number="N-1",
                                                   cancelled_order_number="A-1"), captured=later(2))
    await env.run()
    await env.hand_edit(s, lambda f: f["fields"].update(cancelled_order_number="ZZZ"))
    await env.run()
    assert not (await by_doc(env, a))["cancelled"] and (await by_doc(env, s))["cancellation_unmatched"]


async def test_cancel_dividend(env):  # EC-4
    a = await env.add("SecuritySettlement", settle(transaction_type="dividend", order_number="D-9"), captured=later(1))
    s = await env.add("SecuritySettlement", settle(transaction_type="cancellation", order_number="D-10",
                                                   cancelled_order_number="D-9"), captured=later(2))
    await env.run()
    assert (await by_doc(env, a))["cancelled"] and (await by_doc(env, s))["cancels"] is not None


async def test_taxes_and_advance_lump_sum(env):  # AK-50, AK-56, AK-57
    taxes = [{"type": "capital_gains_tax", "rate": 25.0, "amount": 10.0, "currency": "EUR"},
             {"type": "solidarity_surcharge", "rate": 5.5, "amount": 0.55, "currency": "EUR"}]
    a = await env.add("SecuritySettlement", settle(transaction_type="sell", taxes=taxes, order_number="S-1",
                                                   dividend_per_unit_exempt=0.084, dividend_exempt_currency="USD"))
    b = await env.add("SecuritySettlement", settle(transaction_type="advance_lump_sum", gross_amount=0,
                                                   order_number=None, transaction_date="2026-01-05"))
    c = await env.add("SecuritySettlement", settle(transaction_type="advance_lump_sum", gross_amount=12.5,
                                                   order_number=None, transaction_date="2026-01-06"))
    await env.run()
    ta = await by_doc(env, a)
    rows = await env.fetch("SELECT * FROM alice.fin_taxes WHERE transaction_id = $1 ORDER BY position", ta["id"])
    assert [(r["tax_type"], r["rate"], r["amount"], r["currency"]) for r in rows] == [
        ("capital_gains_tax", Decimal("25.0"), Decimal("10.0"), "EUR"),
        ("solidarity_surcharge", Decimal("5.5"), Decimal("0.55"), "EUR")]
    assert await env.fetchval("SELECT count(*) FROM alice.fin_fees WHERE transaction_id = $1", ta["id"]) == 2
    assert (ta["dividend_per_unit_exempt"], ta["dividend_exempt_currency"]) == (Decimal("0.084"), "USD")
    tb, tc = await by_doc(env, b), await by_doc(env, c)
    assert (tb["action"], tb["gross_amount"], tc["action"], tc["gross_amount"]) == (
        "advance_lump_sum", 0, "advance_lump_sum", Decimal("12.5"))
    assert await env.fetchval("SELECT count(*) FROM alice.fin_transactions WHERE action = 'dividend'") == 0
    await env.delete(a)
    await env.run()
    assert await env.fetchval("SELECT count(*) FROM alice.fin_taxes") == 0


async def test_atomic_on_error(env):  # AK-23
    sid = await env.add("SecuritySettlement", settle())
    await env.run()
    doc = convert(sid, "x.md", {**await env.frontmatter(sid), "fields": settle(quantity=99)})

    async def boom():
        raise RuntimeError("db gone")

    try:
        await env.store.replace(doc, before_commit=boom)
    except RuntimeError:
        pass
    assert (await by_doc(env, sid))["quantity"] == Decimal(10)
    assert await env.fetchval("SELECT count(*) FROM alice.fin_fees") == 2


async def test_targeted_rebuild(env):  # AK-38, AK-39, AK-41
    sec = await env.add("SecuritySettlement", settle())
    other = await env.add("Document", {"document_date": "2026-10-01"})
    await env.run()
    await env.pool.execute(SQL.read_text())
    assert (await env.stage(sec, "classify"))["state"] == "pending"
    assert (await env.stage(other, "classify"))["state"] == "done"
    assert (await env.stage(other))["state"] == "done"
    new = await env.add("SecuritySettlement", settle(order_number="N-1"))
    await env.run()
    assert await by_doc(env, new) is not None  # AK-41
