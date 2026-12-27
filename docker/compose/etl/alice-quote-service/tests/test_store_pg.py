"""PgStore against a throwaway PostgreSQL (TEST_POSTGRES_DSN), plus EC-2 without database."""
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest

from app.models import CloseRecord, Quote
from app.service import QuoteService
from app.store import PgStore
from tests.conftest import DSN, SAP, FakeProvider

NOW = datetime(2026, 12, 27, 12, tzinfo=timezone.utc)


@pytest.mark.skipif(not DSN, reason="TEST_POSTGRES_DSN not set")
async def test_roundtrip():
    store = PgStore(DSN)
    try:
        q = Quote(SAP, Decimal("171.23"), "EUR", NOW, Decimal("1.5"), None, "SAP", "X", NOW)
        await store.put_current(q)
        await store.put_current(Quote(SAP, Decimal("172.00"), "EUR", NOW, None, None, None, "X", NOW))
        got = await store.get_current(SAP)
        assert got.price == Decimal("172.00") and got.name is None
        rec = CloseRecord(SAP, date(2025, 12, 31), "price", Decimal("11.5"), "EUR", date(2025, 12, 30), "X", NOW)
        none = CloseRecord(SAP, date(2024, 12, 31), "no_price", source="X", checked_at=NOW)
        await store.put_closes([rec, none])
        res = await store.get_closes(SAP, [date(2025, 12, 31), date(2024, 12, 31), date(2023, 12, 31)])
        assert res[date(2025, 12, 31)].price == Decimal("11.5") and res[date(2024, 12, 31)].status == "no_price"
        assert date(2023, 12, 31) not in res
    finally:
        await store.close()


async def test_database_down_no_error(clock):  # EC-2
    provider = FakeProvider()
    provider.prices[SAP] = (Decimal("1"), "EUR")
    svc = QuoteService(provider, PgStore("postgresql://x:y@127.0.0.1:1/none"), clock=clock)
    assert (await svc.current([SAP]))[0].quote.price == Decimal(1)
    provider.mode[SAP] = "down"
    svc._failed.clear()
    clock.advance(hours=1)
    assert (await svc.current([SAP]))[0].reason == "provider_unavailable"
