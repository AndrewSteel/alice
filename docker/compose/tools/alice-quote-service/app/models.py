"""Provider-neutral data types."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal


class UnknownIsin(Exception):
    """The provider does not know the ISIN."""


class ProviderUnavailable(Exception):
    """No usable answer (timeout, network, 5xx, 429, unreadable format)."""


@dataclass
class Quote:
    isin: str
    price: Decimal | None
    currency: str | None
    quoted_at: datetime | None
    change_abs: Decimal | None = None
    change_pct: Decimal | None = None
    name: str | None = None
    source: str = ""
    fetched_at: datetime | None = None


@dataclass
class Series:
    """Daily prices, ascending by day. currency None: not determinable."""
    currency: str | None
    points: list[tuple[date, Decimal]] = field(default_factory=list)


@dataclass
class Venue:
    """One trading venue of an instrument. ref is opaque and only meaningful to the provider."""
    ref: str
    name: str
    currency: str | None
    is_default: bool = False


@dataclass
class CloseRecord:
    """Stored result of a closing-price lookup. status: price | no_price | unknown_isin."""
    isin: str
    quote_date: date
    status: str
    price: Decimal | None = None
    currency: str | None = None
    price_date: date | None = None
    source: str = ""
    checked_at: datetime | None = None
