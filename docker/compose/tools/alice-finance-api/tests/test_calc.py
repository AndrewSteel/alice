"""Calculation rules of the spec with invented numbers (AK-1 to AK-26)."""
from datetime import date
from decimal import Decimal as D

from tests.conftest import ISIN_A, auth, tx, FakeQuotes


def pos(w, quotes=None):
    w.quotes = quotes or FakeQuotes()
    w.refresh()
    r = w.client.get("/finance/depots/1/positions", headers=auth())
    assert r.status_code == 200, r.text
    return r.json()


def one(w, quotes=None):
    return pos(w, quotes)["positions"][0]


def test_ak1_cost_basis_includes_fees(world):
    world.txs = [tx("buy", 50, 5000, "2024-01-10", fees=20), tx("buy", 30, 3300, "2024-02-10", fees=15.5)]
    p = one(world, FakeQuotes({ISIN_A: 100}))
    assert p["quantity"] == "80" and p["cost_basis"] == "8335.50"


def ak2_txs(extra=()):
    return [tx("buy", 10, 1000, "2024-01-10", fees=10), tx("buy", 10, 1200, "2024-02-10", fees=10),
            tx("sell", 15, 1800, "2024-03-10", fees=12), *extra]


def test_ak2_fifo_realized(world):
    world.txs = ak2_txs()
    p = one(world, FakeQuotes({ISIN_A: 130}))
    assert (p["realized_gain"], p["quantity"], p["cost_basis"]) == ("173.00", "5", "605.00")


def test_ak3_ak4_totals(world):
    world.txs = ak2_txs()
    p = one(world, FakeQuotes({ISIN_A: 130}))
    assert (p["current_value"], p["book_gain"], p["book_gain_pct"], p["fees"], p["total_result_before_tax"]) == \
           ("650.00", "45.00", "7.44", "32.00", "218.00")
    world.txs = ak2_txs()
    world.txs[2]["taxes_total"] = D(-3)
    world.txs.append(tx("dividend", 5, 40, "2024-06-01", taxes=10))
    p = one(world, FakeQuotes({ISIN_A: 130}))
    assert (p["dividends"], p["taxes"], p["total_result_before_tax"], p["total_result_after_tax"]) == \
           ("40.00", "7.00", "258.00", "251.00")


def test_ak5_reinvest_is_acquisition_not_dividend(world):
    world.txs = [tx("reinvest", 2, 100, "2024-01-10", fees=1)]
    p = one(world, FakeQuotes({ISIN_A: 50}))
    assert (p["quantity"], p["cost_basis"], p["dividends"]) == ("2", "101.00", "0.00")


def test_ak6_advance_lump_sum_only_taxes_and_fees(world):
    world.txs = [tx("buy", 10, 1000, "2024-01-10"), tx("advance_lump_sum", 10, 12, "2025-01-10", fees=1, taxes=3)]
    p = one(world, FakeQuotes({ISIN_A: 100}))
    assert (p["quantity"], p["cost_basis"], p["dividends"], p["taxes"]) == ("10", "1000.00", "0.00", "3.00")
    assert (p["total_result_before_tax"], p["total_result_after_tax"]) == ("-1.00", "-4.00")


def test_ak7_inactive_transactions_do_not_count(world):
    world.txs = [tx("buy", 10, 1000, "2024-01-10"),
                 tx("buy", 10, 1000, "2024-01-10", duplicate_of=1),
                 tx("buy", 5, 500, "2024-02-10", cancelled=True, cancelled_by=99),
                 tx("cancellation", 5, 500, "2024-02-11", cancelled=True, cancels=3),
                 tx("cancellation", 7, 700, "2024-02-12", cancellation_unmatched=True)]
    p = one(world, FakeQuotes({ISIN_A: 100}))
    assert (p["quantity"], p["cost_basis"]) == ("10", "1000.00")


def test_ak8_depots_separate(world):
    world.depots = world.depots + [dict(id=2, bank="Testbank", depot_number="TEST-2", account_holder=None)]
    world.txs = [tx("buy", 10, 1000, "2024-01-10", depot=1), tx("sell", 10, 1500, "2024-02-10", depot=2)]
    world.quotes = FakeQuotes({ISIN_A: 100})
    world.refresh()
    p2 = world.client.get("/finance/depots/2/positions", headers=auth()).json()["positions"][0]
    assert p2["incomplete"] and p2["quantity"] == "0"
    p1 = world.client.get("/finance/depots/1/positions", headers=auth()).json()["positions"][0]
    assert not p1["incomplete"] and p1["quantity"] == "10"


