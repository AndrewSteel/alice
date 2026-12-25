"""Against a real PostgreSQL with the production schema (TEST_POSTGRES_DSN)."""
import json
import time
import uuid
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from httpx import ASGITransport, AsyncClient

from tests.conftest import PRIVATE, USER_A, USER_B


def hdr(uid=USER_A):
    return {"Authorization": "Bearer " + jwt.encode({"sub": uid, "exp": int(time.time()) + 600}, PRIVATE, "RS256")}


@pytest.fixture
async def client(pool):
    from app.main import app

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        yield c


async def mk_session(pool, uid, stype="llm", title=None, last=None, expires=None):
    sid = str(uuid.uuid4())
    await pool.execute(
        "INSERT INTO alice.sessions (session_id, user_id, session_type, title, last_activity, expires_at) "
        "VALUES ($1::uuid, $2::uuid, $3, $4, COALESCE($5, NOW()), $6)",
        sid, uid, stype, title, last, expires)
    return sid


async def test_list_filters_and_sorts(pool, client):
    now = datetime.now(timezone.utc)
    old = await mk_session(pool, USER_A, "llm", "old", now - timedelta(hours=2))
    new = await mk_session(pool, USER_A, "llm", "new", now)
    await mk_session(pool, USER_A, "ha_only")
    await mk_session(pool, USER_B, "llm")
    r = await client.get("/sessions", headers=hdr())
    assert r.status_code == 200
    s = r.json()["sessions"]
    assert [x["session_id"] for x in s] == [new, old]
    assert set(s[0]) == {"session_id", "title", "started_at", "last_activity"}
    assert (await client.get("/sessions", headers=hdr("c0000000-0000-0000-0000-0000000000ff"))).json() == {"sessions": []}


async def test_messages_steps_and_ownership(pool, client):
    sid = await mk_session(pool, USER_A, "ha_only")
    calls = [{"v": "2", "tool": "a", "result_preview": "x"}, {"tool": "legacy"}, {"v": "2", "tool": "b"}]
    await pool.execute("INSERT INTO alice.messages (session_id, user_id, role, content, timestamp, tool_calls) "
                       "VALUES ($1::uuid, 'c0000000-0000-0000-0000-00000000000a'::uuid, 'assistant','hi',NOW(),$2::jsonb)", sid, json.dumps(calls))
    await pool.execute("INSERT INTO alice.messages (session_id, user_id, role, content, timestamp, tool_calls) "
                       "VALUES ($1::uuid, 'c0000000-0000-0000-0000-00000000000a'::uuid, 'user','q',NOW() - interval '1 minute',$2::jsonb)", sid, json.dumps({"a": 1}))
    r = await client.get("/sessions/messages", params={"session_id": sid}, headers=hdr())
    assert r.status_code == 200
    m = r.json()["messages"]
    assert [x["role"] for x in m] == ["user", "assistant"]
    assert m[0]["steps"] is None
    assert m[1]["steps"] == [{"v": "2", "tool": "a"}, {"v": "2", "tool": "b"}]
    assert (await client.get("/sessions/messages", params={"session_id": sid}, headers=hdr(USER_B))).status_code == 403
    assert (await client.get("/sessions/messages", params={"session_id": str(uuid.uuid4())}, headers=hdr())).status_code == 403


async def test_rename_keeps_last_activity(pool, client):
    old = datetime.now(timezone.utc) - timedelta(days=1)
    sid = await mk_session(pool, USER_A, "llm", "t", old)
    r = await client.patch("/sessions", json={"session_id": sid, "title": "Neu"}, headers=hdr())
    assert r.status_code == 200 and r.json() == {"ok": True}
    row = await pool.fetchrow("SELECT title, last_activity FROM alice.sessions WHERE session_id=$1::uuid", sid)
    assert row["title"] == "Neu" and abs((row["last_activity"] - old).total_seconds()) < 1
    evil = "'; DROP TABLE alice.sessions; --"
    await client.patch("/sessions", json={"session_id": sid, "title": evil + "y" * 300}, headers=hdr())
    assert await pool.fetchval("SELECT title FROM alice.sessions WHERE session_id=$1::uuid", sid) == (evil + "y" * 300)[:255]
    assert (await client.patch("/sessions", json={"session_id": sid, "title": "x"}, headers=hdr(USER_B))).status_code == 403
    assert await pool.fetchval("SELECT title FROM alice.sessions WHERE session_id=$1::uuid", sid) != "x"


async def test_delete_cascades(pool, client):
    sid = await mk_session(pool, USER_A)
    await pool.execute("INSERT INTO alice.messages (session_id, user_id, role, content, timestamp) "
                       "VALUES ($1::uuid, 'c0000000-0000-0000-0000-00000000000a'::uuid, 'user','q',NOW())", sid)
    assert (await client.delete("/sessions", params={"session_id": sid}, headers=hdr(USER_B))).status_code == 403
    assert await pool.fetchval("SELECT COUNT(*) FROM alice.sessions WHERE session_id=$1::uuid", sid) == 1
    r = await client.delete("/sessions", params={"session_id": sid}, headers=hdr())
    assert r.status_code == 204 and r.content == b""
    assert await pool.fetchval("SELECT COUNT(*) FROM alice.sessions WHERE session_id=$1::uuid", sid) == 0
    assert await pool.fetchval("SELECT COUNT(*) FROM alice.messages WHERE session_id=$1::uuid", sid) == 0
    assert (await client.delete("/sessions", params={"session_id": sid}, headers=hdr())).status_code == 403


async def test_cleanup_only_expired_ha_only(pool):
    from app import cleanup

    past, future = datetime.now(timezone.utc) - timedelta(days=1), datetime.now(timezone.utc) + timedelta(days=1)
    gone = await mk_session(pool, USER_A, "ha_only", expires=past)
    keep = [await mk_session(pool, USER_A, "ha_only", expires=future),
            await mk_session(pool, USER_A, "ha_only"),
            await mk_session(pool, USER_A, "llm", expires=past)]
    await pool.execute("INSERT INTO alice.messages (session_id, user_id, role, content, timestamp) "
                       "VALUES ($1::uuid, 'c0000000-0000-0000-0000-00000000000a'::uuid, 'user','q',NOW())", gone)
    assert await cleanup.run_once() >= 1
    assert await pool.fetchval("SELECT COUNT(*) FROM alice.sessions WHERE session_id=$1::uuid", gone) == 0
    assert await pool.fetchval("SELECT COUNT(*) FROM alice.messages WHERE session_id=$1::uuid", gone) == 0
    assert await pool.fetchval("SELECT COUNT(*) FROM alice.sessions WHERE session_id = ANY($1::uuid[])", keep) == 3
