"""Read-only PostgreSQL access. Every failure or timeout becomes `Unavailable` (AK-44/45)."""
from __future__ import annotations

import asyncio
import logging

import asyncpg

from .errors import Unavailable

logger = logging.getLogger("alice-search-tools.store")


class DbDown(Unavailable):
    pass


class Store:
    def __init__(self, pool, timeout: float = 5.0):
        self.pool = pool
        self.timeout = timeout

    @classmethod
    async def connect(cls, dsn: str, timeout: float = 5.0) -> "Store":
        pool = await asyncpg.create_pool(dsn, min_size=1, max_size=8, command_timeout=timeout,
                                         server_settings={"default_transaction_read_only": "on"})
        return cls(pool, timeout)

    async def close(self) -> None:
        await self.pool.close()

    async def _run(self, method: str, sql: str, *args):
        try:
            return await asyncio.wait_for(getattr(self.pool, method)(sql, *args), self.timeout + 1)
        except (asyncpg.PostgresError, OSError, asyncio.TimeoutError, asyncpg.InterfaceError) as exc:
            logger.warning("PostgreSQL query failed: %s", exc.__class__.__name__)
            raise DbDown("Die Datenbank ist gerade nicht verfügbar.") from exc

    async def fetch(self, sql: str, *args):
        return await self._run("fetch", sql, *args)

    async def fetchrow(self, sql: str, *args):
        return await self._run("fetchrow", sql, *args)

    async def fetchval(self, sql: str, *args):
        return await self._run("fetchval", sql, *args)

    # ---- access ----
    async def archive_role(self, user_id: str) -> str | None:
        """Role of an active user, fresh from alice.users (never from the JWT). Raises DbDown."""
        try:
            return await self.fetchval("SELECT role FROM alice.users WHERE id = $1::uuid AND is_active", user_id)
        except DbDown:
            raise
        except Exception as exc:  # malformed uuid etc.
            if isinstance(exc, (asyncpg.DataError, ValueError)):
                return None
            raise

    async def image_default(self, user_id: str) -> int | None:
        row = await self.fetchval(
            "SELECT preferences->>'bilder_standardanzahl' FROM alice.user_profiles WHERE user_id = $1", user_id)
        try:
            n = int(row) if row is not None else None
        except ValueError:
            return None
        return n if n and 1 <= n <= 100 else None

    # ---- register state ----
    async def source_states(self, ids: list[str]) -> dict[str, dict]:
        """id -> {kind, deleted} for known sources."""
        if not ids:
            return {}
        rows = await self.fetch("SELECT id, kind, deleted FROM alice.sources WHERE id = ANY($1::text[])", ids)
        return {r["id"]: {"kind": r["kind"], "deleted": r["deleted"]} for r in rows}

    async def backlog(self, stage: str, kinds: list[str]) -> int:
        return int(await self.fetchval(
            "SELECT count(*) FROM alice.source_stages st JOIN alice.sources s ON s.id = st.source_id "
            "WHERE st.stage = $1 AND st.state IN ('pending', 'running', 'failed') AND NOT s.deleted "
            "AND s.kind = ANY($2::text[])", stage, kinds) or 0)
