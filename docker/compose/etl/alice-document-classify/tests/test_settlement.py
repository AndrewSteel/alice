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
        "fees": [{"type": "Courtage", "amount": 4.0, "currency": "EUR"},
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
    f = (await run(classifier, gateway, "x", {**BASE, "gross_amount": 520.0}))["fields"]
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
