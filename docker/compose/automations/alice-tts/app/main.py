"""alice-tts entry point: load the voices, then serve Wyoming."""
from __future__ import annotations

import asyncio
import logging
import sys
from functools import partial

from wyoming.server import AsyncServer

from . import config
from .logging_config import setup_logging
from .server import TtsHandler
from .voices import StartupError, VoiceRegistry, ptts_factory

logger = logging.getLogger("alice-tts")


def load_registry() -> VoiceRegistry:
    logger.info("Loading model %s (quant %s)", config.TTS_MODEL, config.TTS_QUANT)
    return VoiceRegistry.load(
        config.voices_from_env(), ptts_factory(config.TTS_MODEL, config.TTS_QUANT)
    )


async def serve(registry: VoiceRegistry) -> None:
    server = AsyncServer.from_uri(f"tcp://0.0.0.0:{config.TTS_PORT}")
    logger.info(
        "alice-tts ready on port %d, voices: %s", config.TTS_PORT, registry.describe()
    )
    await server.run(partial(TtsHandler, registry))


def main() -> None:
    setup_logging()
    try:
        registry = load_registry()
    except StartupError as exc:
        # EC-1: token missing/invalid or Hugging Face unreachable while the
        # model is not cached yet, or an unknown German voice.
        logger.error(
            "Cannot start: %s. Check HF_TOKEN (terms of the model accepted on "
            "Hugging Face?), network access, TTS_MODEL and TTS_VOICE_DE.",
            exc,
        )
        sys.exit(1)
    asyncio.run(serve(registry))


if __name__ == "__main__":
    main()
