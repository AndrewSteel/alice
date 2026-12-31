"""Configuration from environment variables (PROJ-128)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field


@dataclass
class Settings:
    postgres_dsn: str = ""
    weaviate_url: str = "http://weaviate:8080"
    registry_url: str = "http://alice-source-registry:8012"
    jwt_public_key_path: str = ""
    thumbnail_dir: str = "/srv/warm/thumbnails"
    alpha: float = 0.5
    passages: int = 3
    search_limit: int = 5
    list_limit: int = 20
    detail_max_chars: int = 8000
    result_max_chars: int = 12000  # PROJ-183: same variable as alice-agent
    accent_legacy: bool = True  # PROJ-185: keep the PROJ-151 spellings until the index migration has run through
    weaviate_timeout: float = 5.0
    db_timeout: float = 5.0
    registry_timeout: float = 5.0
    collections: dict = field(default_factory=lambda: {
        "document": "DocumentChunk", "email": "EmailChunk", "image": "ImageChunk"})

    @classmethod
    def from_env(cls, env=None) -> "Settings":
        env = os.environ if env is None else env
        d = cls()

        def num(name, default, cast=float):
            raw = (env.get(name) or "").strip()
            try:
                return cast(raw) if raw else default
            except ValueError:
                return default

        return cls(
            postgres_dsn=env.get("POSTGRES_DSN", ""),
            weaviate_url=(env.get("WEAVIATE_URL") or d.weaviate_url).rstrip("/"),
            registry_url=(env.get("REGISTRY_URL") or d.registry_url).rstrip("/"),
            jwt_public_key_path=env.get("JWT_PUBLIC_KEY_PATH", ""),
            thumbnail_dir=(env.get("THUMBNAIL_DIR") or d.thumbnail_dir).rstrip("/") or "/",
            alpha=min(1.0, max(0.0, num("SEARCH_HYBRID_ALPHA", d.alpha))),
            passages=max(1, num("SEARCH_PASSAGES", d.passages, int)),
            search_limit=min(100, max(1, num("SEARCH_LIMIT_DEFAULT", d.search_limit, int))),
            list_limit=min(100, max(1, num("LIST_LIMIT_DEFAULT", d.list_limit, int))),
            detail_max_chars=max(200, num("DETAIL_MAX_CHARS", d.detail_max_chars, int)),
            result_max_chars=max(500, num("TOOL_RESULT_MAX_CHARS", d.result_max_chars, int)),
            accent_legacy=(env.get("SEARCH_ACCENT_LEGACY") or "true").strip().lower() not in ("0", "false", "no"),
            weaviate_timeout=max(0.1, num("SEARCH_WEAVIATE_TIMEOUT_SECONDS", d.weaviate_timeout)),
            db_timeout=max(0.1, num("SEARCH_DB_TIMEOUT_SECONDS", d.db_timeout)),
            registry_timeout=max(0.1, num("SEARCH_REGISTRY_TIMEOUT_SECONDS", d.registry_timeout)),
            collections={
                "document": env.get("SEARCH_COLLECTION_DOCUMENT") or "DocumentChunk",
                "email": env.get("SEARCH_COLLECTION_EMAIL") or "EmailChunk",
                "image": env.get("SEARCH_COLLECTION_IMAGE") or "ImageChunk",
            },
        )
