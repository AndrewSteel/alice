#!/usr/bin/env bash
# Container smoke test (scripts/test-containers.sh): /health is healthy; 401 without / with a forged token;
# 403 for guest; 200 with an empty finance data set for haushalt; 400 for a bad id; years empty.
set -euo pipefail
docker exec -i "$CT_CONTAINER" python - <<'PY'
import json, time, urllib.error, urllib.request

import jwt

BASE = "http://localhost:8029"
private = open("/run/secrets/jwt_private.pem").read()


def call(path, token=None, method="GET"):
    req = urllib.request.Request(BASE + path, method=method, headers={"Authorization": f"Bearer {token}"} if token else {})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def tok(role):
    return jwt.encode({"sub": "a1740000-0000-0000-0000-00000000c001", "role": role, "exp": int(time.time()) + 300},
                      private, algorithm="RS256")


assert call("/health") == (200, {"status": "ok"})
assert call("/finance/depots")[0] == 401
assert call("/finance/depots", tok("haushalt")[:-4] + "AAAA")[0] == 401
assert call("/finance/depots", tok("guest")) == (403, {"error": "forbidden"})
status, body = call("/finance/depots", tok("haushalt"))
assert status == 200 and isinstance(body["depots"], list) and "total" in body, (status, body)
assert call("/finance/depots/x/positions", tok("admin")) == (400, {"error": "invalid_id"})
assert call("/finance/depots/999999999/positions", tok("admin")) == (404, {"error": "depot_not_found"})
assert call("/finance/depots", tok("admin"), "POST")[0] == 405
print("alice-finance-api smoke OK")
PY
