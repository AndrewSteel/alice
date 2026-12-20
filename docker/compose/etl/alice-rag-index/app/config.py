"""Configuration from environment variables (see .env.example)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field

from .source import Settings as ChunkSettings


@dataclass
class Settings:
    registry_url: str = "http://alice-source-registry:8012"
    registry_timeout_seconds: float = 120
    weaviate_url: str = "http://weaviate:8080"
    weaviate_timeout_seconds: float = 60
    postgres_dsn: str = ""
    concurrency: int = 2
    poll_seconds: float = 10
    heartbeat_seconds: float = 60
    weaviate_retry_seconds: float = 30
    registry_grace_seconds: float = 60
    batch_size: int = 50
    collections: dict[str, str] = field(default_factory=lambda: {
        "document": "DocumentChunk", "email": "EmailChunk", "image": "ImageChunk"})
    chunks: ChunkSettings = field(default_factory=ChunkSettings)

    @classmethod
    def from_env(cls) -> "Settings":
        env = os.environ
        d = cls()

        def num(name, default, typ=float):
            raw = env.get(name)
            return typ(raw) if raw not in (None, "") else default

        size = max(50, num("RAG_CHUNK_SIZE", d.chunks.size, int))
        share = min(0.5, max(0.0, num("RAG_CHUNK_OVERLAP", 0.1)))
        return cls(
            registry_url=(env.get("REGISTRY_URL") or d.registry_url).rstrip("/"),
            weaviate_url=(env.get("WEAVIATE_URL") or d.weaviate_url).rstrip("/"),
            weaviate_timeout_seconds=num("RAG_WEAVIATE_TIMEOUT_SECONDS", d.weaviate_timeout_seconds),
            postgres_dsn=env.get("POSTGRES_DSN") or "",
            concurrency=max(1, num("RAG_CONCURRENCY", d.concurrency, int)),
            poll_seconds=num("RAG_POLL_SECONDS", d.poll_seconds),
            heartbeat_seconds=num("RAG_HEARTBEAT_SECONDS", d.heartbeat_seconds),
            weaviate_retry_seconds=num("RAG_WEAVIATE_RETRY_SECONDS", d.weaviate_retry_seconds),
            registry_grace_seconds=num("RAG_REGISTRY_GRACE_SECONDS", d.registry_grace_seconds),
            batch_size=max(1, num("RAG_BATCH_SIZE", d.batch_size, int)),
            collections={"document": env.get("RAG_COLLECTION_DOCUMENT") or "DocumentChunk",
                         "email": env.get("RAG_COLLECTION_EMAIL") or "EmailChunk",
                         "image": env.get("RAG_COLLECTION_IMAGE") or "ImageChunk"},
            chunks=ChunkSettings(size=size, overlap=int(size * share),
                                 min_len=max(0, num("RAG_CHUNK_MIN", d.chunks.min_len, int)),
                                 metadata_max=max(100, num("RAG_METADATA_MAX", d.chunks.metadata_max, int))),
        )
