"""
TTS client — synthesises speech via the alice-tts container (Phonon 40m
Multilingual) using the Wyoming client protocol.

One short-lived Wyoming connection is opened per sentence. Sentences are
synthesised concurrently with playback elsewhere in the pipeline, so
sentence 2 is generated while sentence 1 is still playing.

Each request carries the language of the text (PROJ-144); alice-tts picks
the voice configured for it and falls back to the German voice itself.

If the TTS service is unavailable or reports an error this raises TTSError —
the caller must then log and close the connection, since spoken error
feedback is impossible without TTS (see spec: Fehlerbehandlung).
"""
from __future__ import annotations

import logging
from typing import AsyncIterator, Awaitable, Callable

from wyoming.audio import AudioChunk, AudioStop
from wyoming.client import AsyncClient
from wyoming.error import Error
from wyoming.tts import Synthesize, SynthesizeVoice

from . import config

logger = logging.getLogger("alice-speech-gateway.tts")


class TTSError(Exception):
    """Raised when alice-tts is unreachable or fails to synthesise."""


async def synthesize(
    text: str,
    target_rate: int | None = None,
    on_first_rate: Callable[[int], Awaitable[None]] | None = None,
    language: str = config.DEFAULT_LANGUAGE_CODE,
) -> AsyncIterator[bytes]:
    """
    Synthesise one sentence and yield raw PCM audio chunks as they arrive.

    Chunks are yielded incrementally so the caller can stream them straight
    to the client without waiting for the full sentence.

    target_rate: if set, resample the TTS output to this rate before
    yielding. Pass 48000 for the Wyoming/HA Voice PE path (I2S hardware rate).
    Leave None (default) for the WebApp path, which receives the native TTS
    rate (24 kHz for Phonon) and plays it back at that rate client-side.

    language: ISO code of the text. Defaults to German, which is what every
    fixed system text (waiting message, errors, enrollment dialog) uses.
    """
    if not text or not text.strip():
        return

    try:
        resample_state = None
        logged_format = False
        first_chunk = True
        async with AsyncClient.from_uri(config.TTS_URI) as client:
            await client.write_event(
                Synthesize(text=text, voice=SynthesizeVoice(language=language)).event()
            )
            while True:
                event = await client.read_event()
                if event is None:
                    # Closed without AudioStop: the sentence was cut off.
                    raise TTSError("alice-tts closed the connection mid-sentence")
                if AudioChunk.is_type(event.type):
                    chunk = AudioChunk.from_event(event)
                    if not logged_format:
                        logger.debug(
                            "TTS audio format: rate=%d width=%d channels=%d language=%s",
                            chunk.rate, chunk.width, chunk.channels, language,
                        )
                        logged_format = True
                    if first_chunk:
                        first_chunk = False
                        if on_first_rate is not None:
                            rate_to_report = target_rate if target_rate is not None else chunk.rate
                            await on_first_rate(rate_to_report)
                    audio = chunk.audio
                    if target_rate is not None and chunk.rate != target_rate:
                        import audioop  # noqa: PLC0415 — only imported when resampling is needed
                        audio, resample_state = audioop.ratecv(
                            audio, chunk.width, chunk.channels,
                            chunk.rate, target_rate, resample_state,
                        )
                    yield audio
                elif AudioStop.is_type(event.type):
                    break
                elif Error.is_type(event.type):
                    raise TTSError(f"alice-tts error: {Error.from_event(event).text}")
    except TTSError as exc:
        logger.error("TTS synthesis failed: %s", exc)
        raise
    except (ConnectionError, OSError) as exc:
        logger.error("alice-tts unreachable: %s", exc)
        raise TTSError("TTS nicht erreichbar") from exc
    except Exception as exc:  # noqa: BLE001 — any protocol error is a TTS failure
        logger.error("TTS synthesis failed: %s", exc)
        raise TTSError("TTS fehlgeschlagen") from exc
