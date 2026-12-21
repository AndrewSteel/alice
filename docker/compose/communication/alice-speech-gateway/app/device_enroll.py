"""
Re-enrollment of a user's voice at a Voice PE, started from the WebApp (PROJ-103).

In-memory registry, one entry per device: the WebApp opens a time window
(`open_window`), the Wyoming handler claims it when the wake word arrives and
drives the dialog, the WebApp polls `snapshot()` for progress. Nothing here
is persisted — a gateway restart drops all windows, and nothing is saved
unless the flow ran to the end (AK-8).
"""
from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from typing import Optional

from . import config

# States
WAITING = "waiting"      # window open, waiting for the wake word
RECORDING = "recording"  # device claimed, the 5 sentences are being recorded
TESTING = "testing"      # test sentence
SAVING = "saving"
DONE = "done"
ABORTED = "aborted"

_ACTIVE = (WAITING, RECORDING, TESTING, SAVING)


@dataclass
class EnrollSession:
    user_id: str
    device_id: str
    device_name: str
    language: str
    expires_at: float
    total: int = config.ENROLL_SAMPLE_COUNT
    state: str = WAITING
    step: int = 0
    sentence: Optional[str] = None
    reason: Optional[str] = None
    result: Optional[dict] = None
    finished_at: Optional[float] = None
    cancel_event: asyncio.Event = field(default_factory=asyncio.Event)

    @property
    def active(self) -> bool:
        return self.state in _ACTIVE

    def remaining(self) -> float:
        return max(0.0, self.expires_at - time.monotonic())

    def finish(self, state: str, reason: Optional[str] = None) -> None:
        if not self.active:
            return
        self.state = state
        self.reason = reason
        self.finished_at = time.monotonic()

    def snapshot(self) -> dict:
        return {
            "state": self.state,
            "device_id": self.device_id,
            "device_name": self.device_name,
            "step": self.step,
            "total": self.total,
            "sentence": self.sentence,
            "reason": self.reason,
            "result": self.result,
            "expires_in": int(self.remaining()) if self.state == WAITING else None,
        }


class DeviceBusy(Exception):
    """A window is already open (or a flow is running) at this device."""


class Registry:
    def __init__(self) -> None:
        self._by_device: dict[str, EnrollSession] = {}

    def _expire(self) -> None:
        now = time.monotonic()
        for dev, s in list(self._by_device.items()):
            if s.state == WAITING and s.remaining() <= 0:
                s.finish(ABORTED, "expired_waiting")
            elif not s.active and s.finished_at and now - s.finished_at > config.ENROLL_RESULT_TTL_SECONDS:
                del self._by_device[dev]

    def open_window(self, user_id: str, device_id: str, device_name: str, language: str) -> EnrollSession:
        self._expire()
        cur = self._by_device.get(device_id)
        if cur is not None and cur.active:
            raise DeviceBusy(device_id)
        s = EnrollSession(
            user_id=user_id,
            device_id=device_id,
            device_name=device_name,
            language=language,
            expires_at=time.monotonic() + config.ENROLL_WINDOW_SECONDS,
        )
        self._by_device[device_id] = s
        return s

    def claim(self, device_id: str) -> Optional[EnrollSession]:
        """Wake word at the device: take over an open window, if any."""
        self._expire()
        s = self._by_device.get(device_id)
        if s is not None and s.state == WAITING:
            s.state = RECORDING
            return s
        return None

    def for_user(self, user_id: str) -> Optional[EnrollSession]:
        """Newest session of the user (active first)."""
        self._expire()
        mine = [s for s in self._by_device.values() if s.user_id == user_id]
        if not mine:
            return None
        active = [s for s in mine if s.active]
        return (active or sorted(mine, key=lambda x: x.finished_at or 0))[-1]

    def cancel(self, user_id: str) -> bool:
        s = self.for_user(user_id)
        if s is None or not s.active:
            return False
        s.cancel_event.set()
        if s.state == WAITING:  # nobody is running it yet
            s.finish(ABORTED, "cancelled")
        return True


registry = Registry()
