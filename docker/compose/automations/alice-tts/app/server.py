"""
Wyoming TTS server.

One connection per sentence (as alice-speech-gateway uses it):
    client → Synthesize(text, voice.language)
    server → AudioStart, AudioChunk…, AudioStop   (16-bit mono PCM)
    server → Error on a synthesis failure

Audio chunks are sent as Phonon decodes them, not after the whole sentence.
When the client closes the connection mid-sentence (barge-in), generation of
that sentence stops.
"""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Any, Optional

import numpy as np
from wyoming.audio import AudioChunk, AudioStart, AudioStop
from wyoming.error import Error
from wyoming.event import Event
from wyoming.info import Attribution, Describe, Info, TtsProgram, TtsVoice
from wyoming.server import AsyncEventHandler
from wyoming.tts import Synthesize

from .voices import VoiceRegistry

logger = logging.getLogger("alice-tts.server")

SAMPLE_WIDTH = 2
CHANNELS = 1
_END = object()


def to_pcm16(chunk: Any) -> bytes:
    """Convert a float32 chunk in [-1, 1] to little-endian 16-bit PCM."""
    samples = np.clip(np.asarray(chunk, dtype=np.float32), -1.0, 1.0)
    return (samples * 32767.0).astype("<i2").tobytes()


@dataclass
class RegistryHolder:
    """The loaded voices, or None while loading / after a failed load."""

    registry: Optional[VoiceRegistry] = None
    error: Optional[str] = None


def build_info(registry: Optional[VoiceRegistry]) -> Info:
    """`installed` is False until the voices are loaded."""
    attribution = Attribution(name="Gradium", url="https://github.com/gradium-ai/xn-ptts")
    voices = [] if registry is None else [
        TtsVoice(
            name=f"{code}:{label}",
            attribution=attribution,
            installed=True,
            description=None,
            version=None,
            languages=[code],
        )
        for code, label in registry.describe().items()
    ]
    return Info(
        tts=[
            TtsProgram(
                name="phonon",
                attribution=attribution,
                installed=registry is not None,
                description="Phonon text to speech (alice-tts)",
                version=None,
                voices=voices,
            )
        ]
    )


class TtsHandler(AsyncEventHandler):
    def __init__(self, holder: RegistryHolder, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._holder = holder

    async def handle_event(self, event: Event) -> bool:
        if Describe.is_type(event.type):
            await self.write_event(build_info(self._holder.registry).event())
            return True
        if Synthesize.is_type(event.type):
            synth = Synthesize.from_event(event)
            language = synth.voice.language if synth.voice else None
            registry = self._holder.registry
            if registry is None:
                reason = self._holder.error or "voices are still loading"
                logger.error("Synthesis rejected — TTS not ready: %s", reason)
                await self.write_event(Error(text=f"TTS not ready: {reason}").event())
                return False
            try:
                await self._synthesize(registry, synth.text, language)
            except (ConnectionError, BrokenPipeError):
                logger.info("Client closed the connection during synthesis")
                return False
            except Exception as exc:  # noqa: BLE001 — report every synthesis failure
                logger.error("Synthesis failed: %s", exc)
                try:
                    await self.write_event(Error(text=f"synthesis failed: {exc}").event())
                except (ConnectionError, BrokenPipeError):
                    pass
                return False
            return True
        return True

    async def _synthesize(self, registry: VoiceRegistry, text: str, language: str | None) -> None:
        voice = registry.select(language)
        rate = voice.engine.sample_rate
        await self.write_event(
            AudioStart(rate=rate, width=SAMPLE_WIDTH, channels=CHANNELS).event()
        )
        if text and text.strip():
            stream = await asyncio.to_thread(voice.engine.stream, text, voice=voice.voice)
            try:
                while True:
                    chunk = await asyncio.to_thread(next, stream, _END)
                    if chunk is _END:
                        break
                    await self.write_event(
                        AudioChunk(
                            rate=rate, width=SAMPLE_WIDTH, channels=CHANNELS,
                            audio=to_pcm16(chunk),
                        ).event()
                    )
            finally:
                # Stops Phonon's workers when the client went away mid-sentence.
                await asyncio.to_thread(stream.close)
        await self.write_event(AudioStop().event())
        logger.debug("Synthesised %d chars as %r", len(text or ""), voice.language)
