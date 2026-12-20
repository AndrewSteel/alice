#!/usr/bin/env bash
# Container smoke test (scripts/test-containers.sh): the read-only wiki view inside the running image against the
# throwaway database. The register and alice-search-tools are not running here: the access rules must still hold
# (401/403) and a household user gets an explicit 503 instead of a crash (AK-39).
set -euo pipefail
docker exec -i "$CT_CONTAINER" python - <<'PY'
import asyncio, json, os, time, urllib.error, urllib.request

import asyncpg, jwt

IDS = {"admin": "a1310000-0000-0000-0000-00000000c001", "haushalt": "a1310000-0000-0000-0000-00000000c002",
       "guest": "a1310000-0000-0000-0000-00000000c003"}
KEY = open("/run/secrets/jwt_private.pem").read()


def call(path, role=None):
    req = urllib.request.Request(f"http://localhost:8025{path}", headers={"Content-Type": "application/json"})
    if role:
        now = int(time.time())
        tok = jwt.encode({"user_id": IDS[role], "role": role, "iat": now, "exp": now + 60}, KEY, algorithm="RS256")
        req.add_header("Authorization", f"Bearer {tok}")
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


async def users(sql):
    con = await asyncpg.connect(os.environ["POSTGRES_DSN"])
    try:
        for role, uid in IDS.items():
            await con.execute(sql, uid, f"smoke-{role}", role)
    finally:
        await con.close()


asyncio.run(users("INSERT INTO alice.users (id, username, role) VALUES ($1::uuid, $2, $3) "
                  "ON CONFLICT (id) DO UPDATE SET role = EXCLUDED.role, is_active = TRUE"))
try:
    assert call("/health")[0] == 200
    for path in ("/wiki/tree", "/wiki/pages/idx-start", "/wiki/lint", "/wiki/search?q=abc", "/wiki/sources/a1b2c3d4e5f6"):
        assert call(path)[0] == 401, path
        assert call(path, "guest")[0] == 403, path
    for role in ("haushalt", "admin"):
        st, body = call("/wiki/tree", role)
        assert st == 503 and body["error"] == "service_unavailable", (st, body)
finally:
    asyncio.run(users("DELETE FROM alice.users WHERE id = $1::uuid AND $2::text IS NOT NULL AND $3::text IS NOT NULL"))
print("alice-wiki-view smoke OK")
PY
