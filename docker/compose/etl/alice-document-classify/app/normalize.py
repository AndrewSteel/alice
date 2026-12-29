"""Rule based checks without LLM: value normalisation, IBAN/ISIN check digits, balance check, title.

Values that cannot be read unambiguously become None: nothing is guessed (spec "Felder").
"""
from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime
from zoneinfo import ZoneInfo

TYPES = ("Invoice", "BankStatement", "Contract", "SecuritySettlement", "Document")
TRANSACTION_TYPES = ("buy", "sell", "reinvest", "dividend", "cancellation", "advance_lump_sum")
# older wording: a distribution is a dividend (PROJ-173)
TRANSACTION_TYPE_ALIASES = {"distribution": "dividend"}
TITLE_MAX = 80

COMMON = {"document_date": "date", "document_period": "period", "sender": "text", "sender_original": "text",
          "recipient": "text", "recipient_original": "text", "tags": "tags"}
# name field -> its original-script companion (PROJ-118 "Namen in lateinischer Schrift")
NAME_ORIGINALS = {"sender": "sender_original", "recipient": "recipient_original",
                  "contract_partner": "contract_partner_original"}
TYPE_FIELDS = {
    "Invoice": {"invoice_number": "text", "invoice_date": "date", "due_date": "date", "amount_gross": "amount",
                "amount_net": "amount", "vat_rate": "number", "currency": "currency", "line_items": "line_items"},
    "BankStatement": {"bank_name": "text", "account_holder": "text", "iban": "iban", "period_from": "date",
                      "period_to": "date", "opening_balance": "amount", "closing_balance": "amount",
                      "currency": "currency", "transactions": "transactions"},
    "SecuritySettlement": {"bank": "text", "depot_number": "text", "transaction_date": "date",
                           "security_name": "text", "isin": "isin", "transaction_type": "transaction_type",
                           "quantity": "number", "price": "amount", "settlement_amount": "amount",
                           "currency": "currency", "account_holder": "text", "wkn": "text",
                           "order_number": "text", "value_date": "date", "exchange": "text",
                           "price_currency": "currency", "gross_amount": "amount", "gross_currency": "currency",
                           "exchange_rate": "number", "exchange_rate_currency": "currency",
                           "dividend_per_unit": "amount", "dividend_currency": "currency", "dividend_per_unit_exempt": "amount",
                           "dividend_exempt_currency": "currency", "cancelled_order_number": "text",
                           "fees": "fees", "taxes": "taxes"},
    "Contract": {"contract_type": "text", "contract_partner": "text", "contract_partner_original": "text", "sign_date": "date", "start_date": "date",
                 "end_date": "date", "notice_period": "text", "monthly_cost": "amount", "annual_cost": "amount",
                 "currency": "currency"},
    "Document": {},
}
LINE_ITEM = {"description": "text", "quantity": "number", "amount": "amount"}
FEE = {"type": "text", "amount": "amount", "currency": "currency"}
# wording of the settlement -> fee type; unknown fees keep their original wording as type
FEE_TYPES = {"commission": "commission", "courtage": "commission", "exchange_fee": "exchange_fee",
             "handelsplatzgebühr": "exchange_fee", "handelsplatzgebuehr": "exchange_fee",
             "brokerage": "brokerage", "provision": "brokerage"}
TAX = {"type": "text", "rate": "number", "amount": "amount", "currency": "currency"}
# wording of the settlement -> tax type; unknown taxes keep their original wording as type
TAX_TYPES = {"capital_gains_tax": "capital_gains_tax", "kapitalertragsteuer": "capital_gains_tax",
             "kapitalertragssteuer": "capital_gains_tax", "kapst": "capital_gains_tax",
             "solidarity_surcharge": "solidarity_surcharge", "solidaritätszuschlag": "solidarity_surcharge",
             "solidaritaetszuschlag": "solidarity_surcharge", "soli": "solidarity_surcharge",
             "church_tax": "church_tax", "kirchensteuer": "church_tax",
             "foreign_withholding_tax": "foreign_withholding_tax", "quellensteuer": "foreign_withholding_tax",
             "ausländische quellensteuer": "foreign_withholding_tax",
             "auslaendische quellensteuer": "foreign_withholding_tax"}
