"""
alice-rag-index — stage `rag` of the new ETL (PROJ-127).

Takes due work of the kinds document, email and image from the source register (alice-source-registry,
PROJ-115), reads the source markdown through the register and replaces the chunks of the source in the
Weaviate collections DocumentChunk / EmailChunk / ImageChunk (head chunk + full text in ~500 character
chunks with page). Deleted sources are removed from the index. No LLM, no Redis, no MQTT; never writes
the markdown; never touches the old collections.

Internal HTTP interface, only reachable inside the Docker network: there is deliberately no nginx route.

Endpoints:
  GET  /health          healthy / warning / unhealthy (Weaviate unreachable, register unreachable, loop stopped)
  GET  /status          sources currently in work, counters since start
  GET  /index/sources   source ids per collection (all, with head chunk) for the reconciliation (PROJ-120)
  POST /index/remove    remove all chunks of these source ids (orphans found by the reconciliation)
"""
from __future__ import annotations

import asyncio
import logging
import re
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator

from .config import Settings
from .index import Index, Rejected, Unavailable
from .registry import RegistryClient
from .store import Store
from .worker import Worker

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
logger = logging.getLogger("alice-rag-index")
SOURCE_ID = re.compile(r"^[a-z0-9]{12}$")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = Settings.from_env()
    if not settings.postgres_dsn:
        raise RuntimeError("POSTGRES_DSN is not set")
    registry = RegistryClient(settings.registry_url, settings.registry_timeout_seconds)
    index = Index(settings.weaviate_url, settings.weaviate_timeout_seconds)
    store = Store(settings.postgres_dsn)
    worker = Worker(settings, registry, index, store)
    app.state.worker = worker
    logger.info("Rag stage started (concurrency %d, chunk size %d, collections %s, register %s, weaviate %s)",
                settings.concurrency, settings.chunks.size, ", ".join(settings.collections.values()),
                settings.registry_url, settings.weaviate_url)
    loop = asyncio.create_task(worker.run())
    try:
        yield
    finally:
        loop.cancel()
        # the register takes unfinished work back after its timeout; the old state stays in the index
        await worker.stop()
        await registry.close()
        await index.close()
        await store.close()


app = FastAPI(title="alice-rag-index", version="1.0.0", lifespan=lifespan)


def _worker(request: Request) -> Worker:
    return request.app.state.worker


@app.get("/health")
async def health(request: Request):
    worker = _worker(request)
    errors, warnings = worker.health()
    try:  # AK-45: Weaviate checked directly on every call
        await asyncio.wait_for(worker.index.ping(), timeout=5)
    except (Unavailable, asyncio.TimeoutError) as exc:
        errors.append(f"Weaviate nicht erreichbar: {exc or 'Zeitüberschreitung'}")
    status = "unhealthy" if errors else ("warning" if warnings else "healthy")
    return JSONResponse(status_code=503 if errors else 200,
                        content={"status": status, "active": len(worker.active), "errors": errors,
                                 "warnings": warnings})


@app.get("/status")
async def status(request: Request):
    worker = _worker(request)
    now = time.time()
    active = [{"source_id": a["source_id"], "kind": a.get("kind"), "title": a.get("title"),
               "progress": a.get("progress"), "since": datetime.fromtimestamp(a["started"], timezone.utc).isoformat(),
               "seconds": round(now - a["started"])} for a in worker.active.values()]
    return {"concurrency": worker.s.concurrency, "collections": worker.s.collections,
            "backlog_before": worker.cutoff.isoformat() if worker.cutoff else None, "active": active,
            "counts": worker.stats}


@app.get("/index/sources")
async def index_sources(request: Request):
    try:
        return {"collections": await _worker(request).index_sources()}
    except (Unavailable, Rejected) as exc:
        raise HTTPException(status_code=503, detail=f"Index nicht lesbar: {exc}") from None


class RemoveIn(BaseModel):
    source_ids: list[str] = Field(..., min_length=1, max_length=10000)

    @field_validator("source_ids")
    @classmethod
    def _ids(cls, v):
        bad = [s for s in v if not SOURCE_ID.match(s)]
        if bad:
            raise ValueError(f"ungültige Quell-id(s): {', '.join(bad[:5])}")
        return list(dict.fromkeys(v))


@app.post("/index/remove")
async def index_remove(body: RemoveIn, request: Request):
    try:
        return {"results": await _worker(request).remove_sources(body.source_ids)}
    except (Unavailable, Rejected) as exc:
        raise HTTPException(status_code=503, detail=f"Index nicht änderbar: {exc}") from None
