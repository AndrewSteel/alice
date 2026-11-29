"""
Docker healthcheck: healthy once the Wyoming server answers Describe with an
installed TTS program. The server only listens after the models are loaded.
"""
from __future__ import annotations

import asyncio
import sys

from wyoming.client import AsyncClient
from wyoming.info import Describe, Info

from . import config


async def check() -> bool:
    async with AsyncClient.from_uri(f"tcp://127.0.0.1:{config.TTS_PORT}") as client:
        await client.write_event(Describe().event())
        while True:
            event = await client.read_event()
            if event is None:
                return False
            if Info.is_type(event.type):
                info = Info.from_event(event)
                return any(program.installed for program in info.tts)


def main() -> None:
    try:
        ok = asyncio.run(asyncio.wait_for(check(), timeout=4))
    except Exception:  # noqa: BLE001 — any failure means unhealthy
        ok = False
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
