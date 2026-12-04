#!/usr/bin/env bash
# Runs the tests of Node/TypeScript services (docker/compose/automations/*/package.json).
# Python services are covered by scripts/test-services.sh.
#
#   scripts/test-node-services.sh               all Node services
#   SKIP="svc1 svc2" scripts/test-node-services.sh
set -uo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
cd "$ROOT"

command -v node >/dev/null || { echo "node is required" >&2; exit 2; }

SERVICES=()
for f in docker/compose/automations/*/package.json; do
  [ -e "$f" ] || continue
  svc=$(basename "$(dirname "$f")")
  [[ " ${SKIP:-} " == *" $svc "* ]] && { echo "• skipped: $svc"; continue; }
  node -e 'process.exit(require(process.argv[1]).scripts?.test ? 0 : 1)' "$ROOT/$f" \
    || { echo "• no test script: $svc"; continue; }
  SERVICES+=("$svc")
done
if [ ${#SERVICES[@]} -eq 0 ]; then echo "✓ No Node service, nothing to test."; exit 0; fi

echo "node $(node --version)"

FAILED=()
for svc in "${SERVICES[@]}"; do
  echo "▶ $svc"
  ( set -e; cd "docker/compose/automations/$svc"; npm ci --no-audit --no-fund; npm test ) \
    || FAILED+=("$svc")
done
if [ ${#FAILED[@]} -gt 0 ]; then echo "✗ failed: ${FAILED[*]}"; exit 1; fi
echo "✓ all Node services passed"
