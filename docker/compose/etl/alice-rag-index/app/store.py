"""Own state in PostgreSQL (section 24 of init-schema.sql): first start of the stage (backlog boundary)."""
from __future__ import annotations

import asyncio
from datetime import datetime

import asyncpg

UNAVAILABLE = (OSError, asyncio.TimeoutError, asyncpg.PostgresConnectionError, asyncpg.InterfaceError,
               asyncpg.CannotConnectNowError, asyncpg.TooManyConnectionsError)


class Store:
    def __init__(self, dsn: str, pool=None):
        self.dsn = dsn
        self.pool = pool

    async def connect(self):
        if self.pool is None:
            self.pool = await asyncpg.create_pool(dsn=self.dsn, min_size=0, max_size=2, command_timeout=30)
        return self.pool

    async def close(self) -> None:
        if self.pool is not None:
            await self.pool.close()

    async def first_start(self) -> datetime:
        """Set once at the very first start: work that became due before it is the backlog (AK-38)."""
        pool = await self.connect()
        async with pool.acquire() as con:
            await con.execute("INSERT INTO alice.rag_state (id) VALUES (1) ON CONFLICT DO NOTHING")
            return await con.fetchval("SELECT first_start FROM alice.rag_state WHERE id = 1")
