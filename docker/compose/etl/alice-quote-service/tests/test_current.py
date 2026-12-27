import asyncio
from decimal import Decimal

from app.models import Quote
from tests.conftest import ALL, SAP, SIE, US


async def test_all_fields_not_stale(service):  # AK-1
    res = await service.current([SAP, SIE])
    assert [r.isin for r in res] == [SAP, SIE]
    q = res[0].quote
    assert (q.price, q.currency, q.source, q.name) == (Decimal("171.23"), "EUR", "FakeSource", f"Name {SAP}")
    assert q.quoted_at.tzinfo and q.change_abs == Decimal("1.5") and not res[0].stale


async def test_cache_15_minutes(service, provider, clock):  # AK-2
    await service.current([SAP])
    clock.advance(minutes=14)
    await service.current([SAP])
    assert provider.count("current") == 1
    clock.advance(minutes=2)
    await service.current([SAP])
    assert provider.count("current") == 2


async def test_provider_down_returns_last_known_stale(service, provider, clock):  # AK-3
    first = (await service.current([SAP]))[0].quote
    clock.advance(minutes=20)
    provider.mode[SAP] = "down"
    r = (await service.current([SAP]))[0]
    assert r.stale and r.quote.price == first.price and r.quote.quoted_at == first.quoted_at


async def test_stale_survives_restart(provider, store, clock):  # AK-4
    from app.service import QuoteService
    a = QuoteService(provider, store, clock=clock)
    await a.current([SAP])
    clock.advance(minutes=20)
    provider.mode[SAP] = "down"
    b = QuoteService(provider, store, clock=clock)  # new process, same persistent store
    assert (await b.current([SAP]))[0].stale


async def test_down_without_earlier_price(service, provider):  # AK-5
    provider.mode[SAP] = "down"
    r = (await service.current([SAP]))[0]
    assert r.quote is None and r.reason == "provider_unavailable"


async def test_unknown_isin_among_known(service):  # AK-6
    res = await service.current([SAP, ALL, SIE])
    assert [r.reason for r in res] == [None, "unknown_isin", None]
    assert res[0].quote and res[2].quote


async def test_invalid_values_discarded(service, provider, clock):  # AK-7
    for bad in [(None, "EUR"), (Decimal("-1"), "EUR"), (Decimal("0"), "EUR"), (Decimal("5"), None)]:
        provider.prices[SAP] = bad
        r = (await service.current([SAP]))[0]
        assert r.quote is None and r.reason == "no_price"
        service._failed.clear()
    provider.prices[SAP] = (Decimal("171.23"), "EUR")
    await service.current([SAP])
    clock.advance(minutes=20)
    provider.prices[SAP] = (Decimal("0"), "EUR")
    r = (await service.current([SAP]))[0]
    assert r.stale and r.quote.price == Decimal("171.23")


async def test_foreign_currency_unchanged(service):  # AK-8
    q = (await service.current([US]))[0].quote
    assert (q.price, q.currency) == (Decimal("250.1"), "USD")


async def test_404_with_earlier_price_is_stale(service, provider, clock):  # EC-4
    await service.current([SAP])
    clock.advance(minutes=20)
    provider.mode[SAP] = "unknown"
    assert (await service.current([SAP]))[0].stale


async def test_deadline_6s_for_hanging_provider(provider, store, clock):  # AK-16
    from app.service import QuoteService
    svc = QuoteService(provider, store, clock=clock, deadline_seconds=0.3)
    isins = [SAP, SIE, US]
    for i in isins:
        provider.mode[i] = "hang"
    res = await asyncio.wait_for(svc.current(isins), 2)
    assert all(r.quote is None and r.reason == "provider_unavailable" for r in res)


async def test_backoff_after_failure(service, provider):  # AK-17
    provider.mode[SAP] = "down"
    await service.current([SAP])
    await service.current([SAP])
    assert provider.count("current", SAP) == 1
    service._failed[("current", SAP)] = (service._failed[("current", SAP)][0] - 61, "x")
    await service.current([SAP])
    assert provider.count("current", SAP) == 2


async def test_single_flight_and_concurrency_limit(service, provider):  # AK-18
    running = peak = 0
    orig = provider.current

    async def slow(isin):
        nonlocal running, peak
        running += 1
        peak = max(peak, running)
        await asyncio.sleep(0.05)
        running -= 1
        return await orig(isin)
    provider.current = slow
    await asyncio.gather(*(service.current([SAP]) for _ in range(5)))
    assert provider.count("current", SAP) == 1
    # 30 distinct valid ISINs: never more than 10 at once
    isins = [f"XS{n:09d}" for n in range(30)]
    provider.prices.update({i: (Decimal("1"), "EUR") for i in isins})
    peak = 0
    from app.service import QuoteService
    svc = QuoteService(provider, service.store, clock=service._now, deadline_seconds=5)
    await svc.current(isins)
    assert 1 < peak <= 10


async def test_no_price_with_earlier_none(service, provider):
    provider.prices[SAP] = (None, None)
    r = (await service.current([SAP]))[0]
    assert r.reason == "no_price"
