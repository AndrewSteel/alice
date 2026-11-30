"""
alice-tts entry point: serve Wyoming right away, load the voices in the
background.

Until the voices are loaded, every Synthesize request is answered with a
Wyoming Error, which alice-speech-gateway treats like a TTS outage. If
loading fails (EC-1: HF_TOKEN missing/invalid or Hugging Face unreachable
while the model is not cached yet, unknown German voice) the reason is
logged and loading is retried, so the service recovers without a restart.
"""
from __future__ import annotations

import asyncio
import logging
from functools import partial

from wyoming.server import AsyncServer

from . import config
from .logging_config import setup_logging
from .server import RegistryHolder, TtsHandler
from .voices import StartupError, VoiceRegistry, ptts_factory

logger = logging.getLogger("alice-tts")

RETRY_SECONDS = 60


def load_registry() -> VoiceRegistry:
    logger.info("Loading model %s (quant %s)", config.TTS_MODEL, config.TTS_QUANT)
    return VoiceRegistry.load(
        config.voices_from_env(), ptts_factory(config.TTS_MODEL, config.TTS_QUANT)
    )


async def load_until_ready(holder: RegistryHolder, retry_seconds: float = RETRY_SECONDS) -> None:
    while holder.registry is None:
        try:
            holder.registry = await asyncio.to_thread(load_registry)
        except StartupError as exc:
            holder.error = str(exc)
            logger.error(
                "Cannot load the voices: %s. Check HF_TOKEN (terms of the model accepted "
                "on Hugging Face?), network access, TTS_MODEL and TTS_VOICE_DE. "
                "Retrying in %d s.",
                exc, retry_seconds,
            )
            await asyncio.sleep(retry_seconds)
    holder.error = None
    logger.info("alice-tts ready, voices: %s", holder.registry.describe())


async def serve() -> None:
    holder = RegistryHolder()
    server = AsyncServer.from_uri(f"tcp://0.0.0.0:{config.TTS_PORT}")
    logger.info("Wyoming server listening on port %d", config.TTS_PORT)
    loader = asyncio.create_task(load_until_ready(holder))
    try:
        await server.run(partial(TtsHandler, holder))
    finally:
        loader.cancel()


def main() -> None:
    setup_logging()
    asyncio.run(serve())


if __name__ == "__main__":
    main()
