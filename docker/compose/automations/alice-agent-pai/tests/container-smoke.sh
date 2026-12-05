#!/usr/bin/env bash
# Container smoke test: /health answers, /ask validates its input (no LLM needed).
set -euo pipefail
docker exec "$CT_CONTAINER" python -c '
import json, urllib.error, urllib.request
r = urllib.request.urlopen("http://localhost:8071/health", timeout=5)
assert json.load(r)["status"] == "healthy"
try:
    urllib.request.urlopen(urllib.request.Request("http://localhost:8071/ask", data=b"{}",
                           headers={"content-type": "application/json"}), timeout=5)
    raise SystemExit("/ask accepted a request without a question")
except urllib.error.HTTPError as e:
    assert e.code == 422, e.code
print("ok")
'
docker exec "$CT_CONTAINER" claude --version >/dev/null
