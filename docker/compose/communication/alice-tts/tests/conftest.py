"""Test doubles for the Phonon runtime — no model, no Hugging Face."""
from __future__ import annotations

import asyncio
import threading

import numpy as np
import pytest

from app.voices import Voice, VoiceRegistry

RATE = 24000
CHUNK = 1920  # 80 ms at 24 kHz, like Phonon


class FakeStream:
    def __init__(self, engine: "FakeEngine", text: str, voice: str | None) -> None:
        self._engine = engine
        self._left = max(1, len(text) // 10)
        self.closed = False
        self.voice = voice

    def __iter__(self) -> "FakeStream":
        return self

    def __next__(self) -> np.ndarray:
        if self.closed or self._left <= 0:
            raise StopIteration
        self._left -= 1
        if self._engine.chunk_delay:
            threading.Event().wait(self._engine.chunk_delay)
        if self._engine.fail_stream:
            raise RuntimeError("decoder crashed")
        return np.full(CHUNK, self._engine.level, dtype=np.float32)

    def close(self) -> None:
        self.closed = True


class FakeEngine:
    def __init__(
        self,
        language: str,
        known_voices: tuple[str, ...] = ("Lena", "Zoey", "Emma"),
        languages: tuple[str, ...] = ("en", "fr", "de", "es", "pt"),
        level: float = 0.5,
    ) -> None:
        self.language = language
        self.known_voices = known_voices
        self._languages = list(languages)
        self.level = level
        self.synth_calls: list[tuple[str, str | None]] = []
        self.streams: list[FakeStream] = []
        self.chunk_delay = 0.0
        self.fail_stream = False

    @property
    def sample_rate(self) -> int:
        return RATE

    @property
    def languages(self) -> list[str]:
        return self._languages

    def synth(self, text: str, *, voice: str | None = None) -> np.ndarray:
        if voice is not None and voice not in self.known_voices:
            raise LookupError(f"no voice {voice!r} is registered")
        self.synth_calls.append((text, voice))
        return np.zeros(CHUNK, dtype=np.float32)

    def stream(self, text: str, *, voice: str | None = None) -> FakeStream:
        s = FakeStream(self, text, voice)
        self.streams.append(s)
        return s


class FakeFactory:
    """Records which languages were loaded; returns one FakeEngine each."""

    def __init__(self, **engine_kwargs) -> None:
        self.engines: dict[str, FakeEngine] = {}
        self._kwargs = engine_kwargs
        self.fail_for: set[str] = set()

    def __call__(self, language: str) -> FakeEngine:
        if language in self.fail_for:
            raise OSError("cannot fetch config.json: Authentication required")
        engine = FakeEngine(language, **self._kwargs)
        self.engines[language] = engine
        return engine


@pytest.fixture
def registry() -> VoiceRegistry:
    return VoiceRegistry({
        "de": Voice("de", FakeEngine("de", level=0.25), "Lena"),
        "en": Voice("en", FakeEngine("en", level=0.75), "Zoey"),
    })


@pytest.fixture
def holder(registry):
    from app.server import RegistryHolder

    return RegistryHolder(registry=registry)


@pytest.fixture
async def tts_server(holder):
    """Run the Wyoming handler on an ephemeral port; yields (host, port, registry)."""
    from app.server import TtsHandler

    async def on_connect(reader, writer):
        await TtsHandler(holder, reader, writer).run()

    server = await asyncio.start_server(on_connect, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    yield "127.0.0.1", port, holder.registry
    server.close()
    await server.wait_closed()
