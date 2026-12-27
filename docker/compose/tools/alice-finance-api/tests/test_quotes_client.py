"""QuoteClient against a mocked quote service (AK-13 to AK-16)."""
import asyncio
import json
from datetime import date
from decimal import Decimal

import httpx

from app.quotes import QuoteClient

A, B = "XX0000000011", "XX0000000029"


def client(handler, deadline=7.0):
    return QuoteClient("http://q", httpx.MockTransport(handler), deadline)


async def test_bundled_and_filters_currency_and_missing():
    seen = []

    def handler(req):
        body = json.loads(req.content)
        seen.append((req.url.path, body))
        if req.url.path == "/quotes/current":
            return httpx.Response(200, json={"quotes": [
                {"isin": A, "status": "ok", "price": "12.5", "currency": "EUR", "quoted_at": "t", "stale": True,
                 "change_abs": "0.1", "change_pct": "0.8"},
                {"isin": B, "status": "ok", "price": "9", "currency": "USD"}]})
        return httpx.Response(200, json={"quotes": [
            {"isin": A, "date": "2025-12-31", "status": "ok", "price": "10", "currency": "EUR"},
            {"isin": A, "date": "2024-12-31", "status": "no_price", "price": None, "currency": None}]})

    prices, closes = await client(handler).fetch([A, B], {A: {date(2025, 12, 31), date(2024, 12, 31)}})
    assert [p for p, _ in seen] == ["/quotes/current", "/quotes/close"] and seen[0][1] == {"isins": [A, B]}
    assert set(prices) == {A} and prices[A].price == Decimal("12.5") and prices[A].stale
    assert closes == {(A, date(2025, 12, 31)): Decimal(10)}


async def test_errors_mean_no_price():
    def handler(req):
        return httpx.Response(500)
    assert await client(handler).fetch([A], {A: {date(2025, 12, 31)}}) == ({}, {})


async def test_deadline_bounds_total_time():
    async def handler(req):
        await asyncio.sleep(5)
        return httpx.Response(200, json={"quotes": []})
    loop = asyncio.get_running_loop()
    t0 = loop.time()
    assert await client(handler, deadline=0.3).fetch([A], {}) == ({}, {})
    assert loop.time() - t0 < 2


async def test_nothing_to_ask_makes_no_call():
    def handler(req):
        raise AssertionError("no call expected")
    assert await client(handler).fetch([], {}) == ({}, {})
