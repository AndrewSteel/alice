"""
alice-text-extraction — stage `extract` of the new ETL (PROJ-117).

Takes due work of kind `document` from the source register (alice-source-registry,
PROJ-115), reads the original from the NAS (read only), turns it into Markdown with
page / slide / sheet sections and writes it through the register into the source
markdown. No LLM, no Redis, no MQTT, no database of its own.

Internal HTTP interface, only reachable inside the Docker network: there is
deliberately no nginx route.

Endpoints:
  GET /health   healthy / warning (paused) / unhealthy (register unreachable, loop stopped)
  GET /status   sources currently in work, counters since start

Sheet music recognition (PROJ-181), internal as well:
  GET    /sheet-music/scan              counters and list of the recognised sheets (trial run result)
  POST   /sheet-music/exclude/{id}      this document is no sheet music for good
  DELETE /sheet-music/exclude/{id}      take the exclusion back
  POST   /sheet-music/release           rewrite the recognised, not excluded sheets (after the trial run)
"""
from __future__ import annotations

import asyncio
import logging
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse

from .config import Settings
from .extractor import Extractor
from .registry import RegistryClient, RegistryError, RegistryUnavailable
from .worker import Worker

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
logger = logging.getLogger("alice-text-extraction")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = Settings.from_env()
    registry = RegistryClient(settings.registry_url, settings.registry_timeout_seconds)
    extractor = Extractor(settings)
    pool = store = sheet = vision = None
    if settings.postgres_dsn:  # markers of the one-time re-read, results of the sheet music recognition
        import asyncpg

        pool = await asyncpg.create_pool(dsn=settings.postgres_dsn, min_size=1, max_size=3)
    else:
        logger.warning("POSTGRES_DSN not set: the one-time re-read of OCR documents does not run")
    worker = Worker(settings, registry, extractor)
    if settings.gateway_key:
        from .sheet.service import SheetMusic
        from .sheet.store import Store
        from .sheet.vision import SheetVision

        vision = SheetVision(settings.gateway_url, settings.gateway_key, settings.sheet_model,
                             settings.sheet_timeout_seconds, settings.sheet_max_tokens)
        store = Store(pool) if pool else None
        if store:
            await store.ensure()
        else:
            logger.warning("POSTGRES_DSN not set: no trial run, no exclusion of sheet music documents")
        sheet = SheetMusic(settings, vision, store, registry, extractor, worker.locate)
        worker.sheet = sheet
    else:
        logger.info("LLM_GATEWAY_KEY not set: sheet music recognition is off")
    app.state.worker = worker
    app.state.sheet = sheet if sheet and sheet.store else None
    logger.info("Text extraction started (concurrency %d, register %s)", settings.concurrency, settings.registry_url)
    loop = asyncio.create_task(worker.run())
    tasks = []
    if pool:
        from .reread import Reread

        tasks.append(asyncio.create_task(Reread(settings, registry, pool).run()))
        if app.state.sheet:
            tasks.append(asyncio.create_task(sheet.run_scan(lambda: worker.idle)))
            tasks.append(asyncio.create_task(sheet.run_release()))
    try:
        yield
    finally:
        loop.cancel()
        for t in tasks:
            t.cancel()
        if pool:
            await pool.close()
        # unfinished work is not written; the register takes it back after its timeout (AK-34)
        await worker.stop()
        if vision:
            await vision.close()
        await registry.close()


app = FastAPI(title="alice-text-extraction", version="1.0.0", lifespan=lifespan)


@app.get("/health")
async def health(request: Request):
    worker: Worker = request.app.state.worker
    errors, warnings = worker.health()
    status = "unhealthy" if errors else ("warning" if warnings else "healthy")
    return JSONResponse(status_code=503 if errors else 200,
                        content={"status": status, "active": len(worker.active), "errors": errors,
                                 "warnings": warnings})


@app.get("/status")
async def status(request: Request):
    worker: Worker = request.app.state.worker
    now = time.time()
    active = [{"source_id": sid, "title": a.get("title"), "progress": a.get("progress"),
               "since": datetime.fromtimestamp(a["started"], timezone.utc).isoformat(),
               "seconds": round(now - a["started"])} for sid, a in worker.active.items()]
    return {"concurrency": worker.s.concurrency, "active": active, "counts": worker.stats}


def _sheet(request: Request):
    sheet = request.app.state.sheet
    if sheet is None:
        raise HTTPException(503, "Notenblatt-Erkennung ist nicht eingerichtet (Gateway-Schlüssel oder Datenbank fehlt)")
    return sheet


async def _guard(call):
    try:
        return await call
    except RegistryUnavailable as exc:
        raise HTTPException(503, str(exc)) from None
    except RegistryError as exc:
        raise HTTPException(404 if " 404 " in str(exc) else 502, str(exc)[:300]) from None


@app.get("/sheet-music/scan")
async def sheet_scan(request: Request):
    return await _sheet(request).listing()


@app.post("/sheet-music/exclude/{source_id}")
async def sheet_exclude(source_id: str, request: Request):
    return await _guard(_sheet(request).exclude(source_id))


@app.delete("/sheet-music/exclude/{source_id}")
async def sheet_include(source_id: str, request: Request):
    return await _guard(_sheet(request).include(source_id))


@app.post("/sheet-music/release")
async def sheet_release(request: Request):
    result = await _sheet(request).request_release()
    if result == "scan_running":
        raise HTTPException(409, "Der Probelauf ist noch nicht abgeschlossen")
    return {"release": result}