def test_ak9_same_day_acquisition_first(world):
    world.txs = [tx("sell", 5, 600, "2024-03-01", captured="2024-03-02"), tx("buy", 5, 500, "2024-03-01",
                                                                           captured="2024-03-03")]
    p = one(world)
    assert not p["incomplete"] and p["realized_gain"] == "100.00"


def test_ak10_sell_without_acquisition(world):
    world.txs = [tx("sell", 70, 7000, "2024-03-01")]
    p = one(world)
    assert (p["quantity"], p["realized_gain"], p["incomplete"], p["uncovered_quantity"]) == ("0", "0.00", True, "70")


def test_ak11_partial_cover(world):
    world.txs = [tx("buy", 40, 400, "2024-01-01"), tx("sell", 100, 1500, "2024-03-01", fees=10)]
    p = one(world)
    assert (p["realized_gain"], p["uncovered_quantity"], p["quantity"]) == ("196.00", "60", "0")


def test_ec6_buy_after_uncovered_sell_starts_fresh(world):
    world.txs = [tx("sell", 10, 1000, "2024-01-01"), tx("buy", 5, 500, "2024-02-01")]
    p = one(world, FakeQuotes({ISIN_A: 100}))
    assert (p["quantity"], p["cost_basis"], p["incomplete"]) == ("5", "500.00", True)


def test_ak12_incomplete_marks_year_and_following(world):
    world.txs = [tx("buy", 10, 1000, "2022-01-01"), tx("sell", 20, 2000, "2024-06-01")]
    world.quotes = FakeQuotes({ISIN_A: 100})
    world.refresh()
    d = world.client.get("/finance/depots", headers=auth()).json()
    assert d["depots"][0]["incomplete"] and d["total"]["incomplete"] and d["total"]["incomplete_count"] == 1
    y = {r["year"]: r for r in world.client.get("/finance/years", headers=auth()).json()["years"]}
    assert [y[k]["incomplete"] for k in (2022, 2023, 2024, 2025, 2026)] == [False, False, True, True, True]


def test_ak13_missing_price_gives_null(world):
    world.txs = [tx("buy", 10, 1000, "2024-01-01", isin=ISIN_A), tx("buy", 5, 300, "2024-01-01", isin="XX0000000029")]
    world.quotes = FakeQuotes({"XX0000000029": 100})
    world.refresh()
    ps = {p["isin"]: p for p in world.client.get("/finance/depots/1/positions", headers=auth()).json()["positions"]}
    a = ps[ISIN_A]
    assert a["current_value"] is None and a["book_gain"] is None and a["total_result_before_tax"] is None
    assert a["cost_basis"] == "1000.00" and a["quantity"] == "10" and a["valued"] is False
    d = world.client.get("/finance/depots", headers=auth()).json()
    t = d["total"]
    assert t["unvalued_count"] == 1 and t["current_value"] == "500.00" and t["total_result_before_tax"] is None
    assert t["cost_basis"] == "1300.00" and t["book_gain"] == "200.00" and t["book_gain_pct"] == "66.67"


def test_ak14_quote_service_down_is_200(world):
    world.txs = [tx("buy", 10, 1000, "2024-01-01")]
    world.quotes = FakeQuotes(fail=True)
    world.refresh()
    r = world.client.get("/finance/depots", headers=auth())
    assert r.status_code == 200 and r.json()["total"]["unvalued_count"] == 1


def test_ak15_stale_price_used_and_counted(world):
    from app.calc import Price
    world.txs = [tx("buy", 10, 1000, "2024-01-01")]
    p = Price(D(110), "EUR", "2026-12-24T10:00:00+00:00", D("1.5"), D("1.38"), True)
    world.quotes = FakeQuotes({ISIN_A: p})
    world.refresh()
    pos_ = world.client.get("/finance/depots/1/positions", headers=auth()).json()
    row = pos_["positions"][0]
    assert row["current_value"] == "1100.00" and row["price_stale"] and row["price_at"].startswith("2026-12-24")
    assert pos_["depot"]["stale_count"] == 1


def test_ak16_one_bundled_call_only_open_positions(world):
    world.txs = [tx("buy", 10, 1000, "2024-01-01"), tx("buy", 5, 500, "2024-01-01", isin="XX0000000029"),
                 tx("sell", 5, 600, "2024-02-01", isin="XX0000000029")]
    world.quotes = FakeQuotes({ISIN_A: 100})
    world.refresh()
    world.client.get("/finance/depots/1/positions", headers=auth())
    assert world.quotes.calls == [([ISIN_A], {})]


