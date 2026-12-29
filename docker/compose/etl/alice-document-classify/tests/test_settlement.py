"""PROJ-173: extra fields of securities settlements, new actions, calculation check (AK-1–13)."""
import pytest

from app import normalize as n
from app.settlement_text import printed_taxes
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


async def run(classifier, gateway, text_type, fields, content=None):
    gateway.push("classify", {"type": "SecuritySettlement", "confidence": 0.95})
    gateway.push("extract", {"title": "Kauf Muster Welt ETF", "summary": "Die Bank rechnet den Kauf ab.",
                             "fields": fields})
    return await classifier.run(frontmatter(), content or f"Wertpapierabrechnung {ISIN} …")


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
    text = (f"Wertpapierabrechnung {ISIN}\nKapitalertragsteuer 25,00 % auf 40,00 EUR 10,00 EUR\n"
            "Solidaritätszuschlag 5,5 % auf 10,00 EUR\n0,55 EUR\nKirchensteuer -1,00 EUR\n"
            "Sondersteuer 0,01 EUR\nGesamtbetrag zu Ihren Gunsten EUR 484,45")
    f = (await run(classifier, gateway, "x", fields, text))["fields"]
    assert [t["type"] for t in f["taxes"]] == ["capital_gains_tax", "solidarity_surcharge", "church_tax"]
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


# ---------------------------------------------------------------- PROJ-118: ISIN must stand in the text
US_ISIN = "US0378331005"
SETTLED = {**BASE, "isin": US_ISIN}
STALE = {"title": "alt", "summary": "alt"}


def push_settlement(gateway, conf=0.95):
    gateway.push("classify", {"type": "SecuritySettlement", "confidence": conf})
    gateway.push("extract", {"title": "Kauf Apple", "summary": "Die Bank rechnet den Kauf ab.", "fields": SETTLED})


async def test_invented_settlement_is_discarded(classifier, gateway):  # AK-65
    push_settlement(gateway)
    out = await classifier.run(frontmatter(), "Ein Brief ohne Wertpapier.")
    assert out["type"] == "Document"
    assert out["classification"] == {"confidence": 0.95, "uncertain": True}
    assert out["title"] == "scan.pdf" and out["summary"] == ""
    assert out["summary_language_uncertain"] is False
    assert all(v is None for v in out["fields"].values())
    assert len(gateway.calls()) == 2  # classify + extract, nothing after the field extraction


@pytest.mark.parametrize("text", [f"ISIN {US_ISIN}", "ISIN US 037833 1005", "isin us0378331005",
                                  "ISIN US037833\n1005", "ISIN: US-0378-331005"])
async def test_isin_spellings_count(classifier, gateway, text):  # AK-66
    push_settlement(gateway)
    out = await classifier.run(frontmatter(), text)
    assert out["type"] == "SecuritySettlement" and out["classification"]["uncertain"] is False
    assert out["fields"]["isin"] == US_ISIN and out["fields"]["bank"] == "Musterbank"


async def test_isin_behind_head_chars_counts(classifier, gateway, settings):  # AK-67
    push_settlement(gateway)
    text = "x " * settings.head_chars + f"\nISIN {US_ISIN}"
    out = await classifier.run(frontmatter(), text)
    assert out["type"] == "SecuritySettlement"


async def test_discard_overwrites_earlier_values(classifier, gateway):  # AK-68
    push_settlement(gateway)
    fm = frontmatter(title="2026-10-14 07.32.11 Kauf Apple", summary="alt", manual=["fields.bank"])
    out = await classifier.run(fm, "kein Beleg")
    assert out["title"] == "scan.pdf" and out["summary"] == "" and "bank" not in out["fields"]
    assert all(v is None for v in out["fields"].values())
    assert "fields.bank" in fm["manual"]  # protected values are kept by the register's write path


@pytest.mark.parametrize("manual", [["fields.isin"], ["fields"]])
async def test_manual_isin_skips_check(classifier, gateway, manual):  # AK-69
    push_settlement(gateway)
    out = await classifier.run(frontmatter(manual=manual), "kein Beleg")
    assert out["type"] == "SecuritySettlement" and out["fields"]["isin"] == US_ISIN


