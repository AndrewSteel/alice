"""Persistent storage of prices. PgStore swallows database errors (EC-2): a missing
database never causes an error response, stored values just count as absent."""
from __future__ import annotations

import logging
import time
from datetime import date

import asyncpg

from .models import CloseRecord, Quote

logger = logging.getLogger("alice-quote-service.store")

_QC = "isin, price, currency, quoted_at, change_abs, change_pct, name, source, fetched_at"


class MemoryStore:
    def __init__(self):
        self.current: dict[str, Quote] = {}
        self.close: dict[tuple[str, date], CloseRecord] = {}

    async def get_current(self, isin):
        return self.current.get(isin)

    async def put_current(self, q: Quote):
        self.current[q.isin] = q

    async def get_closes(self, isin, dates):
        return {d: self.close[(isin, d)] for d in dates if (isin, d) in self.close}

    async def put_closes(self, records):
        for r in records:
            self.close[(r.isin, r.quote_date)] = r


class PgStore:
    RETRY_SECONDS = 10

    def __init__(self, dsn: str):
        self._dsn = dsn
        self._pool: asyncpg.Pool | None = None
        self._failed_at = 0.0

    async def _get_pool(self):
        if self._pool is not None:
            return self._pool
        if not self._dsn or time.monotonic() - self._failed_at < self.RETRY_SECONDS:
            return None
        try:
            self._pool = await asyncpg.create_pool(dsn=self._dsn, min_size=1, max_size=5, timeout=2)
        except Exception as exc:  # noqa: BLE001 - database may be anything but available
            self._failed_at = time.monotonic()
            logger.warning("database unavailable: %s", type(exc).__name__)
        return self._pool

    async def close(self):
        if self._pool is not None:
            await self._pool.close()

    async def _run(self, fn, default):
        pool = await self._get_pool()
        if pool is None:
            return default
        try:
            return await fn(pool)
        except Exception as exc:  # noqa: BLE001
            logger.warning("database error: %s", type(exc).__name__)
            return default

    async def get_current(self, isin):
        async def fn(pool):
            row = await pool.fetchrow(f"SELECT {_QC} FROM alice.quote_current WHERE isin = $1", isin)
            return Quote(**dict(row)) if row else None
        return await self._run(fn, None)

    async def put_current(self, q: Quote):
        async def fn(pool):
            await pool.execute(
                f"INSERT INTO alice.quote_current ({_QC}) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9) "
                "ON CONFLICT (isin) DO UPDATE SET price=EXCLUDED.price, currency=EXCLUDED.currency, "
                "quoted_at=EXCLUDED.quoted_at, change_abs=EXCLUDED.change_abs, change_pct=EXCLUDED.change_pct, "
                "name=EXCLUDED.name, source=EXCLUDED.source, fetched_at=EXCLUDED.fetched_at",
                q.isin, q.price, q.currency, q.quoted_at, q.change_abs, q.change_pct, q.name, q.source, q.fetched_at)
        await self._run(fn, None)

    async def get_closes(self, isin, dates):
        async def fn(pool):
            rows = await pool.fetch(
                "SELECT isin, quote_date, status, price, currency, price_date, source, checked_at "
                "FROM alice.quote_close WHERE isin = $1 AND quote_date = ANY($2::date[])", isin, list(dates))
            return {r["quote_date"]: CloseRecord(**dict(r)) for r in rows}
        return await self._run(fn, {})

    async def put_closes(self, records):
        async def fn(pool):
            await pool.executemany(
                "INSERT INTO alice.quote_close (isin, quote_date, status, price, currency, price_date, source, checked_at) "
                "VALUES ($1,$2,$3,$4,$5,$6,$7,$8) ON CONFLICT (isin, quote_date) DO UPDATE SET "
                "status=EXCLUDED.status, price=EXCLUDED.price, currency=EXCLUDED.currency, "
                "price_date=EXCLUDED.price_date, source=EXCLUDED.source, checked_at=EXCLUDED.checked_at",
                [(r.isin, r.quote_date, r.status, r.price, r.currency, r.price_date, r.source, r.checked_at)
                 for r in records])
        await self._run(fn, None)
