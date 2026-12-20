"""Rule based checks without LLM: values, check digits, balance, title (AK-14, AK-16, AK-18, AK-28–30, EC-5–8)."""
import pytest

from app import normalize as n

VALID_IBAN = "DE89370400440532013000"  # public example IBAN
VALID_ISIN = "US0378331005"  # public example ISIN


@pytest.mark.parametrize("raw,expected", [
    ("2026-10-14", "2026-10-14"), ("14.10.2026", "2026-10-14"), ("1.2.2026", "2026-02-01"),
    ("2026-10-14T00:00:00", "2026-10-14"), ("31.13.2026", None), ("2026-02-30", None), ("Oktober", None),
    (20261014, None), (None, None),
])
def test_dates(raw, expected):
    assert n.parse_date(raw) == expected


@pytest.mark.parametrize("raw,expected", [
    (12.5, 12.5), (3, 3.0), ("1.234,56", 1234.56), ("-12,00", -12.0), ("12,00 S", -12.0), ("12,00 H", 12.0),
    ("12,00-", -12.0), ("1,234.56", 1234.56), ("1.234.567", 1234567.0), ("12,5 €", 12.5), ("EUR 99.90", 99.9),
    ("1.234", None), ("ca. zwanzig", None), ("", None), (True, None), ("12,3,4", None),
])
def test_amounts(raw, expected):  # EC-5, AK-14
    assert n.parse_amount(raw) == expected


def test_iban_isin():  # AK-16
    assert n.iban("de89 3704 0044 0532 0130 00") == VALID_IBAN
    assert n.iban("DE89370400440532013001") is None
    assert n.iban("kein iban") is None
    assert n.isin(VALID_ISIN) == VALID_ISIN
    assert n.isin("us 0378331005") == VALID_ISIN
    assert n.isin("US0378331006") is None


def test_currency_tags_enum():
    assert n.currency("eur") == "EUR" and n.currency("€") == "EUR" and n.currency("Euro") == "EUR"
    assert n.currency("Euronen") is None
    assert n.tags(["Strom", "strom", " Abrechnung ", "", 3]) == ["Strom", "Abrechnung", "3"]
    assert len(n.tags([f"t{i}" for i in range(12)])) == 8
    assert n.convert("transaction_type", "Buy") == "buy"
    assert n.convert("transaction_type", "swap") is None


def test_normalize_fields_exact_set():  # AK-12, AK-13, AK-14
    f = n.normalize_fields("Contract", {"contract_type": "Strom", "invoice_number": "R-1", "start_date": "31.13.2026",
                                        "monthly_cost": "ca. zwanzig", "annual_cost": "240,00"})
    assert list(f) == ["document_date", "document_period", "sender", "sender_original", "recipient",
                       "recipient_original", "tags", "contract_type", "contract_partner",
                       "contract_partner_original", "sign_date", "start_date", "end_date", "notice_period", "monthly_cost", "annual_cost",
                       "currency"]
    assert f["contract_type"] == "Strom" and f["start_date"] is None and f["monthly_cost"] is None
    assert f["annual_cost"] == 240.0
    assert list(n.normalize_fields("Document", "kaputt")) == [
        "document_date", "document_period", "sender", "sender_original", "recipient", "recipient_original", "tags"]


def test_line_items():
    f = n.normalize_fields("Invoice", {"line_items": [{"description": "Strom", "quantity": "2", "amount": "10,50"},
                                                      {"description": None}, "x"]})
    assert f["line_items"] == [{"description": "Strom", "quantity": 2.0, "amount": 10.5}]


def test_amounts_not_rounded():  # AK-58
    f = n.normalize_fields("SecuritySettlement", {"price": "101,1732", "quantity": 126.47256,
                                                  "settlement_amount": 5545.72})
    assert (f["price"], f["quantity"], f["settlement_amount"]) == (101.1732, 126.47256, 5545.72)


@pytest.mark.parametrize("raw,date,period", [
    ("1989", None, "1989"), ("2015-03", None, "2015-03"), ("03/2015", None, "2015-03"),
    ("2015-03-07", "2015-03-07", None), ("kaputt", None, None), ("2015-13", None, None)])
def test_document_period(raw, date, period):  # AK-56
    f = n.normalize_fields("Document", {"document_date": raw})
    assert (f["document_date"], f["document_period"]) == (date, period)
    f = n.normalize_fields("Document", {"document_date": None, "document_period": raw})
    assert f["document_date"] is None and f["document_period"] == (period if raw != "2015-03-07" else None)


def test_document_period_not_with_full_date():  # AK-56
    f = n.normalize_fields("Document", {"document_date": "2015-03-07", "document_period": "2015"})
    assert f["document_period"] is None


def test_no_invented_day():  # AK-57
    f = n.normalize_fields("Invoice", {"invoice_date": "2015", "due_date": "2015-01-01", "due_date_precision": "year",
                                       "document_date": "1989-01-01", "document_date_precision": "year"})
    assert f["invoice_date"] is None and f["due_date"] is None
    assert f["document_date"] is None and f["document_period"] == "1989"
    f = n.normalize_fields("Invoice", {"invoice_date": "2015-01-01"})  # an explicit 1 January stays
    assert f["invoice_date"] == "2015-01-01"


