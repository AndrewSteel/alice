#!/usr/bin/env bash
# Container smoke test (scripts/test-containers.sh), inside the running image against the throwaway
# PostgreSQL and Weaviate:
# 1. /health is healthy (PostgreSQL + Weaviate reachable);
# 2. role check against the database: guest / inactive / unknown user -> access_denied, admin and haushalt may search;
#    the (here missing) collections are reported as search_unavailable, not as an empty list;
# 3. structured query and parameter error against the real schema;
# 4. thumbnail by source id: 401 without login, 403 for guest, JPEG for haushalt, 404 without file.
set -euo pipefail
docker exec -i "$CT_CONTAINER" mkdir -p /srv/warm/thumbnails
docker exec -i "$CT_CONTAINER" python - <<'PY'
import asyncio, json, urllib.error, urllib.request

import asyncpg, jwt, os

BASE = "http://localhost:8023"


def call(method, path, body=None, token=None):
    req = urllib.request.Request(BASE + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                headers={"Content-Type": "application/json", **({"Authorization": f"Bearer {token}"} if token else {})})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, r.read(), r.headers.get("content-type")
    except urllib.error.HTTPError as e:
        return e.code, e.read(), e.headers.get("content-type")


def tool(name, uid, args=None):
    status, body, _ = call("POST", f"/internal/tools/{name}", {"user_id": uid, "arguments": args or {}})
    assert status == 200, (status, body)
    return json.loads(body)


IDS = {"admin": "a1280000-0000-0000-0000-00000000c001", "haushalt": "a1280000-0000-0000-0000-00000000c002",
       "guest": "a1280000-0000-0000-0000-00000000c003", "inactive": "a1280000-0000-0000-0000-00000000c004"}
private = open("/run/secrets/jwt_private.pem").read()


def token(uid):
    return jwt.encode({"user_id": uid, "role": "admin"}, private, algorithm="RS256")


async def seed():
    con = await asyncpg.connect(os.environ["POSTGRES_DSN"])
    for name, uid in IDS.items():
        role = "haushalt" if name == "inactive" else name
        await con.execute("INSERT INTO alice.users (id, username, role, is_active) VALUES ($1::uuid, $2, $3, $4) "
                          "ON CONFLICT (id) DO UPDATE SET role = EXCLUDED.role, is_active = EXCLUDED.is_active",
                          uid, f"smoke128-{name}", role, name != "inactive")
    await con.close()


async def cleanup():
    con = await asyncpg.connect(os.environ["POSTGRES_DSN"])
    await con.execute("DELETE FROM alice.users WHERE id = ANY($1::uuid[])", list(IDS.values()))
    await con.close()


asyncio.run(seed())
try:
    status, body, _ = call("GET", "/health")
    assert status == 200 and json.loads(body)["status"] == "healthy", (status, body)

    for uid in (IDS["guest"], IDS["inactive"], "00000000-0000-0000-0000-000000000000", "no-uuid"):
        assert tool("search_documents", uid, {"query": "x"})["error"] == "access_denied", uid
    for role in ("admin", "haushalt"):
        r = tool("search_emails", IDS[role], {"query": "x"})
        assert r.get("error") == "search_unavailable" and "results" not in r, r  # collections of PROJ-127 do not exist here
    r = tool("query_invoices", IDS["haushalt"], {"mode": "summary", "group_by": "year", "include_spam_attachments": True})
    assert r["groups"] == [] and r["totals"] == [], r
    r = tool("search_images", IDS["haushalt"], {"limit": 500})
    assert r["error"] == "invalid_parameter" and r["parameter"] == "limit" and r["value"] == 500, r
    r = tool("get_source_details", IDS["haushalt"], {"source_id": "3f2b8c1e-5d4a-4f6b-9a1c-0d2e7b8c9a10"})
    assert r["error"] == "not_found", r

    open("/srv/warm/thumbnails/abcdefghijkl.jpg", "wb").write(b"\xff\xd8\xff\xe0smoke")
    assert call("GET", "/thumbnail/abcdefghijkl")[0] == 401
    assert call("GET", "/thumbnail/abcdefghijkl", token=token(IDS["guest"]))[0] == 403
    status, body, ctype = call("GET", "/thumbnail/abcdefghijkl", token=token(IDS["haushalt"]))
    assert status == 200 and ctype == "image/jpeg" and body.startswith(b"\xff\xd8"), (status, ctype)
    assert call("GET", "/thumbnail/zzzzzzzzzzzz", token=token(IDS["admin"]))[0] == 404
    print("alice-search-tools smoke OK")
finally:
    asyncio.run(cleanup())
PY
