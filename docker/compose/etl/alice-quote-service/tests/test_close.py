import asyncio
from datetime import date
from decimal import Decimal

from app.service import QuoteService
from tests.conftest import ALL, SAP, SIE, series

D = date.fromisoformat


async def test_close_on_day(service, provider):  # AK-9
    provider.series_data[SAP] = series(("2025-12-30", "10"), ("2025-12-31", "11.5"))
    r = (await service.close([SAP], [D("2025-12-31")]))[0]
    assert (r.record.price, r.record.price_date, r.record.currency) == (Decimal("11.5"), D("2025-12-31"), "EUR")


async def test_close_falls_back_up_to_10_days_never_after(service, provider):  # AK-10
    provider.series_data[SAP] = series(("2025-12-21", "9"), ("2026-01-02", "99"))
    r = (await service.close([SAP], [D("2025-12-31")]))[0]
    assert r.record.price == Decimal("9") and r.record.price_date == D("2025-12-21")  # exactly 10 days


async def test_close_older_than_10_days_or_series_starts_later(service, provider):  # AK-11
    provider.series_data[SAP] = series(("2025-12-20", "9"))
    provider.series_data[SIE] = series(("2026-03-01", "9"))
    res = await service.close([SAP, SIE], [D("2025-12-31")])
    assert [r.reason for r in res] == ["no_price", "no_price"]


async def test_close_persistent_after_restart(provider, store, clock):  # AK-12
    provider.series_data[SAP] = series(("2025-12-31", "11.5"))
    await QuoteService(provider, store, clock=clock).close([SAP], [D("2025-12-31")])
    clock.advance(days=300)
    provider.mode[SAP] = "down"
    r = (await QuoteService(provider, store, clock=clock).close([SAP], [D("2025-12-31")]))[0]
    assert r.record.price == Decimal("11.5") and provider.count("series") == 1


async def test_series_fetched_once_for_many_dates(service, provider):  # AK-13
    provider.series_data[SAP] = series(("2023-12-29", "1"), ("2024-12-30", "2"), ("2025-12-30", "3"))
    res = await service.close([SAP], [D("2023-12-31"), D("2024-12-31"), D("2025-12-31")])
    assert [r.record.price for r in res] == [Decimal(1), Decimal(2), Decimal(3)]
    assert provider.count("series") == 1


async def test_negative_results_remembered_24h(service, provider, clock):  # AK-14
    provider.series_data[SAP] = series(("2020-01-01", "1"))
    await service.close([SAP, ALL], [D("2025-12-31")])
    clock.advance(hours=23)
    await service.close([SAP, ALL], [D("2025-12-31")])
    assert provider.count("series") == 2  # one per ISIN, nothing on the second run
    clock.advance(hours=2)
    await service.close([SAP], [D("2025-12-31")])
    assert provider.count("series") == 3


async def test_provider_unavailable_not_remembered_but_waits_60s(service, provider):  # AK-17
    provider.mode[SAP] = "down"
    r = (await service.close([SAP], [D("2025-12-31")]))[0]
    assert r.reason == "provider_unavailable"
    await service.close([SAP], [D("2025-12-31")])
    assert provider.count("series") == 1
    provider.mode.pop(SAP)
    provider.series_data[SAP] = series(("2025-12-31", "5"))
    service._failed.clear()
    assert (await service.close([SAP], [D("2025-12-31")]))[0].record.price == Decimal(5)


async def test_currency_unknown_is_no_price(service, provider):  # AK-15
    provider.series_data[SAP] = series(("2025-12-31", "5"), currency=None)
    assert (await service.close([SAP], [D("2025-12-31")]))[0].reason == "no_price"


async def test_foreign_currency_close(service, provider):
    provider.series_data[SAP] = series(("2025-12-31", "5"), currency="USD")
    assert (await service.close([SAP], [D("2025-12-31")]))[0].record.currency == "USD"


async def test_unknown_isin(service):
    assert (await service.close([SAP], [D("2025-12-31")]))[0].reason == "unknown_isin"


async def test_close_deadline(provider, store, clock):  # AK-16
    async def hang(isin):
        await asyncio.sleep(60)
    provider.series = hang
    svc = QuoteService(provider, store, clock=clock, deadline_seconds=0.2)
    res = await asyncio.wait_for(svc.close([SAP, SIE], [D("2025-12-31")]), 2)
    assert all(r.reason == "provider_unavailable" for r in res)
