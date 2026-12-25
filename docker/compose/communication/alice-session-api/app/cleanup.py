"""Nightly cleanup of expired ha_only sessions (replaces n8n alice-session-cleanup).

Runs once a day at SESSION_CLEANUP_TIME (local time of SESSION_CLEANUP_TZ).
A missed run is not caught up at startup; the next scheduled run deletes
everything that has expired by then.
"""
from __future__ import annotations

import asyncio
import logging
import os
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from . import db

logger = logging.getLogger("alice-session-api.cleanup")

CLEANUP_TIME = os.environ.get("SESSION_CLEANUP_TIME", "03:00")
CLEANUP_TZ = os.environ.get("SESSION_CLEANUP_TZ", "Europe/Berlin")

# Wake-up heartbeat for /health (monotonic seconds); the loop wakes at least every minute.
last_beat: float = 0.0


def parse_time(value: str) -> tuple[int, int]:
    hh, mm = value.strip().split(":")
    h, m = int(hh), int(mm)
    if not (0 <= h < 24 and 0 <= m < 60):
        raise ValueError(value)
    return h, m


def next_run(now: datetime, hour: int, minute: int) -> datetime:
    """Next occurrence of hour:minute strictly after `now` (timezone-aware)."""
    candidate = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if candidate <= now:
        candidate = (now + timedelta(days=1)).replace(hour=hour, minute=minute, second=0, microsecond=0)
    return candidate


async def run_once() -> int | None:
    try:
        n = await db.delete_expired_ha_only()
    except Exception as exc:  # DB down etc.: logged, the next scheduled run catches up
        logger.error("Session cleanup failed: %s", exc)
        return None
    logger.info("Session cleanup: deleted %s expired ha_only sessions", n)
    return n


async def loop() -> None:
    global last_beat
    try:
        hour, minute = parse_time(CLEANUP_TIME)
    except ValueError:
        logger.error("Invalid SESSION_CLEANUP_TIME %r, using 03:00", CLEANUP_TIME)
        hour, minute = 3, 0
    try:
        tz = ZoneInfo(CLEANUP_TZ)
    except Exception:
        logger.error("Invalid SESSION_CLEANUP_TZ %r, using Europe/Berlin", CLEANUP_TZ)
        tz = ZoneInfo("Europe/Berlin")
    target = next_run(datetime.now(tz), hour, minute)
    logger.info("Next session cleanup at %s", target.isoformat())
    while True:
        last_beat = time.monotonic()
        now = datetime.now(tz)
        if now >= target:
            await run_once()
            target = next_run(datetime.now(tz), hour, minute)
            logger.info("Next session cleanup at %s", target.isoformat())
            continue
        await asyncio.sleep(min(60.0, (target - now).total_seconds()))
