"""
Docker healthcheck: healthy when the Wyoming server answers Describe.

The server listens from the start; whether the voices are loaded is in the
`installed` flag of the answer and in the log. With `--ready` the check also
requires the voices to be loaded (used by the container smoke test and for
manual checks: docker exec alice-tts python -m app.healthcheck --ready).
"""
from __future__ import annotations

import asyncio
import sys

from wyoming.client import AsyncClient
from wyoming.info import Describe, Info

from . import config


async def check(require_ready: bool) -> bool:
    async with AsyncClient.from_uri(f"tcp://127.0.0.1:{config.TTS_PORT}") as client:
        await client.write_event(Describe().event())
        while True:
            event = await client.read_event()
            if event is None:
                return False
            if Info.is_type(event.type):
                info = Info.from_event(event)
                if not info.tts:
                    return False
                return not require_ready or any(p.installed for p in info.tts)


def main() -> None:
    require_ready = "--ready" in sys.argv[1:]
    try:
        ok = asyncio.run(asyncio.wait_for(check(require_ready), timeout=4))
    except Exception:  # noqa: BLE001 — any failure means unhealthy
        ok = False
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
