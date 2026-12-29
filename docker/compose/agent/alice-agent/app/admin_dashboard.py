"""
Admin dashboard data source (PROJ-77): Weaviate schema overview. Read-only —
callers in main.py gate every endpoint behind `_require_admin`.
"""
from __future__ import annotations

import logging
import os

import httpx

logger = logging.getLogger("alice-agent.admin_dashboard")

WEAVIATE_URL = os.environ.get("WEAVIATE_URL", "http://weaviate:8080").rstrip("/")
HTTP_TIMEOUT_SECONDS = 10.0


class UpstreamError(Exception):
    """Weaviate unreachable or misconfigured — caller maps this to HTTP 502."""


# ---------------------------------------------------------------------------
# Weaviate schema overview (AC-C)
# ---------------------------------------------------------------------------
def _shape_weaviate_schemas(classes: list[str], aggregate: dict) -> list[dict]:
    schemas = []
    for c in classes:
        entries = aggregate.get(c) or []
        count = entries[0]["meta"]["count"] if entries else 0
        schemas.append({"name": c, "count": count})
    return schemas


async def get_weaviate_schemas() -> list[dict]:
    async with httpx.AsyncClient(timeout=HTTP_TIMEOUT_SECONDS) as client:
        try:
            resp = await client.get(f"{WEAVIATE_URL}/v1/schema")
            resp.raise_for_status()
            # Weaviate doesn't guarantee a stable order in /v1/schema (it can
            # vary between requests) — sort alphabetically for a deterministic,
            # readable tile (AC-C1).
            classes = sorted(c["class"] for c in (resp.json().get("classes") or []))
        except Exception as exc:
            raise UpstreamError(f"Weaviate nicht erreichbar: {exc}") from exc

        if not classes:
            return []

        aggregate_fields = " ".join(f"{c} {{ meta {{ count }} }}" for c in classes)
        gql = f"{{ Aggregate {{ {aggregate_fields} }} }}"
        try:
            resp = await client.post(
                f"{WEAVIATE_URL}/v1/graphql",
                json={"query": gql},
                headers={"Content-Type": "application/json"},
            )
            resp.raise_for_status()
            aggregate = (resp.json().get("data") or {}).get("Aggregate") or {}
        except Exception as exc:
            raise UpstreamError(f"Weaviate Aggregate-Query fehlgeschlagen: {exc}") from exc

        return _shape_weaviate_schemas(classes, aggregate)
