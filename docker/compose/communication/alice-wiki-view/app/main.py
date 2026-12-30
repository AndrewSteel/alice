"""
alice-wiki-view — read-only interface of the WebApp to the LLM wiki (PROJ-131).

Reached by nginx under /api/wiki/ → /wiki/... Every route except /health needs an active user with the role
admin or haushalt (JWT + role from alice.users): 401 without/invalid token, 403 otherwise.

  GET /health
  GET /wiki/tree                 folders with page counts, start page, report date
  GET /wiki/pages/{id}           page view (merged ids resolve to the remaining page; idx-start = start page)
  GET /wiki/lint                 the report LINT.md as a page view
  GET /wiki/search?q=            title, alias, identifier and full text
  GET /wiki/sources/{id}?offset= source panel: head from the register, details from alice-search-tools
  POST /internal/tools/{wiki_search|wiki_read_page}   agent tools (PROJ-132), Docker network only, no nginx route
Nothing here writes to the wiki, the repo or a source.
"""
from __future__ import annotations

import asyncio
import logging
import re
from contextlib import asynccontextmanager

import asyncpg
from fastapi import Depends, FastAPI, Header, Query, Request
from fastapi.responses import JSONResponse

from . import wiki as W
from .auth import Auth, Forbidden, Unauthorized
from .config import Settings
from .tools import WikiTools
from .upstream import Registry, SearchTools
from .wiki import Unavailable

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("alice-wiki-view")
logging.getLogger("httpx").setLevel(logging.WARNING)

SOURCE_SQL = (
    "SELECT s.id, s.kind, s.title, s.deleted, s.path, s.repo_error IS NOT NULL AS locked, "
    "COALESCE(d.document_date::timestamptz, s.modified, s.captured)::date AS date "
    "FROM alice.sources s LEFT JOIN alice.doc_documents d ON d.id = s.id WHERE s.id = ANY($1::text[])")


class Service:
    def __init__(self, settings: Settings, pool, registry, search_tools):
        self.s = settings
        self.pool = pool
        self.registry = registry
        self.search = search_tools
        self.auth = Auth(settings.jwt_public_key_path)
        self.cache = W.WikiCache(registry, settings.max_age_seconds)
        self.tools = WikiTools(self.cache, pool, settings.tool_max_chars, settings.result_max_chars)

    async def source_meta(self, ids: list[str]) -> dict | None:
        """{id: {kind, title, date, deleted}} for known sources; None if the database cannot be reached."""
        if not ids:
            return {}
        try:
            rows = await self.pool.fetch(SOURCE_SQL, ids)
        except (asyncpg.PostgresError, OSError):
            return None
        return {r["id"]: {"kind": r["kind"], "title": r["title"], "deleted": r["deleted"],
                          "date": r["date"].isoformat() if r["date"] else None} for r in rows}


async def _background(svc: Service):
    while True:
        try:
            await svc.cache.refresh()
        except Unavailable as exc:
            logger.warning("Wiki refresh failed: %s", exc)
        except Exception:
            logger.exception("Wiki refresh failed")
        await asyncio.sleep(svc.s.refresh_seconds)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = Settings.from_env()
    if not settings.postgres_dsn:
        raise RuntimeError("POSTGRES_DSN is not set")
    pool = await asyncpg.create_pool(dsn=settings.postgres_dsn, min_size=1, max_size=10)
    registry = Registry(settings.registry_url, settings.http_timeout_seconds)
    search = SearchTools(settings.search_tools_url, settings.http_timeout_seconds)
    app.state.svc = Service(settings, pool, registry, search)
    task = asyncio.create_task(_background(app.state.svc))  # warm cache, keeps it fresh
    try:
        yield
    finally:
        task.cancel()
        await registry.close()
        await search.close()
        await pool.close()


app = FastAPI(title="alice-wiki-view", version="1.0.0", lifespan=lifespan)


def _svc(request: Request) -> Service:
    return request.app.state.svc


def _error(status: int, code: str, detail: str, **extra) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": code, "detail": detail, **extra})


@app.exception_handler(Unauthorized)
async def _unauth(_, exc):
    return _error(401, "unauthorized", str(exc))


@app.exception_handler(Forbidden)
async def _forbidden(_, exc):
    return _error(403, "forbidden", str(exc))


@app.exception_handler(Unavailable)
async def _unavailable(_, exc):
    return _error(503, "service_unavailable", str(exc))


@app.exception_handler(asyncpg.PostgresError)
@app.exception_handler(OSError)
async def _db(_, exc):
    logger.warning("database error: %s", exc.__class__.__name__)
    return _error(503, "service_unavailable", "Datenbank nicht erreichbar")


async def reader(request: Request, authorization: str | None = Header(default=None)) -> dict:
    svc = _svc(request)
    return await svc.auth.reader(svc.pool, authorization)


@app.get("/health")
async def health():
    return {"status": "healthy"}


@app.get("/wiki/tree")
async def tree(request: Request, _user: dict = Depends(reader)):
    svc = _svc(request)
    snap = await svc.cache.get()
    t = snap.tree()
    return {**t, "start": W.START_ID, "lint": W.lint_info(snap.lint, svc.s.lint_stale_hours)}


