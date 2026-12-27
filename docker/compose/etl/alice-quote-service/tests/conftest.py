"""Fixtures: a fake provider replaces the real price source (never contacted in tests)."""
import asyncio
import os
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest

from app.models import ProviderUnavailable, Quote, Series, UnknownIsin
from app.service import QuoteService
from app.store import MemoryStore

DSN = os.environ.get("TEST_POSTGRES_DSN")
SAP = "DE0007164600"
SIE = "DE0007236101"
ALL = "DE000BASF111"
US = "US0378331005"


class Clock:
    def __init__(self):
        self.t = datetime(2026, 12, 27, 12, 0, tzinfo=timezone.utc)

    def __call__(self):
        return self.t

    def advance(self, **kw):
        self.t += timedelta(**kw)


class FakeProvider:
    """Any object with name/current/series works as a provider (AK-21)."""
    name = "FakeSource"

    def __init__(self):
        self.prices = {}      # isin -> (price, currency)
        self.series_data = {}  # isin -> Series
        self.mode = {}        # isin -> "down" | "unknown" | "hang"
        self.calls = []

    async def current(self, isin):
        self.calls.append(("current", isin))
        m = self.mode.get(isin)
        if m == "hang":
            await asyncio.sleep(60)
        if m == "down":
            raise ProviderUnavailable("http 503")
        if m == "unknown" or isin not in self.prices:
            raise UnknownIsin()
        price, cur = self.prices[isin]
        return Quote(isin, price, cur, datetime(2026, 12, 24, 17, 30, tzinfo=timezone.utc),
                     Decimal("1.5"), Decimal("0.5"), f"Name {isin}", self.name)

    async def series(self, isin):
        self.calls.append(("series", isin))
        m = self.mode.get(isin)
        if m == "down":
            raise ProviderUnavailable("http 503")
        if m == "unknown" or isin not in self.series_data:
            raise UnknownIsin()
        return self.series_data[isin]

    def count(self, kind, isin=None):
        return sum(1 for k, i in self.calls if k == kind and (isin is None or i == isin))


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def provider():
    p = FakeProvider()
    p.prices = {SAP: (Decimal("171.23"), "EUR"), SIE: (Decimal("12.5"), "EUR"), US: (Decimal("250.1"), "USD")}
    return p


@pytest.fixture
def store():
    return MemoryStore()


@pytest.fixture
def service(provider, store, clock):
    return QuoteService(provider, store, clock=clock, deadline_seconds=0.5)


def series(*points, currency="EUR"):
    return Series(currency, [(date.fromisoformat(d), Decimal(p)) for d, p in points])
