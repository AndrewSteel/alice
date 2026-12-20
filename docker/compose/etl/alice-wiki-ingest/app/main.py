"""
alice-wiki-ingest — stage `wiki` of the new ETL (PROJ-129).

Takes due wiki work from the source register, lets the local LLM (only through alice-llm-gateway, background
tier, thinking off) maintain the pages of the linked wiki below wiki/ of the source-of-truth repo and commits one
commit per source through the register. The rules of the wiki are in wiki/SCHEMA.md (maintained by the human);
the technical format is in app/templates/README.md (copied to wiki/README.md).

Internal HTTP interface, only reachable inside the Docker network: there is deliberately NO nginx route.

  GET  /health            healthy / warning / unhealthy
  GET  /status            sources in work, counters, backlog settings
  POST /ingest/{id}       ingest one source now (sample, error search), also while the backlog is locked
  POST /rebuild/reset     discard the wiki (except SCHEMA.md and README.md) for a rebuild from `wiki`
  POST /lint              start the wiki lint now (?mechanical_only=true: without the LLM part), PROJ-130
  GET  /lint/status       last run of the lint (time, status, counts), next planned start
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

from .config import Settings
from .lint import AlreadyRunning, LintScheduler, LintState, Linter
from .llm import LlmClient
from .registry import RegistryClient, RegistryError, RegistryUnavailable
from .store import StageState, WikiStore
from .worker import Worker

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
logger = logging.getLogger("alice-wiki-ingest")
SOURCE_ID = re.compile(r"^[a-z0-9]{12}$")


@asynccontextmanager
async def lifespan(app: FastAPI):
    s = Settings.from_env()
    if not s.postgres_dsn:
        raise RuntimeError("POSTGRES_DSN is not set")
    if not s.gateway_key:
        logger.warning("LLM_GATEWAY_KEY is not set: the gateway will reject the calls")
    registry = RegistryClient(s.registry_url, s.registry_timeout_seconds)
    llm = LlmClient(s.gateway_url, s.gateway_key, s.model, s.llm_timeout_seconds, s.max_tokens)
    store = WikiStore(registry, s.language)
    state = StageState(s.postgres_dsn)
    worker = Worker(s, registry, store, llm, state)
    lint_llm = LlmClient(s.gateway_url, s.lint_gateway_key or s.gateway_key, s.model, s.lint_llm_timeout_seconds,
                         s.max_tokens)
    linter = Linter(s, store, registry, lint_llm, LintState(state))
    app.state.worker, app.state.linter = worker, linter
    logger.info("Wiki stage started (language %s, concurrency %d, backlog %s, window %s, register %s)", s.language,
                s.concurrency, "released" if s.backlog_released else "locked", s.backlog_window, s.registry_url)
    loop = asyncio.create_task(worker.run())
    schedule = asyncio.create_task(LintScheduler(linter, s).loop()) if s.lint_enabled else None
    try:
        yield
    finally:
        loop.cancel()
        if schedule:
            schedule.cancel()
        if linter.task:
            linter.task.cancel()
        await lint_llm.close()
        await worker.stop()
        await registry.close()
        await llm.close()
        await state.close()


app = FastAPI(title="alice-wiki-ingest", version="1.0.0", lifespan=lifespan)


def _worker(request: Request) -> Worker:
    return request.app.state.worker


@app.get("/health")
async def health(request: Request):
    worker = _worker(request)
    errors, warnings = worker.health()
    lint_errors, lint_warnings = request.app.state.linter.health()
    errors, warnings = errors + lint_errors, warnings + lint_warnings
    status = "unhealthy" if errors else ("warning" if warnings else "healthy")
    return JSONResponse(status_code=503 if errors else 200,
                        content={"status": status, "active": len(worker.active), "errors": errors,
                                 "warnings": warnings})


@app.get("/status")
async def status(request: Request):
    w = _worker(request)
    now = time.time()
    active = [{"source_id": a["source_id"], "kind": a.get("kind"), "title": a.get("title"),
               "progress": a.get("progress"), "backlog": a.get("backlog"),
               "since": datetime.fromtimestamp(a["started"], timezone.utc).isoformat(),
               "seconds": round(now - a["started"])} for a in w.active.values()]
    return {"concurrency": w.s.concurrency, "language": w.s.language, "backlog_released": w.s.backlog_released,
            "backlog_window": w.s.backlog_window, "in_window": w.s.in_window(),
            "backlog_before": w.cutoff.isoformat() if w.cutoff else None, "pages": len(w.store.pages),
            "active": active, "counts": w.stats}


@app.post("/ingest/{source_id}")
async def ingest_one(source_id: str, request: Request):
    if not SOURCE_ID.match(source_id):
        raise HTTPException(status_code=422, detail="ungültige Quell-id")
    try:
        res = await _worker(request).trigger(source_id)
    except RegistryUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from None
    except RegistryError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from None
    if not res["started"]:
        raise HTTPException(status_code=409, detail=res["reason"])
    return res


@app.post("/rebuild/reset")
async def rebuild_reset(request: Request):
    try:
        return await _worker(request).reset()
    except (RegistryUnavailable, RegistryError) as exc:
        raise HTTPException(status_code=503, detail=f"Wiki nicht änderbar: {exc}") from None


@app.post("/lint")
async def lint_now(request: Request, mechanical_only: bool = False):
    """Single trigger (AK-3); a second run does not start while one is going (AK-2)."""
    try:
        request.app.state.linter.start(mechanical_only)
    except AlreadyRunning as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    return JSONResponse(status_code=202, content={"started": True, "mechanical_only": mechanical_only})


@app.get("/lint/status")
async def lint_status(request: Request):
    return await request.app.state.linter.status()
