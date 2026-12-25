"""PostgreSQL access for alice-mailbox-api (asyncpg, bound parameters only). No schema changes (PROJ-140)."""
from __future__ import annotations

import datetime as dt
import logging
import os
import uuid

import asyncpg

logger = logging.getLogger("alice-mailbox-api.db")

POSTGRES_DSN = os.environ.get("POSTGRES_DSN", "")

_pool: asyncpg.Pool | None = None

# The password column is never selected for responses.
PUBLIC_SELECT = (
    "SELECT m.id::text AS id, m.display_name, m.imap_host, m.imap_port, m.imap_username, m.ssl_enabled, "
    "m.sync_interval, m.start_date::text AS start_date, COALESCE(u.display_name, u.username) AS owner_name, "
    "m.status, m.last_error, m.mails_indexed, m.last_synced_at, m.created_at "
    "FROM alice.imap_mailboxes m LEFT JOIN alice.users u ON u.id = m.owner_id"
)
# Identity of a mailbox: host + user name, case and surrounding blanks ignored.
_DUPLICATE = ("SELECT 1 FROM alice.imap_mailboxes WHERE lower(btrim(imap_host)) = lower(btrim($1)) "
              "AND lower(btrim(imap_username)) = lower(btrim($2)) AND ($3::uuid IS NULL OR id <> $3::uuid) LIMIT 1")
# Serialises the duplicate check + write of concurrent creates / identity changes (EC-4). Transaction scoped.
_LOCK = "SELECT pg_advisory_xact_lock(hashtext('alice-mailbox-api:identity'))"

UPDATABLE = ("display_name", "imap_host", "imap_port", "imap_username", "ssl_enabled", "sync_interval", "start_date")


class Duplicate(Exception):
    pass


class NotFound(Exception):
    pass


async def init_pool() -> None:
    global _pool
    if not POSTGRES_DSN:
        raise RuntimeError("POSTGRES_DSN is not set")
    # Small pool: no connection is held while an IMAP test runs.
    _pool = await asyncpg.create_pool(dsn=POSTGRES_DSN, min_size=1, max_size=4)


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


def _public(row) -> dict:
    d = dict(row)
    for k in ("last_synced_at", "created_at"):
        d[k] = d[k].isoformat() if d[k] is not None else None
    return d


async def list_mailboxes() -> list[dict]:
    rows = await pool().fetch(PUBLIC_SELECT + " ORDER BY m.created_at DESC, m.id LIMIT 1000")
    return [_public(r) for r in rows]


async def get_mailbox(mailbox_id: str) -> dict | None:
    """Row incl. the encrypted password; for internal use only (never returned)."""
    row = await pool().fetchrow(
        "SELECT id::text AS id, display_name, sync_interval, imap_host, imap_port, imap_username, ssl_enabled, start_date::text AS start_date, "
        "password_enc FROM alice.imap_mailboxes WHERE id = $1::uuid", mailbox_id)
    return dict(row) if row else None


async def exists_duplicate(host: str, username: str, exclude_id: str | None) -> bool:
    return await pool().fetchval(_DUPLICATE, host, username, exclude_id) is not None


async def public_mailbox(con, mailbox_id: str) -> dict:
    return _public(await con.fetchrow(PUBLIC_SELECT + " WHERE m.id = $1::uuid", mailbox_id))


async def insert_mailbox(owner_id: str, f: dict, password_enc: str) -> dict:
    new_id = str(uuid.uuid4())
    async with pool().acquire() as con:
        async with con.transaction():
            await con.execute(_LOCK)
            if await con.fetchval(_DUPLICATE, f["imap_host"], f["imap_username"], None) is not None:
                raise Duplicate()
            await con.execute(
                "INSERT INTO alice.imap_mailboxes (id, owner_id, display_name, imap_host, imap_port, imap_username, "
                "password_enc, ssl_enabled, sync_interval, start_date, status, next_sync_at) "
                "VALUES ($1::uuid, $2::uuid, $3, $4, $5, $6, $7, $8, $9, $10, 'active', NOW())",
                new_id, owner_id, f["display_name"], f["imap_host"], f["imap_port"], f["imap_username"],
                password_enc, f["ssl_enabled"], f["sync_interval"], f["start_date"])
            return await public_mailbox(con, new_id)


async def update_mailbox(mailbox_id: str, f: dict, password_enc: str | None, creds_changed: bool,
                         due_now: bool) -> dict:
    """Write only the given fields. creds_changed: status active, last_error cleared (the test succeeded).
    due_now: next_sync_at = now. A mailbox deleted in the meantime raises NotFound (EC-5)."""
    sets, args = [], []

    def add(col: str, value, cast: str = "") -> None:
        args.append(value)
        sets.append(f"{col} = ${len(args)}{cast}")

    for col in UPDATABLE:
        if col in f:
            add(col, f[col])
    if password_enc is not None:
        add("password_enc", password_enc)
    if creds_changed:
        sets += ["status = 'active'", "last_error = NULL"]
    if due_now:
        sets.append("next_sync_at = NOW()")
    args.append(mailbox_id)
    async with pool().acquire() as con:
        async with con.transaction():
            await con.execute(_LOCK)
            cur = await con.fetchrow("SELECT imap_host, imap_username FROM alice.imap_mailboxes "
                                     "WHERE id = $1::uuid FOR UPDATE", mailbox_id)
            if cur is None:
                raise NotFound()
            host, user = f.get("imap_host", cur["imap_host"]), f.get("imap_username", cur["imap_username"])
            if (("imap_host" in f or "imap_username" in f) and await con.fetchval(_DUPLICATE, host, user, mailbox_id)
                    is not None):
                raise Duplicate()
            if sets:
                await con.execute(f"UPDATE alice.imap_mailboxes SET {', '.join(sets)} WHERE id = ${len(args)}::uuid",
                                  *args)
            return await public_mailbox(con, mailbox_id)


async def delete_mailbox(mailbox_id: str) -> bool:
    """Only the mailbox row (AK-20); the nightly run of alice-mail-import does the rest."""
    return await pool().fetchval(
        "WITH d AS (DELETE FROM alice.imap_mailboxes WHERE id = $1::uuid RETURNING 1) SELECT EXISTS(SELECT 1 FROM d)",
        mailbox_id)
