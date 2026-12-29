#!/usr/bin/env bash
# n8n was removed with PROJ-142: there are no workflow exports in the repository any more.
# The check stays registered in .factory/setup.json (protected file), so it keeps existing
# and only guards against n8n workflow exports coming back.
set -uo pipefail
cd "$(dirname "$0")/.."
if ls workflows/*.json >/dev/null 2>&1; then
  echo "✗ workflows/*.json found: n8n is no longer part of Alice (PROJ-142), remove the exports"
  exit 1
fi
echo "✓ no n8n workflow exports (n8n removed)"
