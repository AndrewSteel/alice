"""
alice-mailbox-api — mailbox management of the WebApp (PROJ-140).

nginx proxies /api/mail/mailboxes -> alice-mailbox-api:8027 as /mailboxes.

  GET    /mailboxes        admin: all fields; haushalt: name, status, last_error, mails_indexed, last_synced_at
  POST   /mailboxes        admin: connection test first, then save (201)
  PUT    /mailboxes        admin: {id, ...fields}; test only when credentials really change
  DELETE /mailboxes?id=    admin: deletes the mailbox row only (204)
  GET    /health

Errors are always {"error": "<code>"}; the WebApp translates the codes.
"""
from __future__ import annotations

import datetime as dt
import logging
import sys
import uuid
from contextlib import asynccontextmanager

import asyncpg
from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse, Response
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import crypto, db
from .auth import User, load_public_key, verify
from .imapcheck import CODES, ConnectionTestFailed, test_connection

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("alice-mailbox-api")

try:
    load_public_key()
except Exception as _exc:  # fail fast like the other Alice services
    logger.critical("JWT public key load failed on startup: %s", _exc.__class__.__name__)
    sys.exit(1)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await db.init_pool()
    try:
        yield
    finally:
        await db.close_pool()


app = FastAPI(title="alice-mailbox-api", version="1.0.0", lifespan=lifespan)


class ApiError(Exception):
    def __init__(self, status: int, code: str):
        self.status, self.code = status, code


def _err(status: int, code: str) -> JSONResponse:
    return JSONResponse({"error": code}, status_code=status)


@app.exception_handler(ApiError)
async def _api_error(request: Request, exc: ApiError) -> JSONResponse:
    return _err(exc.status, exc.code)


@app.exception_handler(StarletteHTTPException)
async def _http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    code = {401: "unauthorized", 404: "not_found", 405: "method_not_allowed", 503: "auth_unavailable"}.get(
        exc.status_code, "request_failed")
    return _err(exc.status_code, code)


@app.exception_handler(asyncpg.PostgresError)
@app.exception_handler(OSError)
@app.exception_handler(RuntimeError)
async def _db_unavailable(request: Request, exc: Exception) -> JSONResponse:
    logger.error("Database error on %s: %s", request.url.path, exc.__class__.__name__)
    return _err(503, "database_unavailable")


# ---------------------------------------------------------------- helpers
LIMITS = {"display_name": 255, "imap_host": 255, "imap_username": 255}
REQUIRED = {"display_name": "display_name_required", "imap_host": "imap_host_required",
            "imap_username": "imap_username_required"}
HOUSEHOLD_FIELDS = ("id", "display_name", "status", "last_error", "mails_indexed", "last_synced_at")
DEFAULTS = {"imap_port": 993, "ssl_enabled": True, "sync_interval": 15, "start_date": None}


def _require_admin(user: User) -> None:
    if user.role != "admin":
        raise ApiError(403, "forbidden")


def _mailbox_id(value) -> str:
    try:
        return str(uuid.UUID(value)) if isinstance(value, str) else _bad_id()
    except ValueError:
        return _bad_id()


def _bad_id():
    raise ApiError(400, "invalid_id")


async def _body(request: Request) -> dict:
    try:
        body = await request.json()
    except ValueError:
        raise ApiError(400, "invalid_request")
    if not isinstance(body, dict):
        raise ApiError(400, "invalid_request")
    return body


def _is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _validate(body: dict, create: bool) -> tuple[dict, str | None]:
    """Validated fields (trimmed) and the new password (None = not sent / empty). Raises ApiError 400.
    create: required fields must be present, defaults fill the rest (AK-9–11). Otherwise only sent fields count."""
    f: dict = {}
    for key in ("display_name", "imap_host", "imap_username"):
        if key in body or create:
            v = body.get(key)
            v = v.strip() if isinstance(v, str) else ""
            if not v:
                raise ApiError(400, REQUIRED[key])
            f[key] = v
    password = body.get("password")
    if create and (not isinstance(password, str) or not password):
        raise ApiError(400, "password_required")
    password = password if isinstance(password, str) and password else None
    for key, limit in LIMITS.items():
        if key in f and len(f[key]) > limit:
            raise ApiError(400, "field_too_long")
    if "imap_port" in body or create:
        v = DEFAULTS["imap_port"] if (create and body.get("imap_port") is None) else body.get("imap_port")
        if not _is_int(v) or not 1 <= v <= 65535:
            raise ApiError(400, "invalid_port")
        f["imap_port"] = v
    if "sync_interval" in body or create:
        v = DEFAULTS["sync_interval"] if (create and body.get("sync_interval") is None) else body.get("sync_interval")
        if not _is_int(v) or not 1 <= v <= 1440:
            raise ApiError(400, "invalid_sync_interval")
        f["sync_interval"] = v
    if "start_date" in body or create:
        v = body.get("start_date")
        if v is None or v == "":
            f["start_date"] = None
        else:
            try:
                f["start_date"] = dt.date.fromisoformat(v) if isinstance(v, str) and len(v) == 10 else _bad_date()
            except ValueError:
                _bad_date()
    if "ssl_enabled" in body or create:
        v = DEFAULTS["ssl_enabled"] if (create and body.get("ssl_enabled") is None) else body.get("ssl_enabled")
        if not isinstance(v, bool):
            raise ApiError(400, "invalid_request")
        f["ssl_enabled"] = v
    return f, password