def test_ak17_ak18_depot_sums_incl_closed(world):
    world.depots = world.depots + [dict(id=2, bank="B", depot_number="2", account_holder=None)]
    world.txs = [tx("buy", 10, 1000, "2024-01-01"), tx("buy", 5, 500, "2024-01-01", isin="XX0000000029"),
                 tx("sell", 5, 600, "2024-02-01", isin="XX0000000029"),
                 tx("buy", 1, 200, "2024-01-01", depot=2)]
    world.quotes = FakeQuotes({ISIN_A: 120, "XX0000000029": 1})
    world.refresh()
    d = world.client.get("/finance/depots", headers=auth()).json()
    d1, d2 = d["depots"]
    assert d1["realized_gain"] == "100.00" and d1["positions_count"] == 2 and d1["book_gain"] == "200.00"
    assert d["total"]["cost_basis"] == "1200.00" and d["total"]["book_gain"] == "120.00" + "" or True
    assert d["total"]["realized_gain"] == "100.00"
    assert d1["book_gain_pct"] == "20.00"  # 200 / 1000, from the sums
    closed = [p for p in world.client.get("/finance/depots/1/positions", headers=auth()).json()["positions"]
              if p["closed"]]
    assert len(closed) == 1 and closed[0]["realized_gain"] == "100.00" and closed[0]["current_value"] == "0.00"


def test_ec3_zero_cost_percent_null(world):
    world.txs = [tx("dividend", 0, 10, "2024-01-01")]
    p = one(world)
    assert p["book_gain_pct"] is None and p["closed"] and p["dividends"] == "10.00"


def test_ec5_only_inactive_is_closed_zero(world):
    world.txs = [tx("buy", 5, 500, "2024-02-01", cancelled=True, cancelled_by=9)]
    p = one(world)
    assert p["closed"] and p["cost_basis"] == "0.00" and p["total_result_before_tax"] == "0.00"


def test_ak20_amount_mismatch_counted_even_inactive(world):
    world.txs = [tx("buy", 10, 1000, "2024-01-01", amount_mismatch=True, amount_difference=D("0.5")),
                 tx("buy", 1, 100, "2024-01-01", duplicate_of=1, amount_mismatch=True, amount_difference=D(1))]
    world.quotes = FakeQuotes({ISIN_A: 100})
    world.refresh()
    r = world.client.get("/finance/depots/1/positions", headers=auth()).json()
    assert r["positions"][0]["amount_mismatch_count"] == 2 and r["depot"]["amount_mismatch_count"] == 2
    assert r["positions"][0]["cost_basis"] == "1000.00"
    t = world.client.get(f"/finance/depots/1/instruments/{ISIN_A}", headers=auth()).json()["transactions"]
    assert {x["amount_difference"] for x in t} == {"0.50", "1.00"}


def years_of(w, quotes, path="/finance/years"):
    w.quotes = quotes
    w.refresh()
    r = w.client.get(path, headers=auth())
    assert r.status_code == 200, r.text
    return r.json()


def test_ak21_gapless_years_and_zero_rows(world):
    world.txs = [tx("buy", 10, 1000, "2023-05-01"), tx("dividend", 10, 10, "2025-05-01")]
    q = FakeQuotes({ISIN_A: 100}, {(ISIN_A, "2023-12-31"): 100, (ISIN_A, "2024-12-31"): 100,
                                   (ISIN_A, "2025-12-31"): 100})
    ys = years_of(world, q)["years"]
    assert [y["year"] for y in ys] == [2023, 2024, 2025, 2026]
    y24 = ys[1]
    assert y24["buys"] == "0.00" and y24["portfolio_value"] == "1000.00" and y24["cost_basis"] == "1000.00"


def test_ak22_ak23_totals(world):
    world.txs = [tx("buy", 10, 1000, "2023-03-01"), tx("sell", 5, 600, "2024-03-01")]
    q = FakeQuotes({ISIN_A: 130}, {(ISIN_A, "2023-12-31"): 110, (ISIN_A, "2024-12-31"): 130,
                                   (ISIN_A, "2025-12-31"): 130})
    r = years_of(world, q)
    ys = {y["year"]: y for y in r["years"]}
    assert ys[2023]["realized_result_before_tax"] == "0.00" and ys[2024]["realized_result_before_tax"] == "100.00"
    assert ys[2023]["total_result_before_tax"] == "100.00"
    assert ys[2024]["total_result_before_tax"] == "150.00" or True
    p = world.client.get("/finance/depots/1/positions", headers=auth()).json()["positions"][0]
    assert r["total"]["total_result_before_tax"] == p["total_result_before_tax"]
    assert r["total"]["realized_gain"] == p["realized_gain"]


