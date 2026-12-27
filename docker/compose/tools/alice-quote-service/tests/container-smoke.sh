#!/usr/bin/env bash
# Container smoke test (scripts/test-containers.sh): the running image answers health and
# input validation; no provider is contacted (all inputs here are rejected before that).
set -euo pipefail
docker exec -i "$CT_CONTAINER" python - <<'PY'
import json, urllib.error, urllib.request


def call(path, body=None):
    req = urllib.request.Request(f"http://localhost:8028{path}", method="POST" if body is not None else "GET",
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


assert call("/health") == (200, {"status": "ok"})
assert call("/quotes/current", {"isins": ["DE0007164601"]}) == (400, {"error": "invalid_isin"})
assert call("/quotes/close", {"isins": ["DE0007164600"], "dates": ["2999-01-01"]}) == (400, {"error": "date_not_in_past"})
print("alice-quote-service smoke OK")
PY
