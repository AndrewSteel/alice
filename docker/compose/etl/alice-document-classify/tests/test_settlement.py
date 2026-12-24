"""PROJ-173: extra fields of securities settlements, new actions, calculation check (AK-1–13)."""
import pytest

from app import normalize as n
from app.config import Settings

from .conftest import frontmatter

ISIN = "DE000BAY0017"  # valid check digit

BASE = {"bank": "Musterbank", "depot_number": "DEP-0001", "transaction_date": "2026-09-01",
        "security_name": "Muster Welt ETF", "isin": ISIN, "transaction_type": "buy", "quantity": 10,
        "price": 50.0, "settlement_amount": 505.0, "currency": "EUR", "account_holder": "Erika Muster",
        "wkn": "A0TEST", "order_number": "1234/5678.01", "value_date": "2026-09-03", "exchange": "XETRA",
        "price_currency": "EUR", "gross_amount": 500.0, "gross_currency": "EUR",
        "taxes": [], "fees": [{"type": "Courtage", "amount": 4.0, "currency": "EUR"},
                 {"type": "handelsplatzgebühr", "amount": "0,5", "currency": "EUR"},
                 {"type": "Provision", "amount": 0.5, "currency": "EUR"},
                 {"type": "Fremde Spesen", "amount": 1, "currency": "EUR"}]}


async def run(classifier, gateway, text_type, fields):
    gateway.push("classify", {"type": "SecuritySettlement", "confidence": 0.95})
    gateway.push("extract", {"title": "Kauf Muster Welt ETF", "summary": "Die Bank rechnet den Kauf ab.",
                             "fields": fields})
    return await classifier.run(frontmatter(), "Wertpapierabrechnung …")


@pytest.mark.parametrize("action", ["buy", "sell", "reinvest", "dividend", "cancellation"])
async def test_actions_and_new_fields(classifier, gateway, action):  # AK-1
    out = await run(classifier, gateway, action, {**BASE, "transaction_type": action,
                                                  "dividend_per_unit": 50.0, "dividend_currency": "EUR"})
    f = out["fields"]
    assert f["transaction_type"] == action
    for name in ("account_holder", "wkn", "order_number", "value_date", "exchange", "price_currency",
                 "gross_amount", "gross_currency", "fees"):
        assert f[name] is not None, name
    assert f["value_date"] == "2026-09-03"


async def test_distribution_is_dividend(classifier, gateway):  # AK-2
    out = await run(classifier, gateway, "x", {**BASE, "transaction_type": "distribution"})
    assert out["fields"]["transaction_type"] == "dividend"


async def test_fees(classifier, gateway):  # AK-4
    f = (await run(classifier, gateway, "x", BASE))["fields"]
    assert [x["type"] for x in f["fees"]] == ["commission", "exchange_fee", "brokerage", "Fremde Spesen"]
    assert f["fees"][1]["amount"] == 0.5 and f["fees"][0]["currency"] == "EUR"


async def test_foreign_currency(classifier, gateway):  # AK-3, AK-10
    fields = {**BASE, "price": 54.0, "price_currency": "USD", "exchange_rate": 1.08,
              "exchange_rate_currency": "USD", "gross_amount": 500.0}
    f = (await run(classifier, gateway, "x", fields))["fields"]
    assert f["price_currency"] == "USD" and f["gross_currency"] == "EUR"
    assert f["exchange_rate"] == 1.08 and f["exchange_rate_currency"] == "USD"
    assert "amount_mismatch" not in f


async def test_missing_values_stay_null(classifier, gateway):  # AK-5, AK-6, EC-1
    fields = {**BASE, "wkn": None, "order_number": None, "isin": "DE000BAY0018", "fees": None}
    f = (await run(classifier, gateway, "x", fields))["fields"]
    assert f["wkn"] is None and f["order_number"] is None and f["isin"] is None and f["fees"] is None


@pytest.mark.parametrize("doc_type", ["Invoice", "BankStatement", "Contract", "Document"])
def test_other_types_without_security_fields(doc_type):  # AK-7
    new = {"wkn", "order_number", "exchange", "price_currency", "gross_amount", "gross_currency", "exchange_rate",
           "exchange_rate_currency", "dividend_per_unit", "dividend_currency", "fees"}
    assert not new & set(n.normalize_fields(doc_type, BASE))


async def test_check_ok_and_mismatch(classifier, gateway):  # AK-8, AK-9
    assert "amount_mismatch" not in (await run(classifier, gateway, "x", BASE))["fields"]
    f = (await run(classifier, gateway, "x", {**BASE, "gross_amount": 520.0, "settlement_amount": 526.0}))["fields"]
    assert f["amount_mismatch"] is True and f["amount_difference"] == 20.0


def test_dividend_check():  # AK-11
    d = {"transaction_type": "dividend", "quantity": 10.0, "gross_amount": 25.0, "dividend_per_unit": 2.5,
         "price": 999.0}
    assert n.settlement_check(d) == {}
    assert n.settlement_check({**d, "gross_amount": 30.0})["amount_mismatch"] is True


