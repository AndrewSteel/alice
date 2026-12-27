"""Client for alice-quote-service (PROJ-178). Any failure means "no price"."""
from __future__ import annotations

import asyncio
import logging
import os
from datetime import date
from decimal import Decimal, InvalidOperation

import httpx

from .calc import Price

logger = logging.getLogger("alice-finance-api.quotes")
CHUNK_ISINS = 100
CHUNK_DATES = 50


def _dec(value) -> Decimal | None:
    try:
        return Decimal(str(value)) if value is not None else None
    except InvalidOperation:
        return None


class QuoteClient:
    def __init__(self, base_url: str | None = None, transport: httpx.AsyncBaseTransport | None = None,
                 deadline: float = 7.0):
        self.base_url = (base_url or os.environ.get("QUOTE_SERVICE_URL", "http://alice-quote-service:8028")).rstrip("/")
        self.deadline = deadline
        self._client = httpx.AsyncClient(transport=transport, timeout=deadline)

    async def close(self) -> None:
        await self._client.aclose()

    async def _post(self, path: str, body: dict) -> list[dict]:
        r = await self._client.post(self.base_url + path, json=body)
        r.raise_for_status()
        return r.json()["quotes"]

    async def fetch(self, current: list[str], closes: dict[str, set[date]]
                    ) -> tuple[dict[str, Price], dict[tuple[str, date], Decimal]]:
        """One bundled request per kind and chunk, all within one overall deadline."""
        cur_tasks, close_tasks = [], []
        for i in range(0, len(current), CHUNK_ISINS):
            cur_tasks.append(asyncio.ensure_future(
                self._post("/quotes/current", {"isins": current[i:i + CHUNK_ISINS]})))
        isins = sorted(closes)
        dates = sorted({d for ds in closes.values() for d in ds})
        for i in range(0, len(isins), CHUNK_ISINS):
            for j in range(0, len(dates), CHUNK_DATES):
                close_tasks.append(asyncio.ensure_future(self._post("/quotes/close", {
                    "isins": isins[i:i + CHUNK_ISINS], "dates": [d.isoformat() for d in dates[j:j + CHUNK_DATES]]})))
        tasks = cur_tasks + close_tasks
        prices: dict[str, Price] = {}
        close_prices: dict[tuple[str, date], Decimal] = {}
        if not tasks:
            return prices, close_prices
        done, pending = await asyncio.wait(tasks, timeout=self.deadline)
        for t in pending:
            t.cancel()
        for t in done:
            if t.exception() is not None:
                logger.warning("quote service call failed: %s", type(t.exception()).__name__)
        for t in cur_tasks:
            if t in done and t.exception() is None:
                for q in t.result():
                    price = _dec(q.get("price")) if q.get("status") == "ok" else None
                    if price is not None and price > 0 and q.get("currency") == "EUR":
                        prices[q["isin"]] = Price(price, "EUR", q.get("quoted_at"), _dec(q.get("change_abs")),
                                                  _dec(q.get("change_pct")), bool(q.get("stale")))
        for t in close_tasks:
            if t in done and t.exception() is None:
                for q in t.result():
                    price = _dec(q.get("price")) if q.get("status") == "ok" else None
                    if price is not None and price > 0 and q.get("currency") == "EUR":
                        close_prices[(q["isin"], date.fromisoformat(q["date"]))] = price
        return prices, close_prices
