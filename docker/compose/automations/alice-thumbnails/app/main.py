"""
alice-thumbnails — thumbnails from the new ETL (PROJ-126).

Work loop on the source register (alice-source-registry, PROJ-115), stage `thumbnail` for sources of kind
`document`, `image` and `email`: renders one 400×400 JPEG per source from the original (PDF, Office via
LibreOffice, text, images incl. HEIC) or the mail markdown (subject + beginning of the text) and stores it
atomically as <THUMBNAIL_DIR>/<source id>.jpg. New sources before the backlog. No LLM, no Redis, no MQTT.
Delivery of the thumbnails is not part of this service (PROJ-128).

Internal HTTP interface, only reachable inside the Docker network: there is deliberately no nginx route.

Endpoints:
  GET /health   healthy / warning (paused) / unhealthy (register, PostgreSQL or storage folder unavailable)
  GET /status   sources in work, counters, backlog boundary, number of thumbnails
  GET /files    file names in the storage folder (reconciliation level 8 of alice-etl-rebuild, PROJ-120)
"""
from __future__ import annotations

import asyncio
import logging
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone

import asyncpg
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from .config import Settings
from .registry import RegistryClient
from .runner import Runner
from .storage import Storage
from .store import Store
from .worker import Thumbnailer

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
logger = logging.getLogger("alice-thumbnails")


class LazyPool:
    """asyncpg pool created on first use, so the service starts (and reports) while PostgreSQL is away."""

    def __init__(self, dsn: str):
        self.dsn = dsn
        self.pool = None

    def acquire(self):
        return _Acquire(self)

    async def close(self) -> None:
        if self.pool is not None:
            await self.pool.close()


class _Acquire:
    def __init__(self, lazy: LazyPool):
        self.lazy = lazy
        self.cm = None

    async def __aenter__(self):
        if self.lazy.pool is None:
            if not self.lazy.dsn:
                raise ConnectionError("POSTGRES_DSN nicht gesetzt")
            self.lazy.pool = await asyncpg.create_pool(dsn=self.lazy.dsn, min_size=1, max_size=2, timeout=10)
        self.cm = self.lazy.pool.acquire()
        return await self.cm.__aenter__()

    async def __aexit__(self, *exc):
        return await self.cm.__aexit__(*exc)


@asynccontextmanager
async def lifespan(app: FastAPI):
    s = Settings.from_env()
    pool = LazyPool(s.postgres_dsn)
    registry = RegistryClient(s.registry_url, s.registry_timeout_seconds)
    worker = Thumbnailer(s, registry, Store(pool), Storage(s.storage_dir),
                         Runner(s.timeout_seconds, s.text_chars))
    app.state.worker = worker
    logger.info("Thumbnails started (concurrency %d, time limit %ss, storage %s)", s.concurrency,
                s.timeout_seconds, s.storage_dir)
    loop = asyncio.create_task(worker.run())
    try:
        yield
    finally:
        loop.cancel()
        await worker.stop()  # unfinished work is not stored; the register takes it back
        await asyncio.gather(loop, return_exceptions=True)
        await registry.close()
        await pool.close()


app = FastAPI(title="alice-thumbnails", version="1.0.0", lifespan=lifespan, docs_url=None, redoc_url=None,
              openapi_url=None)


@app.get("/health")
async def health(request: Request):
    errors, warnings = await asyncio.to_thread(request.app.state.worker.health)
    status = "unhealthy" if errors else ("warning" if warnings else "healthy")
    return JSONResponse(status_code=503 if errors else 200,
                        content={"status": status, "active": len(request.app.state.worker.active),
                                 "errors": errors, "warnings": warnings})


@app.get("/status")
async def status(request: Request):
    w: Thumbnailer = request.app.state.worker
    now = time.time()
    active = [{"source_id": sid, "kind": a.get("kind"), "title": a.get("title"),
               "since": datetime.fromtimestamp(a["started"], timezone.utc).isoformat(),
               "seconds": round(now - a["started"])} for sid, a in w.active.items()]
    try:
        thumbnails = await asyncio.to_thread(w.storage.count)
    except OSError:
        thumbnails = None
    return {"concurrency": w.s.concurrency, "timeout_seconds": w.s.timeout_seconds,
            "backlog_before": w.cutoff.isoformat() if w.cutoff else None, "active": active,
            "thumbnails": thumbnails, "counts": w.stats}


@app.get("/files")
async def files(request: Request):
    """All file names in the storage folder, temporary files excluded (PROJ-120 level 8)."""
    try:
        names = await asyncio.to_thread(request.app.state.worker.storage.files)
    except OSError as exc:
        return JSONResponse(status_code=503,
                            content={"detail": f"Ablageordner nicht lesbar ({exc.strerror or exc.__class__.__name__})"})
    return {"total": len(names), "files": names}