SETTLEMENT_CURRENCY = "EUR"
TRANSACTION = {"booking_date": "date", "value_date": "date", "booking_type": "text", "counterparty": "text",
               "purpose": "text", "amount": "amount"}


def field_spec(doc_type: str) -> dict:
    return {**COMMON, **TYPE_FIELDS[doc_type]}


# ---------------------------------------------------------------- single values
def text(value) -> str | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        value = str(value)
    if not isinstance(value, str):
        return None
    value = " ".join(value.split())
    return value or None


_ISO = re.compile(r"^(\d{4})-(\d{1,2})-(\d{1,2})(?:[T ].*)?$")
_DE = re.compile(r"^(\d{1,2})\.(\d{1,2})\.(\d{4})$")


def parse_date(value) -> str | None:
    if not isinstance(value, str):
        return None
    value = value.strip()
    m = _ISO.match(value)
    if m:
        y, mo, d = m.groups()
    else:
        m = _DE.match(value)
        if not m:
            return None
        d, mo, y = m.groups()
    try:
        return date(int(y), int(mo), int(d)).isoformat()
    except ValueError:
        return None


_PERIOD = re.compile(r"^(\d{4})(?:-(\d{1,2}))?$")
_PERIOD_DE = re.compile(r"^(?:(\d{1,2})[./])?(\d{4})$")


def parse_period(value) -> str | None:
    """Incomplete date as `YYYY` or `YYYY-MM` (AK-56); a complete date or anything else → None."""
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        return None
    v = str(value).strip()
    m = _PERIOD.match(v)
    if m:
        y, mo = m.groups()
    else:
        m = _PERIOD_DE.match(v)
        if not m:
            return None
        mo, y = m.groups()
    if not 1000 <= int(y) <= 2999:
        return None
    if mo is None:
        return y
    return f"{y}-{int(mo):02d}" if 1 <= int(mo) <= 12 else None


def is_latin(value: str) -> bool:
    """False only for a name that has letters, none of them Latin (e.g. 携程旅行网)."""
    letters = [c for c in value if c.isalpha()]
    return not letters or any(unicodedata.name(c, "").startswith("LATIN") for c in letters)


