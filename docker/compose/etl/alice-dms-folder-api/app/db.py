"""PostgreSQL access for alice-dms-folder-api (asyncpg, bound parameters only)."""
from __future__ import annotations

import logging
import os

import asyncpg

from .paths import sort_key

logger = logging.getLogger("alice-dms-folder-api.db")

POSTGRES_DSN = os.environ.get("POSTGRES_DSN", "")

_pool: asyncpg.Pool | None = None

# Exactly the public fields (the legacy columns suggested_type and sort_order were dropped in PROJ-182).
COLS = "id, path, description, enabled, created_at::text AS created_at, updated_at::text AS updated_at"


async def init_pool() -> None:
    global _pool
    if not POSTGRES_DSN:
        raise RuntimeError("POSTGRES_DSN is not set")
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


async def list_folders() -> list[dict]:
    rows = await pool().fetch(f"SELECT {COLS} FROM alice.dms_watched_folders")
    out = [dict(r) for r in rows]
    out.sort(key=lambda f: (sort_key(f["path"]), f["id"]))
    return out


async def active_paths(exclude_id: int | None) -> list[str]:
    rows = await pool().fetch(
        "SELECT path FROM alice.dms_watched_folders WHERE enabled AND ($1::int IS NULL OR id <> $1::int)",
        exclude_id,
    )
    return [r["path"] for r in rows]


async def create_folder(path: str, description: str | None) -> dict | None:
    """None if the path already exists (unique violation / concurrent insert)."""
    row = await pool().fetchrow(
        f"INSERT INTO alice.dms_watched_folders (path, description) VALUES ($1, $2) "
        f"ON CONFLICT (path) DO NOTHING RETURNING {COLS}",
        path, description,
    )
    return dict(row) if row else None


async def update_folder(folder_id: int, fields: dict) -> tuple[str, dict | None]:
    """Partial update of path/description/enabled. Returns ('ok', row) | ('not_found', None) | ('exists', None)."""
    sets, args = [], []
    for col in ("path", "description", "enabled"):
        if col in fields:
            args.append(fields[col])
            sets.append(f"{col} = ${len(args)}")
    args.append(folder_id)
    try:
        row = await pool().fetchrow(
            f"UPDATE alice.dms_watched_folders SET {', '.join(sets)} WHERE id = ${len(args)}::int "
            f"RETURNING {COLS}",
            *args,
        )
    except asyncpg.UniqueViolationError:
        return "exists", None
    return ("ok", dict(row)) if row else ("not_found", None)


async def delete_folder(folder_id: int) -> bool:
    return await pool().fetchval(
        "WITH d AS (DELETE FROM alice.dms_watched_folders WHERE id = $1::int RETURNING 1) "
        "SELECT EXISTS(SELECT 1 FROM d)",
        folder_id,
    )
