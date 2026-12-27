"""ING module against a mocked transport (never the real API)."""
import json
from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

import httpx
import pytest

from app.models import ProviderUnavailable, UnknownIsin
from app.providers.ing import IngProvider

ISIN = "DE0007164600"
HEADER = {"name": "SAP SE", "isin": ISIN, "price": 171.23, "currencySign": "EUR", "changeAbsolute": 1.5,
          "changePercent": 0.9, "priceChangeDate": "2026-12-24T17:30:00+01:00", "exchangeName": "X"}


def provider(handler):
    client = httpx.AsyncClient(base_url="http://fake.invalid/api/v1", transport=httpx.MockTransport(handler))
    return IngProvider(client=client)


async def test_current_parsed_and_only_isin_sent():
    seen = []

    def handler(req):
        seen.append(req)
        return httpx.Response(200, json=HEADER)
    q = await provider(handler).current(ISIN)
    assert q.price == Decimal("171.23") and q.currency == "EUR" and q.name == "SAP SE"
    assert q.quoted_at.utcoffset() is not None
    assert dict(seen[0].url.params) == {"isinOrSearchTerm": ISIN, "isKnownIsin": "true", "includeAvailableExchanges": "false"}  # AK-19
    assert not seen[0].content and set(seen[0].headers) <= {"host", "accept", "accept-encoding", "connection", "user-agent"}


async def test_errors_mapped():
    for status, exc in [(404, UnknownIsin), (500, ProviderUnavailable), (429, ProviderUnavailable)]:
        with pytest.raises(exc):
            await provider(lambda r, s=status: httpx.Response(s)).current(ISIN)
    with pytest.raises(ProviderUnavailable):
        await provider(lambda r: httpx.Response(200, content=b"<html>")).current(ISIN)

    def boom(req):
        raise httpx.ConnectTimeout("t")
    with pytest.raises(ProviderUnavailable):
        await provider(boom).current(ISIN)


async def test_missing_price_is_none_not_zero():
    q = await provider(lambda r: httpx.Response(200, json={**HEADER, "price": None, "currencySign": ""})).current(ISIN)
    assert q.price is None and q.currency is None


def chart_handler(identifier="1,abc,7,814", exchanges=None):
    berlin = ZoneInfo("Europe/Berlin")
    ms = lambda d: int(datetime(d.year, d.month, d.day, tzinfo=berlin).timestamp() * 1000)
    data = [[ms(date(2025, 12, 30)), 10.5], [ms(date(2025, 12, 31)), 11.25]]

    def handler(req):
        if req.url.path.endswith(f"/charts/shm/{ISIN}"):
            return httpx.Response(200, json={"instruments": [{"identifier": identifier, "data": data}]})
        assert req.url.params["includeAvailableExchanges"] == "true"
        return httpx.Response(200, json={"exchanges": exchanges if exchanges is not None else
                                         [{"currencyId": 814, "currencySymbol": "EUR"}]})
    return handler


async def test_series_with_currency_and_berlin_days():
    s = await provider(chart_handler()).series(ISIN)
    assert s.currency == "EUR"
    assert s.points == [(date(2025, 12, 30), Decimal("10.5")), (date(2025, 12, 31), Decimal("11.25"))]


async def test_series_currency_unknown():
    assert (await provider(chart_handler(exchanges=[])).series(ISIN)).currency is None


async def test_series_changed_format_is_unavailable():
    with pytest.raises(ProviderUnavailable):
        await provider(lambda r: httpx.Response(200, json={"instruments": []})).series(ISIN)
    with pytest.raises(ProviderUnavailable):
        await provider(chart_handler(identifier="broken")).series(ISIN)
    with pytest.raises(UnknownIsin):
        await provider(lambda r: httpx.Response(404)).series(ISIN)


async def test_venues_and_venue_series_send_only_provider_ids():
    seen = []

    def handler(req):
        seen.append(req)
        if req.url.path.endswith(f"/components/exchanges/{ISIN}"):
            return httpx.Response(200, json={"items": [
                {"exchangeCode": "B", "exchangeName": "Stuttgart", "quotationId": "x.12.814", "currencyIsoCode": "EUR", "sortOrder": 2, "isDefault": False},
                {"exchangeCode": "A", "exchangeName": "Xetra", "quotationId": "x.7.814", "currencyIsoCode": "EUR", "sortOrder": 1, "isDefault": True}]})
        return chart_handler()(req)
    p = provider(handler)
    vs = await p.venues(ISIN)
    assert [(v.name, v.ref, v.currency, v.is_default) for v in vs] == [("Xetra", "7.814", "EUR", True), ("Stuttgart", "12.814", "EUR", False)]
    s = await p.series(ISIN, vs[1])
    assert s.currency == "EUR" and len(s.points) == 2
    assert dict(seen[-1].url.params) == {"timeRange": "Maximum", "exchangeId": "12", "currencyId": "814"}  # AK-19
    assert len(seen) == 2  # no extra currency lookup


async def test_venues_errors():
    with pytest.raises(ProviderUnavailable):
        await provider(lambda r: httpx.Response(500)).venues(ISIN)
    with pytest.raises(ProviderUnavailable):
        await provider(lambda r: httpx.Response(200, json={"items": [{"quotationId": None}]})).venues(ISIN)
