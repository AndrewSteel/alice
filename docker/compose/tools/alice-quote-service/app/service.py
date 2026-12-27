"""Flow control, provider-neutral: cache, fallback to the last known price, wait after
errors, single-flight per ISIN, concurrency limit, overall deadline, closing-price rule."""
from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from .models import CloseRecord, ProviderUnavailable, Quote, UnknownIsin

logger = logging.getLogger("alice-quote-service")

BERLIN = ZoneInfo("Europe/Berlin")
MAX_LOOKBACK_DAYS = 10
NEGATIVE_TTL = timedelta(hours=24)
MAX_CONCURRENT = 10


@dataclass
class CurrentResult:
    isin: str
    quote: Quote | None = None
    stale: bool = False
    reason: str | None = None  # unknown_isin | no_price | provider_unavailable


@dataclass
class CloseResult:
    isin: str
    date: date
    record: CloseRecord | None = None  # status "price" when set
    reason: str | None = None


def _valid(q: Quote) -> bool:
    return (q.price is not None and q.price > 0 and q.currency is not None
            and len(q.currency) == 3)


class QuoteService:
    def __init__(self, provider, store, cache_seconds=900, backoff_seconds=60, deadline_seconds=6.0, clock=None):
        self.provider = provider
        self.store = store
        self.cache = timedelta(seconds=cache_seconds)
        self.backoff = backoff_seconds
        self.deadline = deadline_seconds
        self._now = clock or (lambda: datetime.now(timezone.utc))
        self._sem = asyncio.Semaphore(MAX_CONCURRENT)
        self._inflight: dict[tuple, asyncio.Task] = {}
        self._failed: dict[tuple, tuple[float, str]] = {}  # key -> (monotonic time, reason)

    def today(self) -> date:
        return self._now().astimezone(BERLIN).date()

    # ---- helpers -------------------------------------------------------
    def _backoff_reason(self, key) -> str | None:
        hit = self._failed.get(key)
        if hit and time.monotonic() - hit[0] < self.backoff:
            return hit[1]
        self._failed.pop(key, None)
        return None

    def _fail(self, key, isin, reason, cause):
        self._failed[key] = (time.monotonic(), reason)
        logger.warning("provider error isin=%s cause=%s", isin, cause)

    def _single_flight(self, key, coro_fn, limited=True) -> asyncio.Task:
        task = self._inflight.get(key)
        if task is None:
            async def run():
                try:
                    if not limited:
                        return await coro_fn()
                    async with self._sem:
                        return await coro_fn()
                finally:
                    self._inflight.pop(key, None)
            task = asyncio.ensure_future(run())
            self._inflight[key] = task
            task.add_done_callback(lambda t: t.cancelled() or t.exception())  # never "unretrieved"
        return task

    async def _gather(self, tasks: dict) -> dict:
        """Wait for the shared tasks until the deadline without cancelling them."""
        if tasks:
            await asyncio.wait(list(tasks.values()), timeout=self.deadline)
        return {k: t for k, t in tasks.items() if t.done() and not t.cancelled()}

    # ---- current -------------------------------------------------------
    async def _fetch_current(self, isin) -> tuple[Quote | None, str | None]:
        """One provider call. Returns (quote, None) or (None, reason); records failures."""
        key = ("current", isin)
        try:
            q = await self.provider.current(isin)
        except UnknownIsin:
            self._fail(key, isin, "unknown_isin", "unknown isin (404)")
            return None, "unknown_isin"
        except ProviderUnavailable as exc:
            self._fail(key, isin, "provider_unavailable", exc)
            return None, "provider_unavailable"
        except Exception as exc:  # noqa: BLE001 - a broken module must not become a 500
            self._fail(key, isin, "provider_unavailable", f"{type(exc).__name__}")
            return None, "provider_unavailable"
        if not _valid(q):
            self._fail(key, isin, "no_price", "unusable price or currency")
            return None, "no_price"
        q.isin, q.source, q.fetched_at = isin, q.source or self.provider.name, self._now()
        await self.store.put_current(q)
        self._failed.pop(key, None)
        return q, None

    async def current(self, isins: list[str]) -> list[CurrentResult]:
        stored = dict(zip(isins, await asyncio.gather(*(self.store.get_current(i) for i in isins))))
        out: dict[str, CurrentResult] = {}
        tasks: dict[str, asyncio.Task] = {}
        now = self._now()
        for isin in isins:
            q = stored[isin]
            if q and q.fetched_at and now - q.fetched_at < self.cache:
                out[isin] = CurrentResult(isin, q)
                continue
            reason = self._backoff_reason(("current", isin))
            if reason:
                out[isin] = self._fallback(isin, q, reason)
                continue
            tasks[isin] = self._single_flight(("current", isin), lambda i=isin: self._fetch_current(i))
        done = await self._gather(tasks)
        for isin in tasks:
            if isin in done and done[isin].exception() is None:
                q, reason = done[isin].result()
                out[isin] = CurrentResult(isin, q) if q else self._fallback(isin, stored[isin], reason)
            else:
                out[isin] = self._fallback(isin, stored[isin], "provider_unavailable")
        return [out[i] for i in isins]

    @staticmethod
    def _fallback(isin, stored: Quote | None, reason: str) -> CurrentResult:
        if stored is not None:
            return CurrentResult(isin, stored, stale=True)
        return CurrentResult(isin, None, reason=reason)

    # ---- closing prices --------------------------------------------------
    async def _call(self, fn, *args):
        """One provider call under the global concurrency limit."""
        async with self._sem:
            return await fn(*args)

    @staticmethod
    def _pick(points, d):
        """Latest price day on or before d, at most MAX_LOOKBACK_DAYS old; None if there is none."""
        usable = [(pd, p) for pd, p in points if pd <= d and p > 0]
        if usable and (d - usable[-1][0]).days <= MAX_LOOKBACK_DAYS:
            return usable[-1]
        return None

    async def _alternatives(self, isin, currency):
        """Series of the other venues with the same currency, in the provider's order.
        Returns (list of (venue, series), failed). Providers without venues yield ([], False)."""
        if not hasattr(self.provider, "venues"):
            return [], False
        try:
            venues = await self._call(self.provider.venues, isin)
        except Exception as exc:  # noqa: BLE001
            self._fail(("series", isin), isin, "provider_unavailable", f"venues: {exc or type(exc).__name__}")
            return [], True
        others = [v for v in venues if not v.is_default and v.currency == currency]

        async def one(v):
            return await self._call(self.provider.series, isin, v)
        results = await asyncio.gather(*(one(v) for v in others), return_exceptions=True)
        found, failed = [], False
        for v, res in zip(others, results):
            if isinstance(res, BaseException):
                failed = True
                self._fail(("series", isin), isin, "provider_unavailable", f"venue {v.name}: {res or type(res).__name__}")
            elif res.currency == currency:
                found.append((v, res))
        return found, failed

    async def _fetch_series(self, isin, missing: list[date]) -> dict[date, CloseRecord | str]:
        """Per missing day a record to store, or a failure reason (not stored)."""
        key = ("series", isin)
        try:
            series = await self._call(self.provider.series, isin)
        except UnknownIsin:
            self._fail(key, isin, "unknown_isin", "unknown isin (404)")
            return {d: "unknown_isin" for d in missing}
        except ProviderUnavailable as exc:
            self._fail(key, isin, "provider_unavailable", exc)
            return {d: "provider_unavailable" for d in missing}
        except Exception as exc:  # noqa: BLE001
            self._fail(key, isin, "provider_unavailable", f"{type(exc).__name__}")
            return {d: "provider_unavailable" for d in missing}
        self._failed.pop(key, None)
        now, source = self._now(), self.provider.name
        out: dict[date, CloseRecord | str] = {}
        todo = []
        for d in missing:
            hit = self._pick(series.points, d) if series.currency else None
            if hit:
                out[d] = CloseRecord(isin, d, "price", hit[1], series.currency, hit[0], source, now)
            else:
                todo.append(d)
        if todo and series.currency:  # other venues only where the default one has no price
            alts, failed = await self._alternatives(isin, series.currency)
            for d in todo:
                best = None  # (price_day, price, venue); the first venue wins ties
                for v, s in alts:
                    hit = self._pick(s.points, d)
                    if hit and (best is None or hit[0] > best[0]):
                        best = (hit[0], hit[1], v)
                if best:
                    out[d] = CloseRecord(isin, d, "price", best[1], series.currency, best[0], source, now)
                    logger.info("fallback venue isin=%s date=%s venue=%s", isin, d, best[2].name)
                elif failed:
                    out[d] = "provider_unavailable"
                else:
                    out[d] = CloseRecord(isin, d, "no_price", source=source, checked_at=now)
        else:
            for d in todo:
                out[d] = CloseRecord(isin, d, "no_price", source=source, checked_at=now)
        return out

    async def close(self, isins: list[str], dates: list[date]) -> list[CloseResult]:
        results: dict[tuple[str, date], CloseResult] = {}
        now = self._now()
        tasks: dict[str, asyncio.Task] = {}
        missing: dict[str, list[date]] = {}
        stored_all = dict(zip(isins, await asyncio.gather(*(self.store.get_closes(i, dates) for i in isins))))
        for isin in isins:
            for d in dates:
                rec = stored_all[isin].get(d)
                if rec and (rec.status == "price" or (rec.checked_at and now - rec.checked_at < NEGATIVE_TTL)):
                    results[(isin, d)] = self._close_result(rec)
                else:
                    missing.setdefault(isin, []).append(d)
        for isin, miss in missing.items():
            reason = self._backoff_reason(("series", isin))
            if reason == "provider_unavailable":
                for d in miss:
                    results[(isin, d)] = CloseResult(isin, d, reason=reason)
                continue
            # key includes the dates so a shared call always covers what each caller needs
            tasks[isin] = self._single_flight(("series", isin, tuple(miss)),
                                              lambda i=isin, m=tuple(miss): self._series_and_store(i, list(m)),
                                              limited=False)
        done = await self._gather(tasks)
        for isin, miss in missing.items():
            if isin not in tasks:
                continue
            res = done[isin].result() if isin in done and done[isin].exception() is None else None
            for d in miss:
                item = res[d] if res is not None else "provider_unavailable"
                results[(isin, d)] = (CloseResult(isin, d, reason=item) if isinstance(item, str)
                                      else self._close_result(item))
        return [results[(i, d)] for i in isins for d in dates]

    async def _series_and_store(self, isin, miss: list[date]):
        res = await self._fetch_series(isin, miss)
        now, src = self._now(), self.provider.name
        for d, item in list(res.items()):
            if item == "unknown_isin":
                res[d] = CloseRecord(isin, d, "unknown_isin", source=src, checked_at=now)
        await self.store.put_closes([r for r in res.values() if not isinstance(r, str)])
        return res

    @staticmethod
    def _close_result(rec: CloseRecord) -> CloseResult:
        if rec.status == "price":
            return CloseResult(rec.isin, rec.quote_date, rec)
        return CloseResult(rec.isin, rec.quote_date, reason=rec.status)