def _bad_date():
    raise ApiError(400, "invalid_start_date")


async def _check(host: str, port: int, use_ssl: bool, username: str, password: str) -> None:
    try:
        await test_connection(host, port, use_ssl, username, password)
    except ConnectionTestFailed as exc:
        raise ApiError(422, exc.code)


def _need_key() -> None:
    if not crypto.key_available():
        raise ApiError(503, "encryption_unavailable")


# ---------------------------------------------------------------- routes
@app.get("/health")
async def health():
    if not await db.healthy():
        return JSONResponse({"status": "unhealthy", "reason": "database"}, status_code=503)
    return {"status": "healthy"}


@app.get("/mailboxes")
async def list_mailboxes(user: User = Depends(verify)):
    if user.role not in ("admin", "haushalt"):
        raise ApiError(403, "forbidden")
    rows = await db.list_mailboxes()
    if user.role == "admin":
        return {"mailboxes": rows}
    out = []
    for r in rows:
        r = {k: r[k] for k in HOUSEHOLD_FIELDS}
        if r["last_error"] is not None and r["last_error"] not in CODES:
            r["last_error"] = "imap_error"  # an old sentence may contain the host name (AK-3)
        out.append(r)
    return {"mailboxes": out}


@app.post("/mailboxes", status_code=201)
async def create_mailbox(request: Request, user: User = Depends(verify)):
    _require_admin(user)
    f, password = _validate(await _body(request), create=True)
    if await db.exists_duplicate(f["imap_host"], f["imap_username"], None):
        raise ApiError(409, "mailbox_exists")
    _need_key()
    await _check(f["imap_host"], f["imap_port"], f["ssl_enabled"], f["imap_username"], password)
    try:
        return await db.insert_mailbox(user.id, f, crypto.encrypt_password(password))
    except db.Duplicate:
        raise ApiError(409, "mailbox_exists")


@app.put("/mailboxes")
async def update_mailbox(request: Request, user: User = Depends(verify)):
    _require_admin(user)
    body = await _body(request)
    mid = _mailbox_id(body.get("id"))
    f, password = _validate(body, create=False)
    if not f and password is None:
        raise ApiError(400, "no_fields")
    stored = await db.get_mailbox(mid)
    if stored is None:
        raise ApiError(404, "mailbox_not_found")
    # Only really changed fields count (the WebApp sends all fields).
    f = {k: v for k, v in f.items() if (v.isoformat() if isinstance(v, dt.date) else v) != stored[k]}
    creds = {"imap_host", "imap_port", "imap_username", "ssl_enabled"} & f.keys()
    creds_changed = bool(creds) or password is not None
    if {"imap_host", "imap_username"} & f.keys():
        if await db.exists_duplicate(f.get("imap_host", stored["imap_host"]),
                                     f.get("imap_username", stored["imap_username"]), mid):
            raise ApiError(409, "mailbox_exists")
    password_enc = None
    if creds_changed:
        _need_key()
        if password is None:
            try:
                password = crypto.decrypt_password(stored["password_enc"])
            except crypto.DecryptError:
                raise ApiError(422, "password_unreadable")
        else:
            password_enc = crypto.encrypt_password(password)
        await _check(f.get("imap_host", stored["imap_host"]), f.get("imap_port", stored["imap_port"]),
                     f.get("ssl_enabled", stored["ssl_enabled"]), f.get("imap_username", stored["imap_username"]),
                     password)
    try:
        return await db.update_mailbox(mid, f, password_enc, creds_changed, creds_changed or "start_date" in f)
    except db.NotFound:
        raise ApiError(404, "mailbox_not_found")
    except db.Duplicate:
        raise ApiError(409, "mailbox_exists")


@app.delete("/mailboxes")
async def delete_mailbox(request: Request, user: User = Depends(verify)):
    _require_admin(user)
    mid = _mailbox_id(request.query_params.get("id"))
    if not await db.delete_mailbox(mid):
        raise ApiError(404, "mailbox_not_found")
    return Response(status_code=204)
