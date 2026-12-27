"""alice-quote-service (PROJ-178): neutral current / closing prices for internal callers."""
from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from datetime import date

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from .isin import is_valid_isin
from .providers import create_provider
from .service import CloseResult, CurrentResult, QuoteService
from .store import PgStore

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

MAX_ISINS = 100
MAX_DATES = 50


class BadRequest(Exception):
    def __init__(self, code: str):
        self.code = code


def create_app(service: QuoteService | None = None) -> FastAPI:
    store = None

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        nonlocal store
        if service is None:
            store = PgStore(os.environ.get("POSTGRES_DSN", ""))
            app.state.service = QuoteService(
                create_provider(), store,
                cache_seconds=int(os.environ.get("QUOTE_CACHE_SECONDS", "900")),
                backoff_seconds=int(os.environ.get("QUOTE_BACKOFF_SECONDS", "60")))
        yield
        if store is not None:
            await store.close()

    app = FastAPI(title="alice-quote-service", lifespan=lifespan)
    if service is not None:
        app.state.service = service

    @app.exception_handler(BadRequest)
    async def _bad(_: Request, exc: BadRequest):
        return JSONResponse({"error": exc.code}, status_code=400)

    @app.get("/health")
    async def health():
        # Deliberately independent of the provider and the database (AK-24).
        return {"status": "ok"}

    async def body_of(request: Request) -> dict:
        try:
            body = await request.json()
        except ValueError:
            raise BadRequest("invalid_request")
        if not isinstance(body, dict):
            raise BadRequest("invalid_request")
        return body

    def parse_isins(body: dict) -> list[str]:
        raw = body.get("isins")
        if not isinstance(raw, list):
            raise BadRequest("invalid_request")
        if not 1 <= len(raw) <= MAX_ISINS:
            raise BadRequest("invalid_isin_count")
        out: list[str] = []
        for item in raw:
            isin = item.strip().upper() if isinstance(item, str) else None
            if isin is None or not is_valid_isin(isin):
                raise BadRequest("invalid_isin")
            if isin not in out:
                out.append(isin)
        return out

    def parse_dates(body: dict, today: date) -> list[date]:
        raw = body.get("dates")
        if not isinstance(raw, list):
            raise BadRequest("invalid_request")
        if not 1 <= len(raw) <= MAX_DATES:
            raise BadRequest("invalid_date_count")
        out: list[date] = []
        for item in raw:
            try:
                if not isinstance(item, str) or len(item) != 10:
                    raise ValueError
                d = date.fromisoformat(item)
            except ValueError:
                raise BadRequest("invalid_date")
            if d >= today:
                raise BadRequest("date_not_in_past")
            if d not in out:
                out.append(d)
        return out

    @app.post("/quotes/current")
    async def quotes_current(request: Request):
        isins = parse_isins(await body_of(request))
        results = await request.app.state.service.current(isins)
        return {"quotes": [_current_json(r) for r in results]}

    @app.post("/quotes/close")
    async def quotes_close(request: Request):
        svc: QuoteService = request.app.state.service
        body = await body_of(request)
        isins = parse_isins(body)
        dates = parse_dates(body, svc.today())
        results = await svc.close(isins, dates)
        return {"quotes": [_close_json(r) for r in results]}

    return app


def _s(value) -> str | None:
    return None if value is None else format(value, "f")


def _current_json(r: CurrentResult) -> dict:
    q = r.quote
    if q is None:
        return {"isin": r.isin, "status": "no_price", "price": None, "currency": None, "quoted_at": None,
                "change_abs": None, "change_pct": None, "name": None, "source": None, "stale": False,
                "reason": r.reason}
    return {"isin": r.isin, "status": "ok", "price": _s(q.price), "currency": q.currency,
            "quoted_at": q.quoted_at.isoformat() if q.quoted_at else None,
            "change_abs": _s(q.change_abs), "change_pct": _s(q.change_pct), "name": q.name,
            "source": q.source, "stale": r.stale, "reason": None}


def _close_json(r: CloseResult) -> dict:
    rec = r.record
    if rec is None:
        return {"isin": r.isin, "date": r.date.isoformat(), "status": "no_price", "price": None,
                "currency": None, "price_date": None, "source": None, "reason": r.reason}
    return {"isin": r.isin, "date": r.date.isoformat(), "status": "ok", "price": _s(rec.price),
            "currency": rec.currency, "price_date": rec.price_date.isoformat(), "source": rec.source,
            "reason": None}


app = create_app()
