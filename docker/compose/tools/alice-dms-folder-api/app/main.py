"""
alice-dms-folder-api — WebApp API for the watched NAS folders (PROJ-139).

nginx proxies /api/dms/folders[/browse] -> alice-dms-folder-api:8027 as /dms/folders[/browse].
Admin only (RS256 JWT, role claim). Errors are {"error": "<code>"}; the WebApp translates the codes.

  GET    /dms/folders          {folders: [...]} sorted by path (per segment, case-insensitive)
  POST   /dms/folders          {path, description?} -> 201 folder
  PUT    /dms/folders          {id, path?, description?, enabled?} -> 200 folder
  DELETE /dms/folders?id=      -> 204 (NAS files untouched)
  GET    /dms/folders/browse   ?path=&excludeFolderId=  direct subfolders with conflict hints
  GET    /health
"""
from __future__ import annotations

import asyncio
import logging
import os
import sys
from contextlib import asynccontextmanager

import asyncpg
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, Response

from . import db
from .auth import load_public_key, require_admin
from .paths import MOUNT, PathError, browse_path, conflict_type, validate_folder_path

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("alice-dms-folder-api")

BROWSE_TIMEOUT = float(os.environ.get("BROWSE_TIMEOUT", "10"))
MAX_ID = 2**31 - 1

try:
    load_public_key()
except Exception as _exc:  # fail fast like the other Alice services
    logger.critical("JWT public key load failed on startup: %s", _exc)
    sys.exit(1)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await db.init_pool()
    try:
        yield
    finally:
        await db.close_pool()


app = FastAPI(title="alice-dms-folder-api", version="1.0.0", lifespan=lifespan)


def _err(code: str, status: int) -> JSONResponse:
    return JSONResponse({"error": code}, status_code=status)


@app.exception_handler(HTTPException)
async def _http_error(request: Request, exc: HTTPException) -> JSONResponse:
    return _err(str(exc.detail), exc.status_code)


@app.exception_handler(asyncpg.PostgresError)
@app.exception_handler(OSError)
@app.exception_handler(RuntimeError)
async def _db_unavailable(request: Request, exc: Exception) -> JSONResponse:
    logger.error("Database error on %s: %s", request.url.path, exc)  # never sent to the client
    return _err("database_unavailable", 503)


def _folder_id(value) -> int | None:
    """Positive int32 from a JSON number or a query string; None otherwise."""
    if isinstance(value, bool):
        return None
    if isinstance(value, str) and value.isascii() and value.isdigit():
        value = int(value)
    if isinstance(value, int) and 0 < value <= MAX_ID:
        return value
    return None


async def _json_object(request: Request) -> dict | None:
    try:
        body = await request.json()
    except ValueError:
        return None
    return body if isinstance(body, dict) else None


def _description(value) -> str | None:
    """Trimmed description; empty -> None. Raises ValueError for non-strings."""
    if value is None:
        return None
    if not isinstance(value, str) or "\x00" in value:
        raise ValueError
    return value.strip() or None


@app.get("/health")
async def health():
    if not await db.healthy():
        return JSONResponse({"status": "unhealthy", "reason": "database"}, status_code=503)
    return {"status": "healthy"}


@app.get("/dms/folders", dependencies=[Depends(require_admin)])
async def list_folders():
    return {"folders": await db.list_folders()}


@app.post("/dms/folders", dependencies=[Depends(require_admin)])
async def create_folder(request: Request):
    body = await _json_object(request)
    if body is None:
        return _err("invalid_body", 400)
    try:
        path = validate_folder_path(body.get("path"))
        description = _description(body.get("description"))
    except PathError as e:
        return _err(e.code, 400)
    except ValueError:
        return _err("invalid_body", 400)
    # suggested_type from an old cached frontend is ignored (EC-7)
    folder = await db.create_folder(path, description)
    if folder is None:
        return _err("path_exists", 409)
    return JSONResponse(folder, status_code=201)


@app.put("/dms/folders", dependencies=[Depends(require_admin)])
async def update_folder(request: Request):
    body = await _json_object(request)
    if body is None:
        return _err("invalid_body", 400)
    folder_id = _folder_id(body.get("id"))
    if folder_id is None:
        return _err("invalid_id", 400)
    fields: dict = {}
    try:
        if "path" in body:
            fields["path"] = validate_folder_path(body["path"])
        if "description" in body:
            fields["description"] = _description(body["description"])
        if "enabled" in body:
            if not isinstance(body["enabled"], bool):
                return _err("invalid_body", 400)
            fields["enabled"] = body["enabled"]
    except PathError as e:
        return _err(e.code, 400)
    except ValueError:
        return _err("invalid_body", 400)
    if not fields:
        return _err("no_fields", 400)
    status, folder = await db.update_folder(folder_id, fields)
    if status == "not_found":
        return _err("folder_not_found", 404)
    if status == "exists":
        return _err("path_exists", 409)
    return folder


@app.delete("/dms/folders", dependencies=[Depends(require_admin)])
async def delete_folder(request: Request):
    folder_id = _folder_id(request.query_params.get("id"))
    if folder_id is None:
        return _err("invalid_id", 400)
    if not await db.delete_folder(folder_id):
        return _err("folder_not_found", 404)
    return Response(status_code=204)


def _scan(path: str) -> list[tuple[str, str]]:
    """Direct subfolders (name, path); symlinks and non-UTF-8 names are left out."""
    out = []
    with os.scandir(path) as it:
        for entry in it:
            try:
                entry.name.encode("utf-8")
                if entry.is_dir(follow_symlinks=False):
                    out.append((entry.name, f"{path.rstrip('/')}/{entry.name}"))
            except UnicodeEncodeError:
                continue  # EC-5
    out.sort(key=lambda e: e[0])
    return out


@app.get("/dms/folders/browse", dependencies=[Depends(require_admin)])
async def browse(request: Request):
    try:
        path = browse_path(request.query_params.get("path"))
    except PathError as e:
        return _err(e.code, 400)  # nothing is read
    exclude = _folder_id(request.query_params.get("excludeFolderId"))
    try:
        subdirs = await asyncio.wait_for(asyncio.to_thread(_scan, path), timeout=BROWSE_TIMEOUT)
    except asyncio.TimeoutError:
        return _err("nas_unreachable", 503)
    except (FileNotFoundError, NotADirectoryError):
        return _err("path_not_found", 404)
    except PermissionError:
        return _err("path_not_readable", 503)
    except OSError as exc:
        logger.warning("Browsing %s failed: %s", path, exc)
        return _err("nas_unreachable", 503)
    active = await db.active_paths(exclude)
    return {
        "path": path,
        "conflictType": None if path == MOUNT else conflict_type(path, active),
        "entries": [
            {"name": n, "path": p, "conflictType": conflict_type(p, active)} for n, p in subdirs
        ],
    }
