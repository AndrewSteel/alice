#!/usr/bin/env bash
# Container smoke test: /health answers, /ask validates its input (no LLM needed), harness and claude are installed.
set -euo pipefail
docker exec "$CT_CONTAINER" node -e '
(async () => {
  const h = await fetch("http://localhost:8072/health");
  if (!h.ok || (await h.json()).status !== "healthy") throw new Error("health");
  const r = await fetch("http://localhost:8072/ask", { method: "POST", headers: { "content-type": "application/json" }, body: "{}" });
  if (r.status !== 422) throw new Error("ask without question: " + r.status);
  console.log("ok");
})().catch((e) => { console.error(e.message); process.exit(1); });
'
docker exec "$CT_CONTAINER" dsh --version >/dev/null
docker exec "$CT_CONTAINER" claude --version >/dev/null
