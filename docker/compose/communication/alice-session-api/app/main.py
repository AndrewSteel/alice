"""
alice-session-api — WebApp session API + nightly session cleanup (PROJ-138).

nginx proxies /api/sessions[/messages] -> alice-session-api:8026 as /sessions[/messages].

  GET    /sessions             own sessions (llm / NULL type), newest activity first
  GET    /sessions/messages    ?session_id=  messages incl. stored agent steps
  PATCH  /sessions             {session_id, title}  rename (last_activity unchanged)
  DELETE /sessions             ?session_id=  delete incl. messages (204)
  GET    /health
"""
from __future__ import annotations

import asyncio
import logging
import sys
import time
import uuid
from contextlib import asynccontextmanager

import asyncpg
from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse, Response

from . import cleanup, db
from .auth import load_public_key, verify

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("alice-session-api")

try:
    load_public_key()
except Exception as _exc:  # fail fast like the other Alice services
    logger.critical("JWT public key load failed on startup: %s", _exc)
    sys.exit(1)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await db.init_pool()
    task = asyncio.create_task(cleanup.loop())
    cleanup.last_beat = time.monotonic()
    try:
        yield
    finally:
        task.cancel()
        await db.close_pool()


app = FastAPI(title="alice-session-api", version="1.0.0", lifespan=lifespan)


@app.exception_handler(asyncpg.PostgresError)
@app.exception_handler(OSError)
@app.exception_handler(RuntimeError)
async def _db_unavailable(request: Request, exc: Exception) -> JSONResponse:
    logger.error("Database error on %s: %s", request.url.path, exc)
    return JSONResponse({"error": "Service unavailable"}, status_code=503)


def _forbidden() -> JSONResponse:
    return JSONResponse({"error": "Forbidden"}, status_code=403)


def _bad_request() -> JSONResponse:
    return JSONResponse({"error": "Bad request"}, status_code=400)


def _session_id(value) -> str | None:
    """Canonical UUID text, or None if missing / not a UUID."""
    try:
        return str(uuid.UUID(str(value))) if isinstance(value, str) else None
    except ValueError:
        return None


@app.get("/health")
async def health():
    if not await db.healthy():
        return JSONResponse({"status": "unhealthy", "reason": "database"}, status_code=503)
    if time.monotonic() - cleanup.last_beat > 180:
        return JSONResponse({"status": "unhealthy", "reason": "cleanup scheduler"}, status_code=503)
    return {"status": "healthy"}


@app.get("/sessions")
async def list_sessions(user_id: str = Depends(verify)):
    return {"sessions": await db.list_sessions(user_id)}


@app.get("/sessions/messages")
async def get_messages(request: Request, user_id: str = Depends(verify)):
    sid = _session_id(request.query_params.get("session_id"))
    if sid is None:
        return _bad_request()
    if not await db.is_owner(sid, user_id):
        return _forbidden()
    return {"messages": await db.get_messages(sid)}


@app.patch("/sessions")
async def rename_session(request: Request, user_id: str = Depends(verify)):
    try:
        body = await request.json()
    except ValueError:
        return _bad_request()
    if not isinstance(body, dict):
        return _bad_request()
    sid = _session_id(body.get("session_id"))
    if sid is None:
        return _bad_request()
    title = str(body.get("title") or "")[:255]
    if not await db.rename_session(sid, user_id, title):
        return _forbidden()
    return {"ok": True}


@app.delete("/sessions")
async def delete_session(request: Request, user_id: str = Depends(verify)):
    sid = _session_id(request.query_params.get("session_id"))
    if sid is None:
        return _bad_request()
    if not await db.delete_session(sid, user_id):
        return _forbidden()
    return Response(status_code=204)
