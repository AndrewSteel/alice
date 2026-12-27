"""
alice-finance-api — read-only finance API for the WebApp (PROJ-174).

nginx proxies /api/finance/... -> alice-finance-api:8029 as /finance/...

  GET /finance/depots                                      all depots + total
  GET /finance/depots/{id}/positions                       positions of a depot
  GET /finance/depots/{id}/instruments/{isin}              one position + all transactions
  GET /finance/years                                       yearly values, all depots
  GET /finance/depots/{id}/years                           ... one depot
  GET /finance/depots/{id}/instruments/{isin}/years        ... one position
  GET /health
"""
from __future__ import annotations

import logging
import re
import sys
import time
from contextlib import asynccontextmanager
from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

import asyncpg
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import calc, render, repo
from .auth import authorize, load_public_key
from .errors import ApiError
from .quotes import QuoteClient

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("alice-finance-api")

try:
    load_public_key()
except Exception as _exc:  # fail fast like the other Alice services
    logger.critical("JWT public key load failed on startup: %s", _exc)
    sys.exit(1)

ISIN_RE = re.compile(r"^[A-Z0-9]{12}$")
BERLIN = ZoneInfo("Europe/Berlin")


def today():
    return datetime.now(BERLIN).date()


@asynccontextmanager
async def lifespan(app: FastAPI):
    if getattr(app.state, "quotes", None) is None:
        app.state.quotes = QuoteClient()
    yield
    await app.state.quotes.close()
    await repo.close_pool()


app = FastAPI(title="alice-finance-api", version="1.0.0", lifespan=lifespan, docs_url=None, redoc_url=None,
              openapi_url=None)


def _err(status: int, code: str) -> JSONResponse:
    return JSONResponse({"error": code}, status_code=status)


@app.exception_handler(ApiError)
async def _api_error(request: Request, exc: ApiError):
    return _err(exc.status, exc.code)


@app.exception_handler(StarletteHTTPException)
async def _http_error(request: Request, exc: StarletteHTTPException):
    return _err(exc.status_code, {404: "not_found", 405: "method_not_allowed"}.get(exc.status_code, "error"))


@app.exception_handler(RequestValidationError)
async def _validation(request: Request, exc: RequestValidationError):
    return _err(400, "invalid_request")


@app.exception_handler(asyncpg.PostgresError)
@app.exception_handler(asyncpg.InterfaceError)
@app.exception_handler(OSError)
@app.exception_handler(TimeoutError)
async def _db_unavailable(request: Request, exc: Exception):
    logger.error("database error: %s", type(exc).__name__)
    return _err(503, "database_unavailable")


@app.exception_handler(Exception)
async def _internal(request: Request, exc: Exception):
    logger.error("internal error: %s", type(exc).__name__)
    return _err(500, "internal_error")


@app.middleware("http")
async def _guard(request: Request, call_next):
    """Authentication for everything but /health; access log without ids, amounts or tokens."""
    start = time.monotonic()
    if request.url.path != "/health" and request.method != "OPTIONS":
        try:
            authorize(request.headers.get("authorization"))
        except ApiError as exc:
            return _err(exc.status, exc.code)
    response = await call_next(request)
    logger.info("%s %s -> %s (%.0f ms)", request.method, request.scope["route"].path
                if request.scope.get("route") else "-", response.status_code, (time.monotonic() - start) * 1000)
    return response


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def parse_depot_id(raw: str) -> int:
    if not re.fullmatch(r"[0-9]{1,15}", raw) or int(raw) < 1:
        raise ApiError(400, "invalid_id")
    return int(raw)


def parse_isin(raw: str) -> str:
    isin = raw.upper()
    if not ISIN_RE.match(isin):
        raise ApiError(400, "invalid_id")
    return isin


def is_active(r) -> bool:
    return r["duplicate_of"] is None and not r["cancelled"] and not r["cancellation_unmatched"] \
        and r["action"] != "cancellation"


def build_positions(snap: repo.Snapshot) -> list[calc.Position]:
    groups: dict[tuple[int, str], list] = {}
    for r in snap.transactions:
        groups.setdefault((r["depot_id"], r["isin"]), []).append(r)
    out = []
    for (depot_id, isin), rows in groups.items():
        inst = snap.instruments.get(isin)
        pos = calc.Position(depot_id=depot_id, isin=isin, wkn=inst["wkn"] if inst else None,
                            name=inst["name"] if inst else None)
        pos.amount_mismatch_count = sum(1 for r in rows if r["amount_mismatch"])
        pos.first_year = min(r["trade_date"].year for r in rows)
        txs = [calc.Tx(r["id"], r["action"], r["trade_date"], Decimal(r["quantity"]), Decimal(r["gross_amount"]),
                       Decimal(r["fees_total"]), Decimal(r["taxes_total"]), r["captured"])
               for r in rows if is_active(r)]
        calc.compute_position(pos, txs)
        pos.first_year = min(r["trade_date"].year for r in rows)  # also years with only inactive transactions
        out.append(pos)
    out.sort(key=lambda p: ((p.name or "").lower(), p.isin))
    return out


async def current_prices(request: Request, positions: list[calc.Position]) -> dict[str, calc.Price]:
    isins = sorted({p.isin for p in positions if p.quantity > 0})
    prices, _ = await request.app.state.quotes.fetch(isins, {})
    return prices


def depot_json(d) -> dict:
    return {"id": d["id"], "bank": d["bank"], "depot_number": d["depot_number"],
            "account_holder": d["account_holder"]}


