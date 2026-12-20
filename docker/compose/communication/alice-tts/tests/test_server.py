"""Wyoming server behaviour against fake Phonon engines."""
import asyncio

import numpy as np
import pytest
from wyoming.audio import AudioChunk, AudioStart, AudioStop
from wyoming.client import AsyncClient
from wyoming.error import Error
from wyoming.info import Describe, Info
from wyoming.tts import Synthesize, SynthesizeVoice

from app.server import to_pcm16
from tests.conftest import CHUNK, RATE


async def _synthesize(host, port, text, language=None):
    """Return (events) for one Synthesize request."""
    voice = SynthesizeVoice(language=language) if language else None
    events = []
    async with AsyncClient.from_uri(f"tcp://{host}:{port}") as client:
        await client.write_event(Synthesize(text=text, voice=voice).event())
        while True:
            event = await asyncio.wait_for(client.read_event(), timeout=5)
            if event is None:
                break
            events.append(event)
            if AudioStop.is_type(event.type) or Error.is_type(event.type):
                break
    return events


def _chunks(events):
    return [AudioChunk.from_event(e) for e in events if AudioChunk.is_type(e.type)]


def test_pcm16_conversion_clips_and_scales():
    pcm = to_pcm16(np.array([0.0, 1.0, -1.0, 2.0], dtype=np.float32))
    assert np.frombuffer(pcm, dtype="<i2").tolist() == [0, 32767, -32767, 32767]


async def test_streams_chunks_with_actual_rate(tts_server):
    """AK-8: several chunks per sentence, format announced up front."""
    host, port, reg = tts_server
    events = await _synthesize(host, port, "Hello there, this is a short test sentence.", "en")
    assert AudioStart.is_type(events[0].type)
    start = AudioStart.from_event(events[0])
    assert (start.rate, start.width, start.channels) == (RATE, 2, 1)
    chunks = _chunks(events)
    assert len(chunks) > 1
    assert all(c.rate == RATE and len(c.audio) == CHUNK * 2 for c in chunks)
    assert AudioStop.is_type(events[-1].type)


async def test_language_selects_engine_and_voice(tts_server):
    """AK-1/AK-2: language of the request picks the instance and voice."""
    host, port, reg = tts_server
    en_events = await _synthesize(host, port, "Hello there.", "en")
    de_events = await _synthesize(host, port, "Hallo zusammen.", "de")
    en_level = np.frombuffer(_chunks(en_events)[0].audio, dtype="<i2")[0]
    de_level = np.frombuffer(_chunks(de_events)[0].audio, dtype="<i2")[0]
    assert en_level == int(0.75 * 32767) and de_level == int(0.25 * 32767)
    assert reg.select("en").engine.streams[0].voice == "Zoey"
    assert reg.select("de").engine.streams[0].voice == "Lena"


async def test_no_language_means_german(tts_server):
    host, port, reg = tts_server
    await _synthesize(host, port, "Hallo zusammen.")
    assert len(reg.select("de").engine.streams) == 1
    assert reg.select("en").engine.streams == []


async def test_unsupported_language_uses_german(tts_server):
    """AK-5 over the wire."""
    host, port, reg = tts_server
    events = await _synthesize(host, port, "Bonjour tout le monde.", "fr")
    assert _chunks(events)
    assert len(reg.select("de").engine.streams) == 1


async def test_blank_text_is_not_synthesised(tts_server):
    """EC-4: no synthesis, no error."""
    host, port, reg = tts_server
    events = await _synthesize(host, port, "   ", "en")
    assert [e.type for e in events] == ["audio-start", "audio-stop"]
    assert reg.select("en").engine.streams == []


async def test_long_sentence_is_streamed_completely(tts_server):
    """EC-5: a very long sentence is synthesised to the end."""
    host, port, _ = tts_server
    text = "word " * 400  # 2000 chars → 200 fake chunks
    events = await _synthesize(host, port, text, "en")
    assert len(_chunks(events)) == 200
    assert AudioStop.is_type(events[-1].type)


async def test_synthesis_failure_reports_error(tts_server):
    """AK-11: a failing synthesis is reported, not silently cut."""
    host, port, reg = tts_server
    reg.select("en").engine.fail_stream = True
    events = await _synthesize(host, port, "Hello there.", "en")
    assert Error.is_type(events[-1].type)
    assert reg.select("en").engine.streams[0].closed


async def test_client_disconnect_stops_generation(tts_server):
    """AK-10: barge-in closes the connection → generation of the sentence stops."""
    host, port, reg = tts_server
    engine = reg.select("en").engine
    engine.chunk_delay = 0.02
    async with AsyncClient.from_uri(f"tcp://{host}:{port}") as client:
        await client.write_event(
            Synthesize(text="x" * 2000, voice=SynthesizeVoice(language="en")).event()
        )
        for _ in range(3):
            await client.read_event()
    for _ in range(100):
        if engine.streams and engine.streams[0].closed:
            break
        await asyncio.sleep(0.02)
    assert engine.streams[0].closed


async def test_parallel_requests_keep_their_voice(tts_server):
    """EC-7: concurrent sessions in different languages do not mix."""
    host, port, reg = tts_server
    reg.select("en").engine.chunk_delay = 0.005
    reg.select("de").engine.chunk_delay = 0.005
    en, de = await asyncio.gather(
        _synthesize(host, port, "x" * 200, "en"),
        _synthesize(host, port, "y" * 200, "de"),
    )
    en_levels = {np.frombuffer(c.audio, dtype="<i2")[0] for c in _chunks(en)}
    de_levels = {np.frombuffer(c.audio, dtype="<i2")[0] for c in _chunks(de)}
    assert en_levels == {int(0.75 * 32767)}
    assert de_levels == {int(0.25 * 32767)}


async def test_describe_lists_voices(tts_server):
    host, port, _ = tts_server
    async with AsyncClient.from_uri(f"tcp://{host}:{port}") as client:
        await client.write_event(Describe().event())
        event = await asyncio.wait_for(client.read_event(), timeout=5)
    info = Info.from_event(event)
    assert info.tts[0].installed
    assert sorted(v.name for v in info.tts[0].voices) == ["de:Lena", "en:Zoey"]


async def test_not_ready_answers_error_and_describe_not_installed(tts_server, holder):
    """EC-1: while the voices are not loaded, Synthesize gets an Error (gateway → AK-11)."""
    host, port, _ = tts_server
    holder.registry = None
    holder.error = "German voice could not be loaded: Authentication required"
    events = await _synthesize(host, port, "Hallo.", "de")
    assert len(events) == 1 and Error.is_type(events[0].type)
    assert "Authentication required" in Error.from_event(events[0]).text
    async with AsyncClient.from_uri(f"tcp://{host}:{port}") as client:
        await client.write_event(Describe().event())
        info = Info.from_event(await asyncio.wait_for(client.read_event(), timeout=5))
    assert info.tts and not info.tts[0].installed
