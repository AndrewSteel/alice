"""Configuration from environment variables (see .env.example)."""
from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass
class Settings:
    registry_url: str = "http://alice-source-registry:8012"
    registry_timeout_seconds: float = 120
    postgres_dsn: str = ""
    storage_dir: str = "/srv/warm/thumbnails"
    concurrency: int = 2
    timeout_seconds: float = 120
    text_chars: int = 2000
    poll_seconds: float = 10
    heartbeat_seconds: float = 60
    nas_root: str = "/mnt/nas"
    missing_retry_seconds: int = 3600
    nas_retry_seconds: float = 60
    registry_grace_seconds: float = 60

    @classmethod
    def from_env(cls) -> "Settings":
        env = os.environ
        d = cls()

        def num(name, default, typ=float):
            raw = env.get(name)
            return typ(raw) if raw not in (None, "") else default

        return cls(
            registry_url=(env.get("REGISTRY_URL") or d.registry_url).rstrip("/"),
            postgres_dsn=env.get("POSTGRES_DSN") or "",
            storage_dir=(env.get("THUMBNAIL_DIR") or d.storage_dir).rstrip("/") or "/",
            concurrency=max(1, num("THUMBNAIL_CONCURRENCY", d.concurrency, int)),
            timeout_seconds=max(1.0, num("THUMBNAIL_TIMEOUT_SECONDS", d.timeout_seconds)),
            text_chars=max(100, num("THUMBNAIL_TEXT_CHARS", d.text_chars, int)),
            poll_seconds=num("THUMBNAIL_POLL_SECONDS", d.poll_seconds),
            heartbeat_seconds=num("THUMBNAIL_HEARTBEAT_SECONDS", d.heartbeat_seconds),
            nas_root=(env.get("THUMBNAIL_NAS_ROOT") or d.nas_root).rstrip("/") or "/",
            missing_retry_seconds=num("THUMBNAIL_MISSING_RETRY_SECONDS", d.missing_retry_seconds, int),
            nas_retry_seconds=num("THUMBNAIL_NAS_RETRY_SECONDS", d.nas_retry_seconds),
            registry_grace_seconds=num("THUMBNAIL_REGISTRY_GRACE_SECONDS", d.registry_grace_seconds),
        )
