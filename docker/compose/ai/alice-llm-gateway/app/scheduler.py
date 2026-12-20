"""Priority slot scheduler (PROJ-111) with chat reservations (PROJ-154).

llama-3090 has exactly one processing slot. The scheduler hands that slot to
at most one request at a time: the oldest waiting INTERACTIVE request first,
the oldest BACKGROUND request only when no interactive one is waiting and no
reservation is active. Within a tier requests are served in arrival order. The
queue lives in memory only.

A reservation (PROJ-154) belongs to one alice-agent request. While at least one
exists, background requests are not granted the slot, and a background request
that already holds it is told to abort (`preempt` event). A reservation ends
when the owner reports it, or by itself after `max_seconds`.
"""
from __future__ import annotations

import asyncio
import time
from collections import OrderedDict, deque
from collections.abc import Callable
from dataclasses import dataclass, field

INTERACTIVE = "interactive"
BACKGROUND = "background"
TIERS = (INTERACTIVE, BACKGROUND)  # priority order

_ENDED_MEMORY = 2048  # ended reservation ids remembered so a late call cannot re-reserve


@dataclass
class _Waiter:
    fut: asyncio.Future
    preempt: asyncio.Event | None
    rid: str | None = None  # chat reservation of the waiting call (PROJ-156)


@dataclass
class Reservation:
    rid: str
    owner: str
    started: float = field(default_factory=time.monotonic)
    calls: int = 0
    timer: asyncio.TimerHandle | None = None

    @property
    def duration(self) -> float:
        return time.monotonic() - self.started


class SlotScheduler:
    def __init__(self, reservation_max_seconds: float = 300.0,
                 on_expire: Callable[[Reservation], None] | None = None) -> None:
        self._queues: dict[str, deque[_Waiter]] = {t: deque() for t in TIERS}
        self._busy = False
        self._holder_preempt: asyncio.Event | None = None  # set while a background request holds the slot
        self._holder_rid: str | None = None  # PROJ-156: reservation of the call that holds the slot
        self._holder_since = 0.0
        self._reservations: dict[str, Reservation] = {}
        self._ended: OrderedDict[str, None] = OrderedDict()
        self._max_seconds = reservation_max_seconds
        self._on_expire = on_expire

    def queue_length(self, tier: str) -> int:
        return len(self._queues[tier])

    @property
    def busy(self) -> bool:
        return self._busy

    @property
    def reserved(self) -> bool:
        return bool(self._reservations)

    # -- slot ---------------------------------------------------------------
    def _grant(self, tier: str, preempt: asyncio.Event | None, rid: str | None = None) -> None:
        self._busy = True
        self._holder_preempt = preempt if tier == BACKGROUND else None
        self._holder_rid = rid
        self._holder_since = time.monotonic()

    async def acquire(self, tier: str, preempt: asyncio.Event | None = None, rid: str | None = None) -> None:
        """Wait until the slot is ours. Cancelling the caller drops the request
        from the queue (or hands the slot on if it was granted concurrently).
        `preempt` is set when a reservation wants the slot of a background holder.
        `rid` is the chat reservation of the call (PROJ-156: only for `status`)."""
        if not self._busy and not (tier == BACKGROUND and self._reservations):
            self._grant(tier, preempt, rid)
            return
        waiter = _Waiter(asyncio.get_running_loop().create_future(), preempt, rid)
        queue = self._queues[tier]
        queue.append(waiter)
        try:
            await waiter.fut
        except asyncio.CancelledError:
            if waiter.fut.done() and not waiter.fut.cancelled():
                # Slot was granted in the same tick the caller went away.
                self.release()
            else:
                try:
                    queue.remove(waiter)
                except ValueError:
                    pass
            raise

    def release(self) -> None:
        """Free the slot and grant it to the next waiting request, if any."""
        self._busy = False
        self._holder_preempt = None
        self._holder_rid = None
        self._dispatch()

    def _dispatch(self) -> None:
        if self._busy:
            return
        for tier in TIERS:
            if tier == BACKGROUND and self._reservations:
                break
            queue = self._queues[tier]
            while queue:
                waiter = queue.popleft()
                if not waiter.fut.done():
                    self._grant(tier, waiter.preempt, waiter.rid)
                    waiter.fut.set_result(None)  # slot stays busy, ownership moves on
                    return

    # -- reservations -------------------------------------------------------
    def status(self, rid: str) -> dict:
        """PROJ-156: where the LLM call of reservation `rid` stands. `phase`: `running` (the gateway handed it
        to the LLM, `running_s` since then), `queued` (waits for the slot; `behind_chat` when the slot is held
        by, or a call queued ahead belongs to, another chat request) or `idle`. Never names the other request."""
        if self._busy and self._holder_rid == rid:
            return {"phase": "running", "behind_chat": False, "running_s": time.monotonic() - self._holder_since}
        queue = self._queues[INTERACTIVE]
        for index, waiter in enumerate(queue):
            if waiter.rid == rid and not waiter.fut.done():
                ahead = list(queue)[:index]
                behind = (self._busy and self._holder_rid is not None) or any(
                    w.rid is not None and not w.fut.done() for w in ahead)
                return {"phase": "queued", "behind_chat": behind, "running_s": 0.0}
        return {"phase": "idle", "behind_chat": False, "running_s": 0.0}

    def reserve(self, rid: str, owner: str) -> tuple[Reservation | None, bool, bool]:
        """Register an LLM call of reservation `rid`. Returns (reservation, is_new, preempted).
        Ids that already ended (or expired) never start a new reservation (None -> no reservation)."""
        res = self._reservations.get(rid)
        if res is not None:
            res.calls += 1
            return res, False, False
        if rid in self._ended:
            return None, False, False
        res = Reservation(rid=rid, owner=owner, calls=1)
        res.timer = asyncio.get_running_loop().call_later(self._max_seconds, self._expire, rid)
        self._reservations[rid] = res
        preempted = False
        if self._holder_preempt is not None and not self._holder_preempt.is_set():
            self._holder_preempt.set()
            preempted = True
        return res, True, preempted

    def end(self, rid: str) -> Reservation | None:
        res = self._reservations.pop(rid, None)
        self._remember_ended(rid)
        if res is None:
            return None
        if res.timer is not None:
            res.timer.cancel()
        self._dispatch()
        return res

    def _expire(self, rid: str) -> None:
        res = self.end(rid)
        if res is not None and self._on_expire is not None:
            self._on_expire(res)

    def _remember_ended(self, rid: str) -> None:
        self._ended[rid] = None
        while len(self._ended) > _ENDED_MEMORY:
            self._ended.popitem(last=False)

    def close(self) -> None:
        for res in self._reservations.values():
            if res.timer is not None:
                res.timer.cancel()
