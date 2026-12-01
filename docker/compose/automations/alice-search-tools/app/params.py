"""Validation of tool parameters: errors name parameter and value so the LLM can correct them (AK-46)."""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation

from .errors import InvalidParameter

DOC_TYPES = ("Invoice", "BankStatement", "SecuritySettlement", "Contract", "Document")
# German names the LLM may still use
DOC_TYPE_ALIASES = {"rechnung": "Invoice", "kontoauszug": "BankStatement", "dokument": "Document",
                    "wertpapierabrechnung": "SecuritySettlement", "vertrag": "Contract"}
SORT_MODES = ("relevance", "recency")
_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def blank(value) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def text(args: dict, name: str) -> str | None:
    v = args.get(name)
    if blank(v):
        return None
    if isinstance(v, (dict, list)):
        raise InvalidParameter(name, v, "Text erwartet")
    return str(v).strip()


def day(args: dict, name: str) -> date | None:
    v = text(args, name)
    if v is None:
        return None
    if not _ISO.match(v):
        raise InvalidParameter(name, v, "erwartet JJJJ-MM-TT")
    try:
        return date.fromisoformat(v)
    except ValueError:
        raise InvalidParameter(name, v, "kein gültiges Datum") from None


def day_range(args: dict, start="date_from", end="date_to") -> tuple[date | None, date | None]:
    a, b = day(args, start), day(args, end)
    if a and b and a > b:
        a, b = b, a
    return a, b


def utc(d: date) -> str:
    return datetime(d.year, d.month, d.day, tzinfo=timezone.utc).isoformat().replace("+00:00", "Z")


def utc_next(d: date) -> str:
    return utc(d + timedelta(days=1))


def limit(args: dict, default: int, name: str = "limit") -> int:
    v = args.get(name)
    if blank(v):
        return default
    try:
        n = int(str(v).strip())
    except ValueError:
        raise InvalidParameter(name, v, "ganze Zahl von 1 bis 100 erwartet") from None
    if isinstance(v, float) and v != n:
        raise InvalidParameter(name, v, "ganze Zahl von 1 bis 100 erwartet")
    if not 1 <= n <= 100:
        raise InvalidParameter(name, v, "erlaubt sind 1 bis 100")
    return n


def choice(args: dict, name: str, allowed, default=None, aliases=None):
    v = text(args, name)
    if v is None:
        return default
    key = v.lower()
    if aliases and key in aliases:
        return aliases[key]
    for a in allowed:
        if a.lower() == key:
            return a
    raise InvalidParameter(name, v, f"erlaubt: {', '.join(allowed)}")


def doc_type(args: dict) -> str | None:
    v = text(args, "doc_type")
    if v is None or v.lower() in ("alle", "all"):
        return None
    return choice({"doc_type": v}, "doc_type", DOC_TYPES, aliases=DOC_TYPE_ALIASES)


def sort_mode(args: dict) -> str:
    return choice(args, "sort_mode", SORT_MODES, "relevance")


def amount(args: dict, name: str) -> Decimal | None:
    v = args.get(name)
    if blank(v):
        return None
    try:
        d = Decimal(str(v).strip().replace(",", "."))
    except InvalidOperation:
        raise InvalidParameter(name, v, "Zahl erwartet") from None
    if not d.is_finite():
        raise InvalidParameter(name, v, "Zahl erwartet")
    return d


def boolean(args: dict, name: str, default: bool | None = None) -> bool | None:
    v = args.get(name)
    if blank(v):
        return default
    if isinstance(v, bool):
        return v
    s = str(v).strip().lower()
    if s in ("true", "1", "ja", "yes"):
        return True
    if s in ("false", "0", "nein", "no"):
        return False
    raise InvalidParameter(name, v, "true oder false erwartet")


def tags(args: dict) -> list[str]:
    v = args.get("tags")
    if blank(v):
        return []
    if isinstance(v, str):
        return [t.strip() for t in v.split(",") if t.strip()]
    if isinstance(v, list):
        return [str(t).strip() for t in v if str(t).strip()]
    raise InvalidParameter("tags", v, "Liste oder kommagetrennter Text erwartet")
