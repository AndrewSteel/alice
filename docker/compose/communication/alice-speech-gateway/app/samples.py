"""
Voice sample bookkeeping (PROJ-103) — pure functions, no DB access.

alice.users.speaker_embeddings (JSONB array) holds one entry per sample:
  - legacy (PROJ-43):  [v1, v2, ...]                         → source "webapp"
  - since PROJ-103:    {"e": [...], "source": "webapp" | "device:<id>", "at": ISO timestamp}

Old rows need no migration: a bare vector counts as a WebApp sample.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Iterable, Optional

WEBAPP = "webapp"
DEVICE_PREFIX = "device:"


def device_source(device_id: str) -> str:
    return f"{DEVICE_PREFIX}{device_id}"


def parse(raw: Optional[list]) -> list[dict]:
    """Normalise the stored JSON to [{"embedding", "source", "at"}]."""
    out: list[dict] = []
    for item in raw or []:
        if isinstance(item, dict):
            emb = item.get("e")
            if not emb:
                continue
            out.append({
                "embedding": emb,
                "source": str(item.get("source") or WEBAPP),
                "at": item.get("at"),
            })
        elif isinstance(item, list) and item:
            out.append({"embedding": item, "source": WEBAPP, "at": None})
    return out


def serialize(samples: Iterable[dict]) -> list[dict]:
    return [{"e": s["embedding"], "source": s["source"], "at": s.get("at")} for s in samples]


def replace_source(
    samples: list[dict], source: str, embeddings: list[list[float]], now: Optional[datetime] = None
) -> list[dict]:
    """Drop the samples of `source` and add the new ones; other sources stay untouched."""
    at = (now or datetime.now(timezone.utc)).isoformat()
    kept = [s for s in samples if s["source"] != source]
    return kept + [{"embedding": e, "source": source, "at": at} for e in embeddings]


def remove_source(samples: list[dict], source: str) -> list[dict]:
    return [s for s in samples if s["source"] != source]


def summarize(samples: list[dict], devices: dict[str, str]) -> list[dict]:
    """
    One row per source: {"source", "kind", "name", "count", "recorded_at"}.
    `devices` maps device id → name; a device source missing there is
    reported as kind "unknown_device" (device removed from the config).
    """
    rows: dict[str, dict] = {}
    for s in samples:
        row = rows.setdefault(s["source"], {"source": s["source"], "count": 0, "recorded_at": None})
        row["count"] += 1
        if s.get("at") and (row["recorded_at"] is None or s["at"] > row["recorded_at"]):
            row["recorded_at"] = s["at"]
    result = []
    for row in rows.values():
        src = row["source"]
        if src == WEBAPP:
            row.update(kind="webapp", name=None)
        else:
            dev_id = src[len(DEVICE_PREFIX):] if src.startswith(DEVICE_PREFIX) else src
            if dev_id in devices:
                row.update(kind="device", name=devices[dev_id])
            else:
                row.update(kind="unknown_device", name=None)
        result.append(row)
    result.sort(key=lambda r: (r["kind"] != "webapp", r["source"]))
    return result