def position_json(pos: calc.Position, price: calc.Price | None) -> dict:
    v, valued = calc.position_values(pos, price if pos.quantity > 0 else None)
    show = price if pos.quantity > 0 else None
    return {"isin": pos.isin, "wkn": pos.wkn, "name": pos.name, "quantity": render.exact(pos.quantity),
            "closed": pos.closed,
            "price": render.exact(show.price) if show else None,
            "price_currency": show.currency if show else None,
            "price_at": show.quoted_at if show else None,
            "price_change_abs": render.exact(show.change_abs) if show else None,
            "price_change_pct": render.exact(show.change_pct) if show else None,
            "price_stale": show.stale if show else False,
            **render.values(v), "valued": valued, "incomplete": pos.incomplete,
            "uncovered_quantity": render.exact(pos.uncovered_quantity)}


def transaction_json(r, snap: repo.Snapshot) -> dict:
    fees = snap.fees.get(r["id"], [])
    taxes = snap.taxes.get(r["id"], [])
    return {
        "id": r["id"], "action": r["action"], "trade_date": r["trade_date"].isoformat(),
        "value_date": r["value_date"].isoformat() if r["value_date"] else None,
        "quantity": render.exact(r["quantity"]), "price": render.exact(r["price"]),
        "price_currency": r["price_currency"], "gross_amount": render.money(r["gross_amount"]),
        "gross_currency": r["gross_currency"], "exchange_rate": render.exact(r["exchange_rate"]),
        "exchange_rate_currency": r["exchange_rate_currency"],
        "dividend_per_unit": render.exact(r["dividend_per_unit"]), "dividend_currency": r["dividend_currency"],
        "exchange": r["exchange"], "order_number": r["order_number"],
        "fees": [{"type": f["fee_type"], "amount": render.money(f["amount"]), "currency": f["currency"]} for f in fees],
        "fees_total": render.money(r["fees_total"]),
        "taxes": [{"type": t["tax_type"], "rate": render.exact(t["rate"]), "amount": render.money(t["amount"]),
                   "currency": t["currency"]} for t in taxes],
        "taxes_total": render.money(r["taxes_total"]),
        "document_id": r["document_id"],
        "duplicate": r["duplicate_of"] is not None, "duplicate_of": r["duplicate_of"],
        "cancelled": r["cancelled"], "cancelled_by": r["cancelled_by"], "cancels": r["cancels"],
        "cancellation_unmatched": r["cancellation_unmatched"],
        "amount_mismatch": r["amount_mismatch"], "amount_difference": render.money(r["amount_difference"]),
        "counted": is_active(r)}


async def years_response(request: Request, positions: list[calc.Position]) -> dict:
    cur_year = today().year
    years = calc.year_range(positions, cur_year)
    needs = calc.close_needs(positions, years, cur_year)
    current_isins = sorted({p.isin for p in positions if p.quantity > 0})
    prices, closes = await request.app.state.quotes.fetch(current_isins, needs)
    rows = calc.yearly(positions, years, cur_year, prices, closes)
    return {"years": [render.year_row(r) for r in rows], "total": render.year_total(rows) if rows else
            render.year_total([])}


def find_depot(snap: repo.Snapshot, depot_id: int):
    for d in snap.depots:
        if d["id"] == depot_id:
            return d
    raise ApiError(404, "depot_not_found")


# ---------------------------------------------------------------------------
# routes
# ---------------------------------------------------------------------------

@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/finance/depots")
async def depots(request: Request):
    snap = await repo.load()
    positions = build_positions(snap)
    prices = await current_prices(request, positions)
    out = []
    for d in snap.depots:
        mine = [p for p in positions if p.depot_id == d["id"]]
        out.append({**depot_json(d), **render.summary(calc.summarize(mine, prices))})
    return {"depots": out, "total": render.summary(calc.summarize(positions, prices))}


@app.get("/finance/depots/{depot_id}/positions")
async def positions(request: Request, depot_id: str):
    did = parse_depot_id(depot_id)
    snap = await repo.load(did)
    depot = find_depot(snap, did)
    pos = build_positions(snap)
    prices = await current_prices(request, pos)
    return {"depot": {**depot_json(depot), **render.summary(calc.summarize(pos, prices))},
            "positions": [position_json(p, prices.get(p.isin)) for p in pos]}


async def _instrument(depot_id: str, isin: str, details: bool):
    did, isin = parse_depot_id(depot_id), parse_isin(isin)
    snap = await repo.load(did, isin, details=details)
    find_depot(snap, did)
    pos = build_positions(snap)
    if not pos:
        raise ApiError(404, "instrument_not_found")
    return snap, pos


@app.get("/finance/depots/{depot_id}/instruments/{isin}")
async def instrument(request: Request, depot_id: str, isin: str):
    snap, pos = await _instrument(depot_id, isin, True)
    prices = await current_prices(request, pos)
    rows = sorted(snap.transactions, key=lambda r: (r["trade_date"], r["id"]), reverse=True)
    return {"position": position_json(pos[0], prices.get(pos[0].isin)),
            "transactions": [transaction_json(r, snap) for r in rows]}


@app.get("/finance/years")
async def years_all(request: Request):
    snap = await repo.load()
    return await years_response(request, build_positions(snap))


@app.get("/finance/depots/{depot_id}/years")
async def years_depot(request: Request, depot_id: str):
    did = parse_depot_id(depot_id)
    snap = await repo.load(did)
    find_depot(snap, did)
    return await years_response(request, build_positions(snap))


@app.get("/finance/depots/{depot_id}/instruments/{isin}/years")
async def years_instrument(request: Request, depot_id: str, isin: str):
    _, pos = await _instrument(depot_id, isin, False)
    return await years_response(request, pos)
