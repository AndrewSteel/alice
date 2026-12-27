"""ING component API provider (undocumented, may change at any time).

The only module that knows addresses, parameters and field names of the ING.
Only the ISIN is ever sent.
"""
from __future__ import annotations

import asyncio
import re
from datetime import datetime
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

import httpx

from ..models import ProviderUnavailable, Quote, Series, UnknownIsin, Venue


DEFAULT_BASE_URL = "https://component-api.wertpapiere.ing.de/api/v1"
TIMEOUT = 5.0
BERLIN = ZoneInfo("Europe/Berlin")
_CURRENCY = re.compile(r"^[A-Z]{3}$")


def _dec(value) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        d = Decimal(str(value))
    except InvalidOperation:
        return None
    return d if d.is_finite() else None


class IngProvider:
    name = "ING"

    def __init__(self, base_url: str | None = None, client: httpx.AsyncClient | None = None):
        self._client = client or httpx.AsyncClient(
            base_url=base_url or DEFAULT_BASE_URL, timeout=TIMEOUT, headers={"Accept": "application/json"})

    async def _get(self, path: str, params: dict) -> dict:
        try:
            resp = await self._client.get(path, params=params, timeout=TIMEOUT)
        except (httpx.HTTPError, asyncio.TimeoutError) as exc:
            raise ProviderUnavailable(f"request failed: {type(exc).__name__}") from exc
        if resp.status_code == 404:
            raise UnknownIsin()
        if resp.status_code != 200:
            raise ProviderUnavailable(f"http {resp.status_code}")
        try:
            data = resp.json()
        except ValueError as exc:
            raise ProviderUnavailable("unreadable response") from exc
        if not isinstance(data, dict):
            raise ProviderUnavailable("unexpected response format")
        return data

    async def current(self, isin: str) -> Quote:
        data = await self._get("/instrument-header", {
            "isinOrSearchTerm": isin, "isKnownIsin": "true", "includeAvailableExchanges": "false"})
        try:
            raw_time = data.get("priceChangeDate")
            quoted_at = datetime.fromisoformat(raw_time.replace("Z", "+00:00")) if raw_time else None
            if quoted_at is not None and quoted_at.tzinfo is None:
                quoted_at = quoted_at.replace(tzinfo=BERLIN)
            currency = data.get("currencySign")
            name = data.get("name")
            return Quote(
                isin=isin, price=_dec(data.get("price")),
                currency=currency if isinstance(currency, str) and _CURRENCY.match(currency) else None,
                quoted_at=quoted_at, change_abs=_dec(data.get("changeAbsolute")),
                change_pct=_dec(data.get("changePercent")),
                name=name if isinstance(name, str) and name else None, source=self.name)
        except (AttributeError, TypeError, ValueError) as exc:
            raise ProviderUnavailable("unreadable response") from exc

    async def venues(self, isin: str) -> list[Venue]:
        data = await self._get(f"/components/exchanges/{isin}", {})
        try:
            items = sorted(data.get("items") or [], key=lambda i: i.get("sortOrder") or 0)
            out = []
            for it in items:
                parts = str(it["quotationId"]).split(".")
                cur = it.get("currencyIsoCode")
                out.append(Venue(ref=f"{parts[-2]}.{parts[-1]}", name=str(it.get("exchangeName") or it.get("exchangeCode") or ""),
                                 currency=cur if isinstance(cur, str) and _CURRENCY.match(cur) else None,
                                 is_default=bool(it.get("isDefault"))))
            return out
        except (AttributeError, KeyError, IndexError, TypeError) as exc:
            raise ProviderUnavailable("unreadable response") from exc

    async def series(self, isin: str, venue: Venue | None = None) -> Series:
        params = {"timeRange": "Maximum"}
        if venue is not None:
            params["exchangeId"], params["currencyId"] = venue.ref.split(".")
        chart = await self._get(f"/charts/shm/{isin}", params)
        try:
            inst = chart["instruments"][0]
            points = []
            for ts, price in inst["data"]:
                p = _dec(price)
                if p is None:
                    continue
                day = datetime.fromtimestamp(int(ts) / 1000, BERLIN).date()
                points.append((day, p))
            currency_id = str(inst["identifier"]).split(",")[3]
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise ProviderUnavailable("unreadable response") from exc
        points.sort(key=lambda x: x[0])
        if venue is not None:
            return Series(currency=venue.currency, points=points)
        return Series(currency=await self._currency(isin, currency_id), points=points)

    async def _currency(self, isin: str, currency_id: str) -> str | None:
        data = await self._get("/instrument-header", {
            "isinOrSearchTerm": isin, "isKnownIsin": "true", "includeAvailableExchanges": "true"})
        try:
            for ex in data.get("exchanges") or []:
                if str(ex.get("currencyId")) == currency_id:
                    sym = ex.get("currencySymbol")
                    return sym if isinstance(sym, str) and _CURRENCY.match(sym) else None
        except (AttributeError, TypeError) as exc:
            raise ProviderUnavailable("unreadable response") from exc
        return None