async def test_manual_type_stays_but_rest_is_discarded(classifier, gateway):  # AK-69
    gateway.push("extract", {"title": "Kauf Apple", "summary": "Die Bank rechnet ab.", "fields": SETTLED})
    out = await classifier.run(frontmatter(type="SecuritySettlement", manual=["type"]), "kein Beleg")
    assert "type" not in out and "classification" not in out
    assert out["title"] == "scan.pdf" and out["summary"] == ""
    assert set(out["fields"]) == set(n.normalize_fields("SecuritySettlement", {}))
    assert all(v is None for v in out["fields"].values())


async def test_other_cases_unchanged(classifier, gateway):  # AK-70
    gateway.push("classify", {"type": "Invoice", "confidence": 0.9})
    gateway.push("extract", {"title": "Rechnung", "summary": "Eine Rechnung.",
                             "fields": {"invoice_number": "R-99", "amount_gross": 99.0}})
    out = await classifier.run(frontmatter(), "Ohne Nummer und Betrag")
    assert out["type"] == "Invoice" and out["fields"]["invoice_number"] == "R-99"
    gateway.push("classify", {"type": "SecuritySettlement", "confidence": 0.9})
    gateway.push("extract", {"title": "Kauf", "summary": "Kauf.", "fields": {**BASE, "isin": None}})
    out = await classifier.run(frontmatter(), "Ohne ISIN")
    assert out["type"] == "SecuritySettlement" and out["fields"]["isin"] is None


def adv(**kw):
    return {**BASE, "transaction_type": "advance_lump_sum", "quantity": 100, "dividend_per_unit": 1.2,
            "dividend_currency": "EUR", "gross_amount": 0, "settlement_amount": 0.0, "fees": [], "taxes": [],
            "price": None, **kw}


ADV_TEXT = "Wertpapierabrechnung " + ISIN + "\nGesamtbetrag zu Ihren Gunsten EUR 0,00\n{}"


@pytest.mark.parametrize("line,expected", [
    ("Vorabpauschale gem. § 18 InvStG 120,00 EUR", 120.0), ("Vorabpauschale gem. § 18 InvStG EUR 1.225,00", 1225.0),
    ("Vorabpauschale gem. § 18 InvStG EUR\n225,00", 225.0), ("Vorabpauschale gem. § 18 InvStG 0,00 EUR", 0.0)])
async def test_advance_lump_sum_from_text(classifier, gateway, line, expected):  # AK-59, AK-61
    f = (await run(classifier, gateway, "x", adv(gross_amount=0 if expected else 120.0, dividend_per_unit=12.25),
                   ADV_TEXT.format(line)))["fields"]
    assert f["gross_amount"] == expected
    assert "amount_mismatch" not in f or expected == 0 or f["amount_difference"] is not None


async def test_advance_lump_sum_llm_wrong(classifier, gateway):  # AK-59, AK-60
    f = (await run(classifier, gateway, "x", adv(gross_amount=120.0),
                   ADV_TEXT.format("Vorabpauschale gem. § 18 InvStG 90,00 EUR")))["fields"]
    assert f["gross_amount"] == 90.0 and "amount_mismatch" not in f
    f = (await run(classifier, gateway, "x", adv(gross_amount=0),
                   ADV_TEXT.format("Vorabpauschale gem. § 18 InvStG 120,00 EUR")))["fields"]
    assert f["gross_amount"] == 120.0 and "amount_mismatch" not in f


async def test_advance_lump_sum_line_missing(classifier, gateway):  # AK-62
    f = (await run(classifier, gateway, "x", adv(dividend_per_unit=0.0, gross_amount=5.0),
                   ADV_TEXT.format("")))["fields"]
    assert f["gross_amount"] == 0 and "amount_mismatch" not in f
    f = (await run(classifier, gateway, "x", adv(gross_amount=120.0), ADV_TEXT.format("")))["fields"]
    assert f["gross_amount"] == 120.0 and f["amount_mismatch"] is True and f["amount_difference"] is None


async def test_advance_lump_sum_manual_kept(classifier, gateway):  # EC-13
    gateway.push("classify", {"type": "SecuritySettlement", "confidence": 0.95})
    gateway.push("extract", {"title": "T", "summary": "Die Bank rechnet ab.", "fields": adv(gross_amount=77.0)})
    out = await classifier.run(frontmatter(manual=["fields.gross_amount"]),
                               ADV_TEXT.format("Vorabpauschale gem. § 18 InvStG 90,00 EUR"))
    assert out["fields"]["gross_amount"] == 77.0