def parse_number(value) -> float | None:
    """Number from a JSON number or a German/English formatted string; ambiguous → None (EC-5)."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value) if value == value and abs(value) != float("inf") else None
    if not isinstance(value, str):
        return None
    s = value.strip().replace("−", "-").replace(" ", " ")
    sign = 1
    m = re.search(r"\s*\b([SH])$", s)  # Soll (debit) / Haben (credit) on bank statements
    if m:
        sign = -1 if m.group(1) == "S" else 1
        s = s[:m.start()]
    s = re.sub(r"(?i)\s*(eur|euro|usd|chf|gbp|€|\$|%)\s*", "", s).strip()
    s = s.replace(" ", "").replace("'", "")
    if s.endswith("-"):
        s, sign = s[:-1], -sign
    elif s.endswith("+"):
        s = s[:-1]
    if s.startswith("+"):
        s = s[1:]
    elif s.startswith("-"):
        s, sign = s[1:], -sign
    if not re.fullmatch(r"[\d.,]+", s) or not re.search(r"\d", s):
        return None
    if "," in s and "." in s:
        dec = "," if s.rfind(",") > s.rfind(".") else "."
        thou = "." if dec == "," else ","
        int_part, frac = s.rsplit(dec, 1)
        if not re.fullmatch(r"\d{1,3}(\%s\d{3})*" % thou, int_part) or not frac.isdigit():
            return None
        num = float(int_part.replace(thou, "") + "." + frac)
    elif "," in s:
        if s.count(",") > 1:
            if not re.fullmatch(r"\d{1,3}(,\d{3})+", s):
                return None
            num = float(s.replace(",", ""))
        else:
            int_part, frac = s.split(",")
            if not int_part.isdigit() or not frac.isdigit():
                return None
            num = float(f"{int_part}.{frac}")
    elif "." in s:
        if s.count(".") > 1:
            if not re.fullmatch(r"\d{1,3}(\.\d{3})+", s):
                return None
            num = float(s.replace(".", ""))
        else:
            int_part, frac = s.split(".")
            if not int_part.isdigit() or not frac.isdigit():
                return None
            if len(frac) == 3:  # "1.234": thousands (DE) or decimal (EN) → ambiguous
                return None
            num = float(f"{int_part}.{frac}")
    else:
        num = float(s)
    return sign * num


def parse_amount(value) -> float | None:
    """Amounts keep the precision of the source, no rounding (AK-58)."""
    return parse_number(value)


_CURRENCY_SYMBOLS = {"€": "EUR", "EURO": "EUR", "$": "USD", "£": "GBP", "FR.": "CHF", "SFR": "CHF"}


def currency(value) -> str | None:
    if not isinstance(value, str):
        return None
    v = value.strip().upper()
    v = _CURRENCY_SYMBOLS.get(v, v)
    return v if re.fullmatch(r"[A-Z]{3}", v) else None


def iban(value) -> str | None:
    """Normalized IBAN (no spaces, upper case) if the check digits are valid (AK-16)."""
    if not isinstance(value, str):
        return None
    v = re.sub(r"[\s-]", "", value).upper()
    if not re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{11,30}", v):
        return None
    digits = "".join(str(int(c, 36)) for c in v[4:] + v[:4])
    return v if int(digits) % 97 == 1 else None


def isin(value) -> str | None:
    """ISIN if the Luhn check digit over the expanded characters is valid (AK-16)."""
    if not isinstance(value, str):
        return None
    v = re.sub(r"\s", "", value).upper()
    if not re.fullmatch(r"[A-Z]{2}[A-Z0-9]{9}\d", v):
        return None
    digits = "".join(str(int(c, 36)) for c in v)
    total = 0
    for i, ch in enumerate(reversed(digits)):
        n = int(ch)
        if i % 2 == 1:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return v if total % 10 == 0 else None


def tags(value) -> list[str] | None:
    if isinstance(value, str):
        value = value.split(",")
    if not isinstance(value, list):
        return None
    out: list[str] = []
    for item in value:
        t = text(item)
        if t and t.lower() not in (o.lower() for o in out):
            out.append(t)
    return out[:8] or None


def _record(value, spec: dict) -> dict | None:
    if not isinstance(value, dict):
        return None
    rec = {k: convert(kind, value.get(k)) for k, kind in spec.items()}
    return rec if any(v is not None for v in rec.values()) else None


def _records(value, spec: dict, required: str | None = None) -> list[dict] | None:
    if not isinstance(value, list):
        return None
    recs = [r for r in (_record(v, spec) for v in value) if r is not None]
    return [r for r in recs if r.get(required) is not None] if required else recs


def convert(kind: str, value):
    if kind == "text":
        return text(value)
    if kind == "date":
        return parse_date(value)
    if kind == "period":
        return parse_period(value)
    if kind == "amount":
        return parse_amount(value)
    if kind == "number":
        return parse_number(value)
    if kind == "currency":
        return currency(value)
    if kind == "iban":
        return iban(value)
    if kind == "isin":
        return isin(value)
    if kind == "tags":
        return tags(value)
    if kind == "transaction_type":
        v = text(value)
        v = TRANSACTION_TYPE_ALIASES.get(v.lower(), v.lower()) if v else None
        return v if v in TRANSACTION_TYPES else None
    if kind == "fees":
        fees = _records(value, FEE, required="amount")
        for fee in fees or []:
            fee["type"] = FEE_TYPES.get((fee["type"] or "").lower(), fee["type"])
            fee["amount"] = abs(fee["amount"])  # fees are positive as in the PDF (PROJ-173)
        return fees
    if kind == "taxes":
        taxes = _records(value, TAX, required="amount")
        for tax in taxes or []:
            tax["type"] = TAX_TYPES.get((tax["type"] or "").lower(), tax["type"])
        return taxes
    if kind == "line_items":
        return _records(value, LINE_ITEM)
    if kind == "transactions":
        return _records(value, TRANSACTION, required="amount")  # no booking without amount (AK-60)
    raise ValueError(kind)


_PRECISION = {"year": 4, "jahr": 4, "month": 7, "monat": 7}


def _date_field(raw: dict, name: str) -> tuple[str | None, str | None]:
    """(date, period). A date is only taken with day, month and year. A partial value, or a complete one
    that the answer marks as year/month precision (`<name>_precision`), gives no date: no invented day
    (AK-56/57). The period is what is known (`YYYY` / `YYYY-MM`)."""
    value = raw.get(name)
    precision = text(raw.get(f"{name}_precision"))
    keep = _PRECISION.get(precision.lower()) if precision else None
    full = parse_date(value)
    if full and keep is None:
        return full, None
    return None, parse_period(full[:keep] if full and keep else value)


def normalize_fields(doc_type: str, raw) -> dict:
    """Exactly the common fields and those of `doc_type`, in table order; invalid → None (AK-12–14)."""
    raw = raw if isinstance(raw, dict) else {}
    out = {}
    for name, kind in field_spec(doc_type).items():
        if kind == "date":
            out[name], period = _date_field(raw, name)
            if name == "document_date":
                out["document_period"] = period or parse_period(raw.get("document_period"))
        elif name != "document_period":
            out[name] = convert(kind, raw.get(name))
    if out.get("document_date"):
        out["document_period"] = None
    # names in Latin script, the original script in `<name>_original` (AK-59)
    for name, original in NAME_ORIGINALS.items():
        if name not in out:
            continue
        if out[name] and not is_latin(out[name]):
            out[original] = out[original] or out[name]
            out[name] = None
        if out[original] and out[original] == out[name]:
            out[original] = None
    return {name: out[name] for name in field_spec(doc_type)}


def transactions(raw) -> list[dict] | None:
    return _records(raw, TRANSACTION, required="amount")


# ---------------------------------------------------------------- bank statements
def _same_booking(a: dict, b: dict) -> bool:
    def purpose(t):
        return " ".join((t.get("purpose") or "").lower().split())
    return (a.get("booking_date") == b.get("booking_date") and a.get("amount") == b.get("amount")
            and purpose(a) == purpose(b))


def merge_transactions(chunks: list[list[dict]]) -> list[dict]:
    """Transactions of all sections in document order. The same booking as last of one section and
    first of the next is taken once; equal bookings inside a section stay (AK-27)."""
    out: list[dict] = []
    prev_last: dict | None = None
    for txs in chunks:
        if prev_last is not None and txs and _same_booking(prev_last, txs[0]):
            txs = txs[1:]
        out.extend(txs)
        prev_last = txs[-1] if txs else None
    return out


def balance_check(fields: dict) -> dict:
    """Without LLM: opening + sum of bookings = closing (tolerance 0.01); mismatch → flag + difference."""
    opening, closing = fields.get("opening_balance"), fields.get("closing_balance")
    if opening is None or closing is None:
        return {}
    total = sum(t["amount"] for t in fields.get("transactions") or [] if t.get("amount") is not None)
    diff = round(closing - (opening + total), 2)
    if abs(diff) > 0.01:
        return {"balance_mismatch": True, "balance_difference": diff}
    return {}


def _within(diff: float, base: float, tolerance: float) -> bool:
    """Relative tolerance; below 1 EUR an absolute tolerance of 0.01."""
    if abs(base) < 1:
        return abs(diff) <= 0.01
    return abs(diff) / abs(base) <= tolerance


def settlement_check(fields: dict, tolerance: float = 0.01) -> dict:
    """Without LLM (PROJ-173). Checks: (1) gross amount must be in the settlement currency (EUR);
    (2) quantity x price (dividend / advance lump sum: x amount per unit; foreign currency: divided by the
    exchange rate) = gross amount; (3) final amount: buy gross + fees + taxes, sell/dividend gross - fees
    - taxes, advance lump sum taxes (no check for reinvest and cancellation). Mismatch -> flag + the
    largest difference. A missing value needed for a check -> that check is skipped."""
    action = fields.get("transaction_type")
    gross = fields.get("gross_amount")
    diffs: list[float] = []
    currency = fields.get("gross_currency")
    if currency and currency != SETTLEMENT_CURRENCY:
        return {"amount_mismatch": True, "amount_difference": None}
    qty = fields.get("quantity")
    if qty is not None and gross is not None:
        if action in ("dividend", "advance_lump_sum"):
            unit, unit_currency = fields.get("dividend_per_unit"), fields.get("dividend_currency")
        else:
            unit, unit_currency = fields.get("price"), fields.get("price_currency")
        if unit is not None:
            expected, rate_ok = qty * unit, True
            if unit_currency and currency and unit_currency != currency:
                rate = fields.get("exchange_rate")
                rate_ok = bool(rate)
                if rate_ok:
                    expected /= rate
            if rate_ok:
                diff = gross - expected
                if action == "advance_lump_sum":
                    # quantity x amount per unit is only the upper limit (AK-66, AK-67): bought during the
                    # year the advance lump sum is smaller; 0 is only right if the limit rounds to 0
                    if diff < 0 and gross == 0 and round(expected, 2) > 0:
                        diffs.append(diff)
                    elif diff > 0 and not _within(diff, gross or expected, tolerance):
                        diffs.append(diff)
                elif not _within(diff, gross or expected, tolerance):
                    diffs.append(diff)
    final = fields.get("settlement_amount")
    if final is not None and action in ("buy", "sell", "dividend", "advance_lump_sum"):
        fees = sum(f["amount"] for f in fields.get("fees") or [] if f.get("amount") is not None)
        taxes = sum(t["amount"] for t in fields.get("taxes") or [] if t.get("amount") is not None)
        expected = None
        if action == "advance_lump_sum":
            expected = taxes
        elif gross is not None:
            expected = gross + fees + taxes if action == "buy" else gross - fees - taxes
        if expected is not None:
            diff = final - expected
            if not _within(diff, final or expected, tolerance):
                diffs.append(diff)
    if not diffs:
        return {}
    return {"amount_mismatch": True, "amount_difference": round(max(diffs, key=abs), 2)}


def line_items_check(fields: dict) -> dict:
    """Without LLM: the sum of the line items equals `amount_net` or `amount_gross` (tolerance 0.01);
    neither → flag + difference to the nearer one (reference minus sum). No items, no amounts or no
    reference amount → no check (AK-61)."""
    amounts = [i["amount"] for i in fields.get("line_items") or [] if i.get("amount") is not None]
    refs = [fields[k] for k in ("amount_net", "amount_gross") if fields.get(k) is not None]
    if not amounts or not refs:
        return {}
    total = sum(amounts)
    diffs = [round(r - total, 2) for r in refs]
    if any(abs(d) <= 0.01 for d in diffs):
        return {}
    return {"line_items_mismatch": True, "line_items_difference": min(diffs, key=abs)}


# ---------------------------------------------------------------- title
_DATE_PREFIX = re.compile(r"^\s*\d{4}-\d{2}-\d{2}(?:[ T_]\d{2}[.:]\d{2}(?:[.:]\d{2})?)?\s*[-–—:|]?\s*")


def _when(value, tz: ZoneInfo) -> datetime | None:
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, str) and value.strip():
        try:
            dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        except ValueError:
            return None
    else:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=tz)
    return dt.astimezone(tz)


def title_prefix(modified, captured, timezone: str, mail_time: datetime | None = None) -> str:
    """`YYYY-MM-DD hh.mm.ss` in local time: for mail attachments the date of the oldest mail (AK-51/52),
    else the original's change time; without valid `modified` the capture time (EC-6, EC-16)."""
    tz = ZoneInfo(timezone)
    dt = _when(mail_time, tz) or _when(modified, tz) or _when(captured, tz)
    return dt.strftime("%Y-%m-%d %H.%M.%S") if dt else ""


_PREFIX = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}\.\d{2}\.\d{2}(?= |$)")


def with_prefix(title: str, prefix: str) -> str | None:
    """Title with its time prefix replaced (AK-53); None if the title has no time prefix."""
    m = _PREFIX.match(title or "") if prefix else None
    return prefix + title[m.end():] if m else None


def clean_title(value) -> str:
    t = text(value) or ""
    t = t.lstrip("# ").strip()
    while True:  # no double prefix if the LLM sends one (EC-8)
        stripped = _DATE_PREFIX.sub("", t, count=1)
        if stripped == t:
            break
        t = stripped
    if len(t) > TITLE_MAX:
        cut = t[:TITLE_MAX + 1]
        space = cut.rfind(" ")
        t = cut[:space] if space > 0 else t[:TITLE_MAX]
        t = t.rstrip(" -–—:;,.")
    return t


def build_title(llm_title, fallback: str, modified, captured, timezone: str,
                mail_time: datetime | None = None) -> str:
    t = clean_title(llm_title) or clean_title(fallback) or "Dokument"
    prefix = title_prefix(modified, captured, timezone, mail_time)
    return f"{prefix} {t}" if prefix else t
