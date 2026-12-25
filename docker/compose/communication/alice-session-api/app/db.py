"""PostgreSQL access for alice-session-api (asyncpg, bound parameters only)."""
from __future__ import annotations

import json
import logging
import os

import asyncpg

logger = logging.getLogger("alice-session-api.db")

POSTGRES_DSN = os.environ.get("POSTGRES_DSN", "")

_pool: asyncpg.Pool | None = None


async def init_pool() -> None:
    global _pool
    if not POSTGRES_DSN:
        raise RuntimeError("POSTGRES_DSN is not set")
    # Small pool: the chat stream of alice-agent must not be starved.
    _pool = await asyncpg.create_pool(dsn=POSTGRES_DSN, min_size=1, max_size=3)


async def close_pool() -> None:
    if _pool is not None:
        await _pool.close()


def pool() -> asyncpg.Pool:
    if _pool is None:
        raise RuntimeError("DB pool not initialised")
    return _pool


async def healthy() -> bool:
    try:
        await pool().fetchval("SELECT 1")
        return True
    except Exception:
        return False


async def list_sessions(user_id: str) -> list[dict]:
    rows = await pool().fetch(
        "SELECT session_id::text AS session_id, title, started_at::text AS started_at, "
        "last_activity::text AS last_activity FROM alice.sessions "
        "WHERE user_id = $1::uuid AND (session_type = 'llm' OR session_type IS NULL) "
        "ORDER BY last_activity DESC",
        user_id,
    )
    return [dict(r) for r in rows]


async def is_owner(session_id: str, user_id: str) -> bool:
    return await pool().fetchval(
        "SELECT EXISTS(SELECT 1 FROM alice.sessions WHERE session_id = $1::uuid AND user_id = $2::uuid)",
        session_id, user_id,
    )


async def get_messages(session_id: str) -> list[dict]:
    # steps: only v = 2 entries, without result_preview (PROJ-135); NULL otherwise
    rows = await pool().fetch(
        "SELECT role, content, timestamp::text AS timestamp, msg_type, "
        "CASE WHEN jsonb_typeof(tool_calls) = 'array' THEN (SELECT jsonb_agg(e - 'result_preview' ORDER BY ord) "
        "FROM jsonb_array_elements(tool_calls) WITH ORDINALITY AS t(e, ord) WHERE e->>'v' = '2') END AS steps "
        "FROM alice.messages WHERE session_id = $1::uuid ORDER BY timestamp ASC",
        session_id,
    )
    out = []
    for r in rows:
        d = dict(r)
        if isinstance(d["steps"], str):
            d["steps"] = json.loads(d["steps"])
        out.append(d)
    return out


async def rename_session(session_id: str, user_id: str, title: str) -> bool:
    """Set the title; last_activity stays untouched (PROJ-138)."""
    return await pool().fetchval(
        "WITH upd AS (UPDATE alice.sessions SET title = $1 WHERE session_id = $2::uuid AND user_id = $3::uuid "
        "RETURNING 1) SELECT EXISTS(SELECT 1 FROM upd)",
        title, session_id, user_id,
    )


async def delete_session(session_id: str, user_id: str) -> bool:
    return await pool().fetchval(
        "WITH del AS (DELETE FROM alice.sessions WHERE session_id = $1::uuid AND user_id = $2::uuid RETURNING 1) "
        "SELECT EXISTS(SELECT 1 FROM del)",
        session_id, user_id,
    )


async def delete_expired_ha_only() -> int:
    return await pool().fetchval(
        "WITH d AS (DELETE FROM alice.sessions WHERE session_type = 'ha_only' AND expires_at IS NOT NULL "
        "AND expires_at < NOW() RETURNING 1) SELECT COUNT(*) FROM d"
    )
