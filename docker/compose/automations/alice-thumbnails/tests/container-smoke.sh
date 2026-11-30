#!/usr/bin/env bash
# Container smoke test (scripts/test-containers.sh):
# 1. the service runs and reports the unreachable register (no register in the container test) with its
#    reason: as a warning within THUMBNAIL_REGISTRY_GRACE_SECONDS (60 s), afterwards as unhealthy (AK-36);
#    the storage folder (empty folder of the image, no bind mount in the test) counts as writable;
#    /status and /files answer;
# 2. real rendering inside the image as the non-root NAS account: LibreOffice renders the first page/slide of
#    every supported Office / OpenDocument / presentation variant, macros are not run, the time limit kills
#    LibreOffice (tests/container_selftest.py);
# 3. no zombies after the conversions (tini as PID 1).
set -euo pipefail
docker exec -i "$CT_CONTAINER" python - <<'PY'
import json, time, urllib.error, urllib.request

def call(path):
    try:
        with urllib.request.urlopen("http://localhost:8021" + path, timeout=10) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())

for _ in range(30):
    status, health = call("/health")
    if health["warnings"] or health["errors"]:
        break
    time.sleep(1)
assert (status, health["status"]) in ((200, "warning"), (503, "unhealthy")), health
assert any("Register nicht erreichbar" in w for w in health["warnings"] + health["errors"]), health
assert not any("Ablageordner" in w or "PostgreSQL" in w for w in health["warnings"] + health["errors"]), health
status, body = call("/status")
assert status == 200 and body["active"] == [] and body["concurrency"] == 2 and body["backlog_before"], body
status, body = call("/files")
assert status == 200 and isinstance(body["files"], list), body
print("smoke ok: health", health["status"])
PY
docker exec -i -u 1000:100 "$CT_CONTAINER" python - <"$(dirname "$0")/container_selftest.py"
docker exec -i "$CT_CONTAINER" python - <"$(dirname "$0")/no_zombies.py"
