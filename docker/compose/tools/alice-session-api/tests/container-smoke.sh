#!/usr/bin/env bash
# Container smoke test (scripts/test-containers.sh), inside the running image against the throwaway PostgreSQL:
# /health is healthy; 401 without / with a forged token; list, rename and delete for the token owner;
# 403 for a foreign session; 400 for a bad session_id.
set -euo pipefail
docker exec -i "$CT_CONTAINER" python - <<'PY'
import asyncio, json, os, time, urllib.error, urllib.request, uuid

import asyncpg, jwt

BASE = "http://localhost:8026"
UID, OTHER = "a1380000-0000-0000-0000-00000000c001", "a1380000-0000-0000-0000-00000000c002"
private = open("/run/secrets/jwt_private.pem").read()


def call(method, path, body=None, token=None):
    req = urllib.request.Request(BASE + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                headers={"Content-Type": "application/json", **({"Authorization": f"Bearer {token}"} if token else {})})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def token(uid):
    return jwt.encode({"sub": uid, "exp": int(time.time()) + 300}, private, algorithm="RS256")


async def db(sql, *args):
    con = await asyncpg.connect(os.environ["POSTGRES_DSN"])
    try:
        return await con.fetch(sql, *args)
    finally:
        await con.close()


async def seed():
    for uid, name in ((UID, "smoke138-a"), (OTHER, "smoke138-b")):
        await db("INSERT INTO alice.users (id, username, role, is_active) VALUES ($1::uuid, $2, 'haushalt', TRUE) "
                 "ON CONFLICT (id) DO NOTHING", uid, name)


asyncio.run(seed())
try:
    mine, foreign = str(uuid.uuid4()), str(uuid.uuid4())
    asyncio.run(db("INSERT INTO alice.sessions (session_id, user_id, title) VALUES ($1::uuid, $2::uuid, 'm'), ($3::uuid, $4::uuid, 'f')",
                   mine, UID, foreign, OTHER))
    t = token(UID)
    assert call("GET", "/health")[0] == 200
    assert call("GET", "/sessions")[0] == 401
    assert call("GET", "/sessions", token=t[:-4] + "AAAA")[0] == 401
    status, body = call("GET", "/sessions", token=t)
    assert status == 200 and [s["session_id"] for s in json.loads(body)["sessions"]] == [mine], (status, body)
    assert call("GET", "/sessions/messages?session_id=" + mine, token=t) == (200, b'{"messages":[]}')
    assert call("GET", "/sessions/messages?session_id=" + foreign, token=t)[0] == 403
    assert call("GET", "/sessions/messages?session_id=x", token=t)[0] == 400
    assert call("PATCH", "/sessions", {"session_id": mine, "title": "neu"}, t)[0] == 200
    assert call("PATCH", "/sessions", {"session_id": foreign, "title": "neu"}, t)[0] == 403
    assert call("DELETE", "/sessions?session_id=" + mine, token=t)[0] == 204
    assert call("DELETE", "/sessions?session_id=" + mine, token=t)[0] == 403
    print("alice-session-api smoke OK")
finally:
    asyncio.run(db("DELETE FROM alice.users WHERE id = ANY($1::uuid[])", [UID, OTHER]))
PY