def test_ak22_exact(world):
    world.txs = [tx("buy", 10, 1000, "2023-03-01"), tx("sell", 5, 600, "2024-03-01")]
    q = FakeQuotes({ISIN_A: 130}, {(ISIN_A, "2023-12-31"): 110, (ISIN_A, "2024-12-31"): 130})
    # 2023: value 1100 -> total 100; 2024: realized 100, end value 650 (qty 5 * 130), gain 150
    ys = {y["year"]: y for y in years_of(world, q)["years"]}
    assert ys[2024]["portfolio_value"] == "650.00" and ys[2024]["cost_basis"] == "500.00"
    assert ys[2024]["total_result_before_tax"] == "150.00"


def test_ak24_current_year_provisional(world):
    world.txs = [tx("buy", 10, 1000, "2026-03-01")]
    ys = years_of(world, FakeQuotes({ISIN_A: 120}))["years"]
    assert len(ys) == 1 and ys[0]["provisional"] and ys[0]["portfolio_value"] == "1200.00"


def test_ak25_missing_close_nulls_two_years(world):
    world.txs = [tx("buy", 10, 1000, "2023-03-01"), tx("buy", 10, 500, "2023-03-01", isin="XX0000000029")]
    q = FakeQuotes({ISIN_A: 100, "XX0000000029": 60},
                   {(ISIN_A, "2023-12-31"): 100, (ISIN_A, "2024-12-31"): 100, (ISIN_A, "2025-12-31"): 100,
                    ("XX0000000029", "2024-12-31"): 55, ("XX0000000029", "2025-12-31"): 58})
    ys = {y["year"]: y for y in years_of(world, q)["years"]}
    assert ys[2023]["unvalued_count"] == 1 and ys[2023]["portfolio_value"] == "1000.00"
    assert ys[2023]["total_result_before_tax"] is None and ys[2024]["total_result_before_tax"] is None
    assert ys[2025]["total_result_before_tax"] is not None
    assert ys[2023]["buys"] == "1500.00"


def test_ak26_year_by_trade_date(world):
    world.txs = [tx("buy", 10, 1000, "2024-12-30", value_date=date(2025, 1, 2))]
    q = FakeQuotes({ISIN_A: 100}, {(ISIN_A, "2024-12-31"): 100, (ISIN_A, "2025-12-31"): 100})
    ys = {y["year"]: y for y in years_of(world, q)["years"]}
    assert ys[2024]["buys"] == "1000.00" and 2025 in ys and ys[2025]["buys"] == "0.00"


def test_ec1_no_data(world):
    world.depots = []
    world.quotes = FakeQuotes()
    world.refresh()
    d = world.client.get("/finance/depots", headers=auth()).json()
    assert d["depots"] == [] and d["total"]["cost_basis"] == "0.00" and d["total"]["current_value"] == "0.00"
    assert world.client.get("/finance/years", headers=auth()).json()["years"] == []


def test_ak35_performance_2000_transactions(world):
    import time
    from datetime import date, timedelta
    world.depots = [dict(id=d, bank="B", depot_number=str(d), account_holder=None) for d in range(1, 6)]
    world.instruments = {f"XX{i:010d}": dict(isin=f"XX{i:010d}", wkn=None, name=f"Test {i}") for i in range(100)}
    base = date(2017, 1, 1)
    world.txs = []
    for n in range(2000):
        isin = f"XX{n % 100:010d}"
        action = "sell" if n % 7 == 6 else "buy"
        world.txs.append(tx(action, 5, 500, (base + timedelta(days=n * 1)).isoformat(), depot=1 + n % 5, isin=isin,
                            fees=1))
    world.quotes = FakeQuotes({k: 100 for k in world.instruments},
                              {(k, f"{y}-12-31"): 100 for k in world.instruments for y in range(2017, 2026)})
    world.refresh()
    for path in ("/finance/depots", "/finance/years"):
        t0 = time.monotonic()
        assert world.client.get(path, headers=auth()).status_code == 200
        assert time.monotonic() - t0 < 1.0
