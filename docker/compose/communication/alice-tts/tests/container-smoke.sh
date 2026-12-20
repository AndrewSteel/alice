#!/usr/bin/env bash
# Container smoke test. The container test has no Hugging Face token, so the
# gated Phonon 40m Multilingual cannot be downloaded: this checks the image
# (Phonon runtime importable), the Wyoming server and the EC-1 behaviour —
# clear error in the log, Synthesize answered with an Error event (the gateway
# treats that as a TTS outage), loading retried in the background.
set -euo pipefail
docker exec -i "$CT_CONTAINER" python - <<'PY'
import asyncio
import ptts
from wyoming.client import AsyncClient
from wyoming.error import Error
from wyoming.info import Describe, Info
from wyoming.tts import Synthesize, SynthesizeVoice

print("ptts", ptts.__version__, "devices", ptts.available_devices())

async def main():
    async with AsyncClient.from_uri("tcp://127.0.0.1:10200") as c:
        await c.write_event(Describe().event())
        info = Info.from_event(await asyncio.wait_for(c.read_event(), timeout=10))
        assert info.tts and info.tts[0].name == "phonon", info
        print("describe ok, installed =", info.tts[0].installed)
    async with AsyncClient.from_uri("tcp://127.0.0.1:10200") as c:
        await c.write_event(Synthesize(text="Hallo.", voice=SynthesizeVoice(language="en")).event())
        e = await asyncio.wait_for(c.read_event(), timeout=10)
        assert e is not None and Error.is_type(e.type), e
        print("synthesize without model ->", Error.from_event(e).text[:120])

asyncio.run(main())
PY
for i in $(seq 1 30); do
  docker logs "$CT_CONTAINER" 2>&1 | grep -q "Cannot load the voices" && break
  sleep 2
done
docker logs "$CT_CONTAINER" 2>&1 | grep -q "Cannot load the voices" \
  || { echo "EC-1 error was not logged"; exit 1; }
echo "EC-1 error logged"
