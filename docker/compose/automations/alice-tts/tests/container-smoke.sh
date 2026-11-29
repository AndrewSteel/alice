#!/usr/bin/env bash
# Container smoke test: real Phonon synthesis over Wyoming inside the running
# container (test model from tests/container.env), plus the German fallback.
set -euo pipefail
docker exec -i "$CT_CONTAINER" python - <<'PY'
import asyncio, time
from wyoming.audio import AudioChunk, AudioStart, AudioStop
from wyoming.client import AsyncClient
from wyoming.error import Error
from wyoming.tts import Synthesize, SynthesizeVoice

async def speak(text, language):
    t0 = time.monotonic(); first = None; chunks = 0; samples = 0; rate = None
    async with AsyncClient.from_uri("tcp://127.0.0.1:10200") as c:
        await c.write_event(Synthesize(text=text, voice=SynthesizeVoice(language=language)).event())
        while True:
            e = await asyncio.wait_for(c.read_event(), timeout=60)
            assert e is not None, "connection closed before audio-stop"
            assert not Error.is_type(e.type), Error.from_event(e).text
            if AudioStart.is_type(e.type):
                rate = AudioStart.from_event(e).rate
            elif AudioChunk.is_type(e.type):
                ch = AudioChunk.from_event(e)
                first = first or time.monotonic() - t0
                chunks += 1; samples += len(ch.audio) // 2
            elif AudioStop.is_type(e.type):
                break
    assert rate == 24000, rate
    assert chunks >= 2, f"expected streamed chunks, got {chunks}"
    print(f"{language}: rate={rate} chunks={chunks} audio={samples/rate:.2f}s first_chunk={first:.3f}s")

asyncio.run(speak("Hello, this is Alice speaking from the test container.", "en"))
asyncio.run(speak("Hallo, hier spricht Alice.", "de"))
asyncio.run(speak("Bonjour, ici Alice.", "fr"))
PY
docker logs "$CT_CONTAINER" 2>&1 | grep -q "No voice for language 'fr'" \
  || { echo "German fallback for 'fr' was not logged"; exit 1; }
echo "fallback logged"