async def _view(svc: Service, snap: W.Snapshot, title: str, body: str, extra_sources: list[str] | None = None) -> dict:
    sections = W.parse_body(body)
    src_ids = list(dict.fromkeys([*W.source_ids_of(body), *(extra_sources or [])]))
    meta = await svc.source_meta(src_ids)
    return {"title": title, "sections": sections, "links": W.link_table(snap, body),
            "sources": src_ids, "source_meta": meta or {}, "source_meta_ok": meta is not None}


@app.get("/wiki/pages/{page_id}")
async def page(page_id: str, request: Request, _user: dict = Depends(reader)):
    svc = _svc(request)
    snap = await svc.cache.get()
    if not W.URL_ID.match(page_id):
        return _error(404, "not_found", "Seite nicht gefunden")
    target = snap.resolve(page_id)
    merged_from = page_id if target and target != page_id else None
    if target is None:
        synth = W.synthesized_index(snap, page_id)
        if synth is None:
            return _error(404, "not_found", "Seite nicht gefunden")
        view = await _view(svc, snap, synth["title"], "\n".join(["## ", *synth["lines"]]) if synth["lines"] else "")
        return {**view, "id": page_id, "type": "index", "aliases": [], "source_count": 0, "backlinks": [],
                "broken": None, "merged_from": None, "synthesized": True, "folder": None if synth["start"]
                else page_id[4:]}
    e = snap.entries[target]
    if e.broken:
        return {"id": e.id, "type": e.type, "title": e.title, "aliases": [], "broken": e.broken, "raw": e.body,
                "sections": [], "links": {}, "sources": [], "source_meta": {}, "source_meta_ok": True,
                "source_count": 0, "backlinks": [], "merged_from": None}
    view = await _view(svc, snap, e.title, e.body, e.sources)
    # the "sources" of the frontmatter and the links on the page together
    return {**view, "id": e.id, "type": e.type, "aliases": e.aliases, "source_count": len(view["sources"]),
            "broken": None, "backlinks": snap.backlinks(e.id), "merged_from": merged_from,
            "folder": W.TYPES.get(e.type)}


@app.get("/wiki/lint")
async def lint(request: Request, _user: dict = Depends(reader)):
    svc = _svc(request)
    snap = await svc.cache.get()
    info = W.lint_info(snap.lint, svc.s.lint_stale_hours)
    if snap.lint is None:
        return {**info, "sections": [], "links": {}, "sources": [], "source_meta": {}, "source_meta_ok": True,
                "title": None}
    view = await _view(svc, snap, "", snap.lint)
    m = re.match(r"# (.+)", snap.lint)
    view["title"] = m.group(1).strip() if m else None
    return {**info, **view}


@app.get("/wiki/search")
async def search(request: Request, q: str = Query("", max_length=200), _user: dict = Depends(reader)):
    svc = _svc(request)
    snap = await svc.cache.get()
    return {"query": q, **snap.search(q, svc.s.search_limit)}


@app.get("/wiki/sources/{source_id}")
async def source(source_id: str, request: Request, offset: int = Query(0, ge=0), user: dict = Depends(reader)):
    svc = _svc(request)
    if not W.SOURCE_ID.match(source_id):
        return _error(404, "not_found", "Quelle nicht gefunden")
    meta = await svc.source_meta([source_id])
    head = None
    if meta is not None:
        row = await svc.pool.fetchrow("SELECT path FROM alice.sources WHERE id = $1", source_id)
        if source_id not in meta:
            return _error(404, "not_found", "Quelle nicht gefunden")
        head = {"source_id": source_id, **meta[source_id], "path": row["path"] if row else None}
    details = await svc.search.details(user["id"], source_id, offset)
    err = details.get("error")
    if err in ("not_found",):
        return _error(404, "not_found", "Quelle nicht gefunden")
    if err == "deleted":
        return {"head": head, "deleted": True, "details": None}
    if err:
        return _error(503, "service_unavailable", str(details.get("message") or err))
    # titles of attachments / parent mails for the links in the panel
    related = [a.get("source_id") for a in details.get("attachments") or []] + \
              [p.get("source_id") for p in details.get("parent_mails") or []]
    rel_meta = await svc.source_meta([r for r in related if r and W.SOURCE_ID.match(r)]) or {}
    return {"head": head, "deleted": bool(head and head["deleted"]), "details": details, "related": rel_meta}


@app.post("/internal/tools/{tool}")
async def run_tool(tool: str, request: Request):
    """Agent tools (PROJ-132), called by alice-agent: {"user_id": ..., "arguments": {...}}. No nginx route;
    the role is read fresh from the database on every call."""
    try:
        body = await request.json()
    except Exception:
        return JSONResponse(status_code=400, content={"error": "invalid_parameter", "message": "JSON erwartet"})
    body = body if isinstance(body, dict) else {}
    return await _svc(request).tools.call(tool, str(body.get("user_id") or ""), body.get("arguments") or {})
