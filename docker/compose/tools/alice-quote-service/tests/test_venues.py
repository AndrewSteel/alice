"""Fallback to other trading venues for closing prices (AK-28 to AK-34, EC-7 to EC-9)."""
import asyncio
import logging
from datetime import date
from decimal import Decimal

import pytest

from app.service import QuoteService
from tests.conftest import SAP, VenueProvider, series, venue

D = date.fromisoformat
DAY = D("2025-12-31")


@pytest.fixture
def vp():
    p = VenueProvider()
    p.venue_list[SAP] = [venue("1", default=True), venue("2"), venue("3"), venue("9", "USD")]
    p.series_data[SAP] = series(("2025-10-29", "10"))  # default venue: gap over the year end
    return p


@pytest.fixture
def svc(vp, store, clock):
    return QuoteService(vp, store, clock=clock, deadline_seconds=0.5)


async def test_fallback_when_default_has_no_price(svc, vp, caplog):  # AK-28
    vp.venue_data[(SAP, "2")] = series(("2025-12-30", "11"))
    with caplog.at_level(logging.INFO):
        r = (await svc.close([SAP], [DAY]))[0]
    assert (r.record.price, r.record.price_date, r.record.currency) == (Decimal("11"), D("2025-12-30"), "EUR")
    assert any(SAP in m and "2025-12-31" in m and "V2" in m for m in caplog.messages)
    vp.mode[SAP] = "down"  # stored permanently
    assert (await svc.close([SAP], [DAY]))[0].record.price == Decimal("11")


async def test_default_venue_has_priority_even_if_older(svc, vp):  # AK-29
    vp.series_data[SAP] = series(("2025-12-24", "10"))
    vp.venue_data[(SAP, "2")] = series(("2025-12-30", "11"))
    assert (await svc.close([SAP], [DAY]))[0].record.price == Decimal("10")
    assert vp.count("venues") == 0 and len(vp.calls) == 1


async def test_youngest_day_then_provider_order(svc, vp):  # AK-30
    vp.venue_data[(SAP, "2")] = series(("2025-12-29", "11"))
    vp.venue_data[(SAP, "3")] = series(("2025-12-30", "12"))
    assert (await svc.close([SAP], [DAY]))[0].record.price == Decimal("12")
    vp.venue_data[(SAP, "2")] = series(("2025-12-30", "13"))
    r = (await svc.close([SAP], [D("2025-12-31"), D("2025-12-30")]))
    assert r[1].record.price == Decimal("13")  # new date 2025-12-30 (default has none): tie -> venue 2
    assert ("series", SAP, "9.x") not in vp.calls


async def test_other_currency_never_used(svc, vp):  # AK-31
    vp.venue_list[SAP] = [venue("1", default=True), venue("9", "USD")]
    vp.venue_data[(SAP, "9")] = series(("2025-12-30", "11"), currency="USD")
    assert (await svc.close([SAP], [DAY]))[0].reason == "no_price"
    assert ("series", SAP, "9") not in vp.calls


async def test_each_date_decided_separately_and_series_once(svc, vp):  # AK-32, AK-13
    vp.series_data[SAP] = series(("2024-12-30", "5"))
    vp.venue_data[(SAP, "2")] = series(("2024-12-30", "99"), ("2025-12-30", "11"))
    res = await svc.close([SAP], [D("2024-12-31"), DAY])
    assert [r.record.price for r in res] == [Decimal("5"), Decimal("11")]
    assert vp.calls.count(("series", SAP, "2")) == 1


async def test_failing_venue_skipped_when_other_has_price(svc, vp):  # AK-33
    vp.venue_down = {"2"}
    vp.venue_data[(SAP, "3")] = series(("2025-12-30", "12"))
    assert (await svc.close([SAP], [DAY]))[0].record.price == Decimal("12")


async def test_failing_venue_without_price_is_unavailable_not_remembered(svc, vp, store, clock):  # AK-33
    vp.venue_down = {"2"}
    vp.venue_data[(SAP, "3")] = series(("2020-01-01", "1"))
    assert (await svc.close([SAP], [DAY]))[0].reason == "provider_unavailable"
    assert await store.get_closes(SAP, [DAY]) == {}
    vp.venue_down = set()
    vp.venue_data[(SAP, "2")] = series(("2025-12-30", "11"))
    svc._failed.clear()
    assert (await svc.close([SAP], [DAY]))[0].record.price == Decimal("11")


async def test_venue_list_failure_and_empty(svc, vp):  # EC-8
    vp.venues_down = True
    assert (await svc.close([SAP], [DAY]))[0].reason == "provider_unavailable"
    vp.venues_down = False
    vp.venue_list[SAP] = []
    svc._failed.clear()
    assert (await svc.close([SAP], [DAY]))[0].reason == "no_price"


async def test_slow_fallback_completes_for_next_request(vp, store, clock):  # EC-7
    vp.venue_data[(SAP, "2")] = series(("2025-12-30", "11"))
    orig = vp.venues

    async def slow(isin):
        await asyncio.sleep(0.4)
        return await orig(isin)
    vp.venues = slow
    svc = QuoteService(vp, store, clock=clock, deadline_seconds=0.1)
    assert (await svc.close([SAP], [DAY]))[0].reason == "provider_unavailable"
    await asyncio.sleep(0.6)
    vp.mode[SAP] = "down"
    assert (await svc.close([SAP], [DAY]))[0].record.price == Decimal("11")


async def test_old_no_price_renewed_after_24h(svc, vp, clock):  # EC-9
    vp.venue_list[SAP] = []
    assert (await svc.close([SAP], [DAY]))[0].reason == "no_price"
    vp.venue_list[SAP] = [venue("1", default=True), venue("2")]
    vp.venue_data[(SAP, "2")] = series(("2025-12-30", "11"))
    assert (await svc.close([SAP], [DAY]))[0].reason == "no_price"
    clock.advance(hours=25)
    assert (await svc.close([SAP], [DAY]))[0].record.price == Decimal("11")


async def test_single_series_provider_unchanged(service, provider):  # AK-34
    provider.series_data[SAP] = series(("2025-12-20", "9"))
    assert (await service.close([SAP], [DAY]))[0].reason == "no_price"
    assert provider.count("series") == 1
    provider.series_data[SAP] = series(("2025-12-24", "9"))
    assert (await QuoteService(provider, service.store, clock=service._now).close([SAP], [D("2025-12-30")]))[0].record.price == Decimal("9")
