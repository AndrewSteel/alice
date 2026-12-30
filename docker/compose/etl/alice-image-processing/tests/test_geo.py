"""Geoapify and the rate limit."""
import asyncio
import time

import pytest

from app.errors import TransientError
from app.geo import RateLimiter



async def test_geoapify_german(geoapify, geoapify_mock):  # AK-11
    loc = await geoapify.reverse(44.0596, 12.5683)
    assert loc == {"country": "Italien", "country_code": "IT", "city": "Rimini", "district": "Marina Centro"}
    p = geoapify_mock.requests[0]["params"]
    assert p["lang"] == "de" and p["format"] == "json" and p["apiKey"] == "test-geo-key"
    assert float(p["lat"]) == pytest.approx(44.0596)


async def test_geoapify_sea_without_city(geoapify, geoapify_mock):  # EC-4
    geoapify_mock.result = {"country": "Italien", "country_code": "it"}
    assert (await geoapify.reverse(44.1, 12.9))["city"] is None
    geoapify_mock.result = None
    assert await geoapify.reverse(44.1, 12.9) == {"country": None, "country_code": None, "city": None,
                                                  "district": None}


async def test_geoapify_error(geoapify, geoapify_mock):  # AK-16
    geoapify_mock.status = 500
    with pytest.raises(TransientError):
        await geoapify.reverse(1.0, 2.0)


async def test_rate_limit_five_per_second():  # AK-15
    limiter = RateLimiter(5)
    stamps = []
    for _ in range(12):
        await limiter.wait()
        stamps.append(time.monotonic())
    for i, t in enumerate(stamps):
        assert sum(1 for s in stamps if t <= s < t + 1.0) <= 5, i
    assert stamps[-1] - stamps[0] >= 2.0


async def test_rate_limit_under_concurrency():
    limiter = RateLimiter(5)
    stamps = []

    async def call():
        await limiter.wait()
        stamps.append(time.monotonic())
    await asyncio.gather(*[call() for _ in range(11)])
    stamps.sort()
    for t in stamps:
        assert sum(1 for s in stamps if t <= s < t + 1.0) <= 5


