"""Read-only access to the finance data (PROJ-174): one consistent snapshot per request."""
from __future__ import annotations

import asyncio
import os
from dataclasses import dataclass, field

import asyncpg

_pool: asyncpg.Pool | None = None
_lock = asyncio.Lock()

TX_SQL = """
SELECT t.*,
       COALESCE((SELECT SUM(f.amount) FROM alice.fin_fees f WHERE f.transaction_id = t.id), 0)  AS fees_total,
       COALESCE((SELECT SUM(x.amount) FROM alice.fin_taxes x WHERE x.transaction_id = t.id), 0) AS taxes_total
  FROM alice.fin_transactions t
 WHERE ($1::bigint IS NULL OR t.depot_id = $1)
   AND ($2::text IS NULL OR t.isin = $2)
 ORDER BY t.depot_id, t.isin, t.trade_date, t.id
"""


@dataclass
class Snapshot:
    depots: list[asyncpg.Record] = field(default_factory=list)
    instruments: dict[str, asyncpg.Record] = field(default_factory=dict)
    transactions: list[asyncpg.Record] = field(default_factory=list)
    fees: dict[int, list[asyncpg.Record]] = field(default_factory=dict)
    taxes: dict[int, list[asyncpg.Record]] = field(default_factory=dict)


async def get_pool() -> asyncpg.Pool:
    global _pool
    async with _lock:
        if _pool is None:
            _pool = await asyncpg.create_pool(
                os.environ.get("POSTGRES_DSN", ""), min_size=1, max_size=5, timeout=5, command_timeout=10,
                server_settings={"default_transaction_read_only": "on"})
        return _pool


async def close_pool() -> None:
    global _pool
    if _pool is not None:
        await _pool.close()
        _pool = None


async def load(depot_id: int | None = None, isin: str | None = None, details: bool = False) -> Snapshot:
    """Depots, instruments and transactions of the scope (bound parameters only)."""
    pool = await get_pool()
    async with pool.acquire() as con:
        async with con.transaction(isolation="repeatable_read", readonly=True):
            snap = Snapshot()
            snap.depots = await con.fetch(
                "SELECT id, bank, depot_number, account_holder FROM alice.fin_depots "
                "WHERE ($1::bigint IS NULL OR id = $1) ORDER BY id LIMIT 1000", depot_id)
            snap.instruments = {r["isin"]: r for r in await con.fetch(
                "SELECT isin, wkn, name FROM alice.fin_instruments WHERE ($1::text IS NULL OR isin = $1)", isin)}
            snap.transactions = await con.fetch(TX_SQL, depot_id, isin)
            if details:
                ids = [r["id"] for r in snap.transactions]
                for r in await con.fetch("SELECT transaction_id, position, fee_type, amount, currency "
                                         "FROM alice.fin_fees WHERE transaction_id = ANY($1::bigint[]) "
                                         "ORDER BY transaction_id, position", ids):
                    snap.fees.setdefault(r["transaction_id"], []).append(r)
                for r in await con.fetch("SELECT transaction_id, position, tax_type, rate, amount, currency "
                                         "FROM alice.fin_taxes WHERE transaction_id = ANY($1::bigint[]) "
                                         "ORDER BY transaction_id, position", ids):
                    snap.taxes.setdefault(r["transaction_id"], []).append(r)
            return snap