def test_latin_names():  # AK-59
    f = n.normalize_fields("Document", {"sender": "Ctrip", "sender_original": "携程旅行网机票预订部",
                                        "recipient": "Max Müller", "recipient_original": "Max Müller"})
    assert (f["sender"], f["sender_original"]) == ("Ctrip", "携程旅行网机票预订部")
    assert (f["recipient"], f["recipient_original"]) == ("Max Müller", None)
    f = n.normalize_fields("Document", {"sender": "携程旅行网"})
    assert (f["sender"], f["sender_original"]) == (None, "携程旅行网")
    f = n.normalize_fields("Contract", {"contract_partner": "Яндекс"})
    assert (f["contract_partner"], f["contract_partner_original"]) == (None, "Яндекс")


def tx(d, amount, purpose="Miete"):
    return {"booking_date": d, "value_date": d, "counterparty": "X", "purpose": purpose, "amount": amount}


def test_transactions_need_amount():  # AK-60
    raw = [{"booking_date": "2026-10-01", "booking_type": "Lastschrift", "purpose": "Miete", "amount": "-10,5"},
           {"purpose": "Umbau"}, {"booking_date": "2026-10-02", "purpose": "x", "amount": "n/a"},
           {"booking_type": "Gutschrift", "amount": 0}]
    out = n.transactions(raw)
    assert [t["purpose"] for t in out] == ["Miete", None] and out[0]["booking_type"] == "Lastschrift"
    assert out[1]["amount"] == 0.0 and out[1]["booking_type"] == "Gutschrift"
    f = n.normalize_fields("BankStatement", {"transactions": raw})
    assert len(f["transactions"]) == 2


def item(amount, quantity=None):
    return {"description": "x", "quantity": quantity, "amount": amount}


def test_line_items_check():  # AK-61, EC-19
    assert n.line_items_check({"line_items": [item(10.0), item(5.0)], "amount_net": 15.0}) == {}
    assert n.line_items_check({"line_items": [item(10.0), item(7.85)], "amount_gross": 17.85, "amount_net": 15.0}) == {}
    assert n.line_items_check({"line_items": [item(10.0), item(4.0)], "amount_net": 15.0, "amount_gross": 17.85}) == {
        "line_items_mismatch": True, "line_items_difference": 1.0}
    assert n.line_items_check({"line_items": [item(10.0), item(-2.0)], "amount_net": 8.0}) == {}  # discount
    assert n.line_items_check({"line_items": [item(10.0)], "amount_net": None, "amount_gross": None}) == {}
    assert n.line_items_check({"line_items": None, "amount_net": 1.0}) == {}
    assert n.line_items_check({"line_items": [item(None)], "amount_net": 1.0}) == {}


def test_merge_transactions():  # AK-27
    a = [tx("2026-10-01", -10.0), tx("2026-10-02", -5.0, "Kaffee"), tx("2026-10-02", -5.0, "Kaffee")]
    b = [tx("2026-10-02", -5.0, " kaffee "), tx("2026-10-03", 100.0)]
    c = [tx("2026-10-04", 1.0)]
    out = n.merge_transactions([a, b, [], c])
    assert out == a + [b[1], c[0]]  # duplicate at the border once, equal ones inside a section both kept


def test_balance():  # AK-28–30
    txs = [tx("2026-10-01", -200.0), tx("2026-10-02", 50.0)]
    assert n.balance_check({"opening_balance": 1000.0, "closing_balance": 850.0, "transactions": txs}) == {}
    assert n.balance_check({"opening_balance": 1000.0, "closing_balance": 900.0, "transactions": txs}) == {
        "balance_mismatch": True, "balance_difference": 50.0}
    assert n.balance_check({"opening_balance": None, "closing_balance": 900.0, "transactions": txs}) == {}
    assert n.balance_check({"opening_balance": 10.0, "closing_balance": 10.0, "transactions": []}) == {}


def test_title():  # AK-17, AK-18, EC-6, EC-7, EC-8
    tz = "Europe/Berlin"
    assert n.build_title("Stromrechnung Stadtwerke Oktober 2026", "x.pdf", "2026-10-14T07:32:11+00:00", None, tz) \
        == "2026-10-14 09.32.11 Stromrechnung Stadtwerke Oktober 2026"
    assert n.build_title("2026-10-14 09.32.11 Stromrechnung", "x.pdf", "2026-10-14T07:32:11+00:00", None, tz) \
        == "2026-10-14 09.32.11 Stromrechnung"
    assert n.build_title("2026-10-01 – Stromrechnung", "x", "kaputt", "2026-11-01T10:00:00+00:00", tz) \
        == "2026-11-01 11.00.00 Stromrechnung"
    long = "Sehr " * 30 + "lang"
    t = n.build_title(long, "x", "2026-10-14T07:32:11+00:00", None, tz)
    rest = t[len("2026-10-14 09.32.11 "):]
    assert len(rest) <= 80 and rest.endswith("Sehr") and not rest.endswith(" ")
    assert n.build_title("", "scan.pdf", None, None, tz) == "scan.pdf"
    assert n.build_title("Rechnung: A/B 🎉", "x", None, None, tz) == "Rechnung: A/B 🎉"