def test_check_not_possible_without_value():  # AK-12
    assert n.settlement_check({"transaction_type": "buy", "quantity": 10.0, "gross_amount": 500.0}) == {}
    assert n.settlement_check({"transaction_type": "buy", "price": 5.0, "gross_amount": 500.0}) == {}
    foreign = {"transaction_type": "buy", "quantity": 10.0, "price": 54.0, "price_currency": "USD",
               "gross_currency": "EUR", "gross_amount": 1.0}
    assert n.settlement_check(foreign) == {}  # no exchange rate


def test_tolerance():  # AK-13
    d = {"transaction_type": "buy", "quantity": 10.0, "price": 50.0, "gross_amount": 515.0}  # 3 %
    assert n.settlement_check(d)["amount_mismatch"] is True
    assert n.settlement_check(d, 0.05) == {}


def test_tolerance_setting(monkeypatch):
    monkeypatch.setenv("CLASSIFY_AMOUNT_TOLERANCE", "0.05")
    assert Settings.from_env().amount_tolerance == 0.05
    assert Settings().amount_tolerance == 0.01


TAXES = [{"type": "Kapitalertragsteuer", "rate": 25.0, "amount": "10,00", "currency": "EUR"},
         {"type": "Solidaritätszuschlag", "rate": 5.5, "amount": 0.55, "currency": "EUR"}]


async def test_taxes_apart_from_fees(classifier, gateway):  # AK-47, AK-48
    fields = {**BASE, "transaction_type": "sell", "gross_amount": 500.0, "settlement_amount": 484.45,
              "fees": [{"type": "Provision", "amount": -5.0, "currency": "EUR"}],
              "taxes": TAXES + [{"type": "Kirchensteuer", "rate": None, "amount": -1.0, "currency": "EUR"},
                                {"type": "Sondersteuer", "amount": 0.01}]}
    f = (await run(classifier, gateway, "x", fields))["fields"]
    assert [t["type"] for t in f["taxes"]] == ["capital_gains_tax", "solidarity_surcharge", "church_tax",
                                                "Sondersteuer"]
    assert f["taxes"][0]["rate"] == 25.0 and f["taxes"][0]["amount"] == 10.0 and f["taxes"][2]["amount"] == -1.0
    assert [(x["type"], x["amount"]) for x in f["fees"]] == [("brokerage", 5.0)]


async def test_old_layout_dividend_and_advance_lump_sum(classifier, gateway):  # AK-49, AK-50, AK-51
    div = {**BASE, "transaction_type": "dividend", "quantity": 1000, "gross_amount": 100.0, "fees": [],
           "settlement_amount": 100.0, "price": None, "dividend_per_unit": 0.12, "dividend_currency": "USD",
           "dividend_per_unit_exempt": "0,084", "dividend_exempt_currency": "USD", "exchange_rate": 1.2,
           "exchange_rate_currency": "USD"}
    f = (await run(classifier, gateway, "x", div))["fields"]
    assert f["dividend_per_unit_exempt"] == 0.084 and f["dividend_exempt_currency"] == "USD"
    assert "amount_mismatch" not in f
    adv = {**BASE, "transaction_type": "advance_lump_sum", "gross_amount": 0, "settlement_amount": 0.0,
           "fees": [], "price": None, "dividend_per_unit": 0.0, "dividend_currency": "EUR"}
    f = (await run(classifier, gateway, "x", adv))["fields"]
    assert f["transaction_type"] == "advance_lump_sum" and f["gross_amount"] == 0 and "amount_mismatch" not in f
    sto = {**BASE, "transaction_type": "cancellation", "cancelled_order_number": "X-1", "settlement_amount": 1.0}
    f = (await run(classifier, gateway, "x", sto))["fields"]
    assert (f["order_number"], f["cancelled_order_number"]) == ("1234/5678.01", "X-1")
    assert "amount_mismatch" not in f  # AK-55


def test_gross_currency_mismatch():  # AK-52
    d = {"transaction_type": "dividend", "quantity": 10.0, "gross_amount": 120.0, "gross_currency": "USD"}
    assert n.settlement_check(d)["amount_mismatch"] is True


def test_final_amount_check():  # AK-53, AK-54, AK-55
    sell = {"transaction_type": "sell", "gross_amount": 1000.0, "settlement_amount": 984.45,
            "taxes": [{"amount": 10.0}, {"amount": 0.55}], "fees": [{"amount": 5.0}]}
    assert n.settlement_check(sell) == {}
    bad = {**sell, "taxes": [{"amount": -10.0}, {"amount": 0.55}]}
    assert n.settlement_check(bad)["amount_mismatch"] is True and n.settlement_check(bad)["amount_difference"]
    assert n.settlement_check({**bad, "transaction_type": "dividend"})["amount_mismatch"] is True
    buy = {"transaction_type": "buy", "gross_amount": 1000.0, "settlement_amount": 1005.0, "fees": [{"amount": 5.0}]}
    assert n.settlement_check(buy) == {}
    assert n.settlement_check({**buy, "settlement_amount": 995.0})["amount_mismatch"] is True
    adv = {"transaction_type": "advance_lump_sum", "gross_amount": 0, "settlement_amount": 0.0}
    assert n.settlement_check(adv) == {}
    assert n.settlement_check({**adv, "settlement_amount": 2.0, "taxes": [{"amount": 2.0}]}) == {}
    for kind in ("cancellation", "reinvest"):
        assert n.settlement_check({**buy, "transaction_type": kind, "settlement_amount": 1.0}) == {}
