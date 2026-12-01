"""alice-search-tools — read-only search and read tools of the household archive (PROJ-128)."""
from __future__ import annotations

import logging
import os
import re
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Header, Request
from fastapi.responses import FileResponse, JSONResponse

from . import auth
from .config import Settings
from .details import Details
from .errors import AccessDenied, InvalidParameter, ToolError, Unavailable
from .register import Registry
from .search import Searcher
from .store import Store
from .structured import Structured
from .weaviate import Weaviate

logger = logging.getLogger("alice-search-tools")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
SOURCE_ID = re.compile(r"^[a-z0-9]{12}$")


class App:
    """Wires the backends; tests build it with fakes."""

    def __init__(self, settings: Settings, store, weaviate, registry):
        self.settings = settings
        self.store = store
        self.weaviate = weaviate
        self.registry = registry
        self.jwt = auth.Jwt(settings.jwt_public_key_path)
        self.searcher = Searcher(settings, weaviate, store)
        self.details = Details(settings, weaviate, store, registry)
        self.structured = Structured(settings, store, self.searcher)
        self.tools = {
            "search_documents": self.searcher.documents,
            "search_emails": self.searcher.emails,
            "search_images": self.searcher.images,
            "get_source_details": self.details.get,
            "query_bookings": self.structured.bookings,
            "query_statements": self.structured.statements,
            "query_invoices": self.structured.invoices,
            "query_contracts": self.structured.contracts,
            "query_securities": self.structured.securities,
            "query_documents": self.structured.documents,
        }

    async def call(self, tool: str, user_id: str, args: dict) -> dict:
        """Run a tool. Always a dict; failures are explicit error results (never an empty list)."""
        handler = self.tools.get(tool)
        if handler is None:
            return {"error": "unknown_tool", "message": f"Unbekanntes Tool: {tool}"}
        if not isinstance(args, dict):
            return InvalidParameter("arguments", args, "Objekt erwartet").result()
        if not await auth.archive_allowed(self.store, str(user_id or "")):
            return AccessDenied("Keine Berechtigung für Dokumente, Bilder und E-Mails. "
                                "Lehne die Anfrage freundlich ab, ohne Inhalte zu nennen.").result()
        try:
            return await handler(str(user_id), args)
        except ToolError as exc:
            return exc.result()
        except Exception:
            logger.exception("Tool %s failed", tool)
            return Unavailable("Die Suche ist gerade nicht verfügbar (interner Fehler).").result()


@asynccontextmanager
async def lifespan(app: FastAPI):
    s = Settings.from_env()
    store = await Store.connect(s.postgres_dsn, s.db_timeout)
    weaviate = Weaviate(s.weaviate_url, s.weaviate_timeout, alpha=s.alpha)
    registry = Registry(s.registry_url, s.registry_timeout)
    app.state.core = App(s, store, weaviate, registry)
    yield
    await weaviate.close()
    await registry.close()
    await store.close()


app = FastAPI(title="alice-search-tools", lifespan=lifespan)


def core(request: Request) -> App:
    return request.app.state.core


@app.get("/health")
async def health(request: Request):
    c = core(request)
    problems = []
    try:
        await c.store.fetchval("SELECT 1")
    except Exception:
        problems.append("PostgreSQL nicht erreichbar")
    try:
        await c.weaviate.ping()
    except Exception:
        problems.append("Weaviate nicht erreichbar")
    body = {"status": "unhealthy" if problems else "healthy", "reasons": problems}
    return JSONResponse(status_code=503 if problems else 200, content=body)


@app.post("/internal/tools/{tool}")
async def run_tool(tool: str, request: Request):
    """Called by alice-chat-stream over the Docker network: {"user_id": ..., "arguments": {...}}."""
    try:
        body = await request.json()
    except Exception:
        return JSONResponse(status_code=400, content={"error": "invalid_parameter", "message": "JSON erwartet"})
    t0 = time.monotonic()
    result = await core(request).call(tool, (body or {}).get("user_id") or "", (body or {}).get("arguments") or {})
    logger.info("tool=%s ms=%d error=%s", tool, (time.monotonic() - t0) * 1000, result.get("error"))
    return result


@app.get("/thumbnail/{source_id}")
async def thumbnail(source_id: str, request: Request, authorization: str | None = Header(default=None)):
    """Thumbnail by source id: only with a valid login and the role admin/haushalt (AK-5)."""
    c = core(request)
    try:
        user_id = c.jwt.user_id(authorization)
    except RuntimeError:
        return JSONResponse(status_code=503, content={"error": "auth_not_configured"})
    if not user_id:
        return JSONResponse(status_code=401, content={"error": auth.NOT_SIGNED_IN})
    if not await auth.archive_allowed(c.store, user_id):
        return JSONResponse(status_code=403, content={"error": auth.FORBIDDEN})
    if not SOURCE_ID.match(source_id):
        return JSONResponse(status_code=404, content={"error": "not_found"})
    path = os.path.join(c.settings.thumbnail_dir, f"{source_id}.jpg")
    if not os.path.isfile(path):
        return JSONResponse(status_code=404, content={"error": "not_found"})
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=300"})