def test_advance_lump_sum_upper_limit():  # AK-66, AK-67
    d = {"transaction_type": "advance_lump_sum", "quantity": 100.0, "dividend_per_unit": 1.2}
    assert n.settlement_check({**d, "gross_amount": 120.0}) == {}
    assert n.settlement_check({**d, "gross_amount": 10.0}) == {}
    assert n.settlement_check({**d, "gross_amount": 150.0}) == {"amount_mismatch": True, "amount_difference": 30.0}
    assert n.settlement_check({**d, "gross_amount": 0.0}) == {"amount_mismatch": True, "amount_difference": -120.0}
    tiny = {"transaction_type": "advance_lump_sum", "quantity": 4.0, "dividend_per_unit": 0.001}
    assert n.settlement_check({**tiny, "gross_amount": 0.0}) == {}


SELL = {**BASE, "transaction_type": "sell", "quantity": 20, "gross_amount": 1000.0, "settlement_amount": 995.0,
        "fees": [{"type": "Provision", "amount": 5.0, "currency": "EUR"}]}


async def test_unprinted_taxes_dropped(classifier, gateway):  # AK-63, EC-14
    text = (f"Wertpapierabrechnung {ISIN}\nKurswert 1.000,00 EUR\nProvision 5,00 EUR\n"
            "Gesamtbetrag zu Ihren Gunsten EUR 995,00\nKapSt-pflichtiger Kapitalertrag 400,00 EUR\n"
            "Mit Sparer-Pauschbetrag verrechnet 400,00 EUR\nKapitalertragsteuer 100,00 EUR")
    taxes = [{"type": "Kapitalertragsteuer", "amount": 100.0}, {"type": "Solidaritätszuschlag", "amount": 5.5}]
    f = (await run(classifier, gateway, "x", {**SELL, "taxes": taxes}, text))["fields"]
    assert f["taxes"] == [] and "amount_mismatch" not in f
    # no final amount: first page only
    text = f"{ISIN}\nKapitalertragsteuer 0,00 EUR\n## Seite 1\nx\n## Seite 2\nSolidaritätszuschlag 5,50 EUR"
    assert (await run(classifier, gateway, "x", {**SELL, "taxes": taxes}, text))["fields"]["taxes"] == []


async def test_printed_taxes_always_kept(classifier, gateway):  # AK-64, AK-65
    text = (f"Wertpapierabrechnung {ISIN}\nKapitalertragsteuer 10,00 EUR\nSolidaritätszuschlag EUR\n0,55\n"
            "Kirchensteuer 0,90 EUR\nAusländische Quellensteuer 1,10 EUR\nGesamtbetrag zu Ihren Gunsten EUR 995,00")
    f = (await run(classifier, gateway, "x", {**SELL, "taxes": []}, text))["fields"]
    assert [(t["type"], t["amount"]) for t in f["taxes"]] == [
        ("capital_gains_tax", 10.0), ("solidarity_surcharge", 0.55), ("church_tax", 0.9),
        ("foreign_withholding_tax", 1.1)]
    assert f["amount_mismatch"] is True


async def test_taxes_manual_kept(classifier, gateway):  # EC-13
    gateway.push("classify", {"type": "SecuritySettlement", "confidence": 0.95})
    gateway.push("extract", {"title": "T", "summary": "Die Bank rechnet ab.",
                             "fields": {**SELL, "taxes": [{"type": "church_tax", "amount": 3.0}]}})
    out = await classifier.run(frontmatter(manual=["fields.taxes"]), f"Wertpapierabrechnung {ISIN}\nKirchensteuer 1,00 EUR")
    assert out["fields"]["taxes"][0]["amount"] == 3.0


@pytest.mark.parametrize("sep", ["", " "])
def test_tax_rate_is_not_read_as_amount(sep):
    """Label with rate in one line, currency and amount in the next ones (bank layout)."""
    text = (f"## Seite 1\nKapitalertragsteuer 25,00{sep}%\nEUR\n9,53\nSolidaritätszuschlag 5,50{sep}%\nEUR\n0,52\n"
            "Gesamtbetrag zu Ihren Gunsten\nEUR\n44,37\n")
    assert [(t["type"], t["amount"]) for t in printed_taxes(text)] == [
        ("capital_gains_tax", 9.53), ("solidarity_surcharge", 0.52)]
