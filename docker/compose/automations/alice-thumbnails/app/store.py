"""Own state in PostgreSQL (section 23 of init-schema.sql): first start of the stage (backlog boundary)."""
from __future__ import annotations

from datetime import datetime


class Store:
    def __init__(self, pool):
        self.pool = pool

    async def first_start(self) -> datetime:
        """Set once at the very first start: sources registered before it are the backlog (AK-22)."""
        async with self.pool.acquire() as con:
            await con.execute("INSERT INTO alice.thumbnail_state (id) VALUES (1) ON CONFLICT DO NOTHING")
            return await con.fetchval("SELECT first_start FROM alice.thumbnail_state WHERE id = 1")
