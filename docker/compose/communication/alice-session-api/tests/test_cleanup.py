from datetime import datetime
from zoneinfo import ZoneInfo

from app import cleanup

TZ = ZoneInfo("Europe/Berlin")


def test_next_run_later_today():
    assert cleanup.next_run(datetime(2026, 12, 24, 1, 0, tzinfo=TZ), 3, 0) == datetime(2026, 12, 24, 3, 0, tzinfo=TZ)


def test_next_run_tomorrow_when_passed():
    assert cleanup.next_run(datetime(2026, 12, 24, 3, 0, tzinfo=TZ), 3, 0) == datetime(2026, 12, 25, 3, 0, tzinfo=TZ)


def test_parse_time():
    assert cleanup.parse_time("04:30") == (4, 30)
    for bad in ("25:00", "x", "3"):
        try:
            cleanup.parse_time(bad)
        except ValueError:
            continue
        raise AssertionError(bad)


async def test_run_once_logs_count_and_survives_db_error(monkeypatch, caplog):
    async def ok():
        return 0

    monkeypatch.setattr(cleanup.db, "delete_expired_ha_only", ok)
    with caplog.at_level("INFO"):
        assert await cleanup.run_once() == 0
    assert "deleted 0 expired" in caplog.text

    async def boom():
        raise OSError("db down")

    monkeypatch.setattr(cleanup.db, "delete_expired_ha_only", boom)
    assert await cleanup.run_once() is None
