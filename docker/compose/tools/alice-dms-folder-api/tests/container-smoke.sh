#!/usr/bin/env bash
# Container smoke test (scripts/test-containers.sh), inside the running image against the throwaway PostgreSQL:
# /health is healthy; 401 without token, 403 for a non-admin; create, list, update, browse (conflict hints)
# and delete for an admin; 400/404/409 error codes. /mnt/nas does not exist in the test container: browse -> 404.
set -euo pipefail
docker exec -i "$CT_CONTAINER" python - <<'PY'
import asyncio, json, os, time, urllib.error, urllib.request

import asyncpg, jwt

BASE = "http://localhost:8027"
private = open("/run/secrets/jwt_private.pem").read()
P = "/mnt/nas/smoke139"


def call(method, path, body=None, token=None):
    req = urllib.request.Request(BASE + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                headers={"Content-Type": "application/json", **({"Authorization": f"Bearer {token}"} if token else {})})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def token(role):
    return jwt.encode({"sub": "a1390000-0000-0000-0000-00000000c001", "role": role, "exp": int(time.time()) + 300}, private, algorithm="RS256")


async def cleanup():
    con = await asyncpg.connect(os.environ["POSTGRES_DSN"])
    try:
        await con.execute("DELETE FROM alice.dms_watched_folders WHERE path LIKE '/mnt/nas/smoke139%'")
    finally:
        await con.close()


asyncio.run(cleanup())
try:
    t = token("admin")
    assert call("GET", "/health")[0] == 200
    assert call("GET", "/dms/folders") == (401, b'{"error":"unauthorized"}')
    assert call("GET", "/dms/folders", token=token("haushalt")) == (403, b'{"error":"forbidden"}')
    s, b = call("POST", "/dms/folders", {"path": P + "//a/", "description": "x"}, t)
    assert s == 201, (s, b)
    f = json.loads(b)
    assert f["path"] == P + "/a" and f["enabled"] is True, f
    assert call("POST", "/dms/folders", {"path": P + "/a"}, t) == (409, b'{"error":"path_exists"}')
    assert call("POST", "/dms/folders", {"path": "/etc"}, t) == (400, b'{"error":"outside_mount"}')
    s, b = call("PUT", "/dms/folders", {"id": f["id"], "enabled": False, "description": None}, t)
    assert s == 200 and json.loads(b)["enabled"] is False and json.loads(b)["description"] is None, (s, b)
    s, b = call("GET", "/dms/folders", token=t)
    assert s == 200 and P + "/a" in [x["path"] for x in json.loads(b)["folders"]]
    assert call("GET", "/dms/folders/browse?path=/etc", token=t) == (400, b'{"error":"outside_mount"}')
    assert call("GET", "/dms/folders/browse?path=" + P, token=t) == (404, b'{"error":"path_not_found"}')
    assert call("PUT", "/dms/folders", {"id": 2147483647, "enabled": True}, t) == (404, b'{"error":"folder_not_found"}')
    assert call("DELETE", "/dms/folders?id=" + str(f["id"]), token=t)[0] == 204
    assert call("DELETE", "/dms/folders?id=" + str(f["id"]), token=t)[0] == 404
    print("alice-dms-folder-api smoke OK")
finally:
    asyncio.run(cleanup())
PY
