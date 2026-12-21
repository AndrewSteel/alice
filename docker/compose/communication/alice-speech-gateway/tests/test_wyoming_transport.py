"""
Integration tests for the Wyoming transport continued conversation (BUG-4).

These exercise GatewayWyomingHandler directly without a real Wyoming TCP
server, a GPU, alice-agent, or alice-tts. Since PROJ-43 the conversation loop
runs STT itself and hands the transcript to VoicePipeline.run_text_turn, so the
STT engine, VoicePipeline, the timer check, the hallucination filter and the
service token are monkeypatched (Speaker-ID and the speaker DB are not ready in
tests, so no speaker is recognised).

Covered:
  - _collect_audio collects a full AudioStart/AudioChunk/AudioStop block
  - _collect_audio returns None on silence timeout
  - conversation continues for a second turn after the first completes
  - the pipeline is built once per session with the guest token and the token factory
  - conversation_end signal from the pipeline ends the session after one turn
  - silence timeout between turns ends the session
  - unknown device-id gets a spoken error (pre-existing behaviour preserved)
  - a no_speech result from the pipeline ends the session
  - an empty transcript ends the session quietly, without a pipeline turn
"""
from __future__ import annotations

import asyncio

import pytest
from wyoming.audio import AudioChunk, AudioStart, AudioStop

from app import config
from app.pipeline import PipelineResult
from app.wyoming_transport import GatewayWyomingHandler

_RATE = 16000
_WIDTH = 2
_CHANNELS = 1
_CLIENT_IP = "192.0.2.10"


def _device() -> config.Device:
    return config.Device(name="Test Device", room="Test Room")


def _pcm(seconds: float) -> bytes:
    return b"\x00" * int(_RATE * _WIDTH * seconds)


def _audio_start() -> object:
    return AudioStart(rate=_RATE, width=_WIDTH, channels=_CHANNELS).event()


def _audio_chunk(seconds: float) -> object:
    return AudioChunk(rate=_RATE, width=_WIDTH, channels=_CHANNELS, audio=_pcm(seconds)).event()


def _audio_stop() -> object:
    return AudioStop().event()


class FakePipeline:
    def __init__(self, results):
        self._results = list(results)
        self.transcripts: list[str] = []
        self.first_turn_flags: list[bool] = []

    async def run_text_turn(self, transcript: str, speaker_user_id=None, speaker_confidence: float = 0.0,
                            speaker_display_name=None, is_first_turn: bool = False) -> PipelineResult:
        self.transcripts.append(transcript)
        self.first_turn_flags.append(is_first_turn)
        await asyncio.sleep(0)  # yield to let other tasks run
        return self._results.pop(0) if self._results else PipelineResult()


class FakeEngine:
    """STT stand-in: returns the queued transcripts in order (empty string = silence)."""

    def __init__(self, transcripts):
        self._transcripts = list(transcripts)

    async def transcribe(self, wav: bytes, language: str) -> str:
        return self._transcripts.pop(0) if self._transcripts else ""


class _NoHallucination:
    def matches(self, transcript: str) -> bool:
        return False


def _patch_loop(monkeypatch, fake: FakePipeline, transcripts, constructed: list | None = None) -> None:
    """Replace every external dependency of _conversation_loop."""
    def fake_pipeline(**kw):
        if constructed is not None:
            constructed.append(kw)
        return fake

    async def no_timer(self, device_key, jwt_token):
        return None, False

    engine = FakeEngine(transcripts)
    monkeypatch.setattr("app.wyoming_transport.VoicePipeline", fake_pipeline)
    monkeypatch.setattr("app.wyoming_transport.get_engine", lambda: engine)
    monkeypatch.setattr("app.wyoming_transport._token_for", lambda uid: f"tok-{uid or 'guest'}")
    monkeypatch.setattr("app.wyoming_transport.get_hallucination_filter", lambda: _NoHallucination())
    monkeypatch.setattr(GatewayWyomingHandler, "_announce_expired_timers", no_timer)


class _TestableHandler(GatewayWyomingHandler):
    """
    Subclass that bypasses AsyncEventHandler.__init__ (which needs a real TCP
    reader/writer) and captures every write_event call.
    """

    def __init__(self, device_mapping: dict[str, config.Device], client_ip: str = _CLIENT_IP):
        # Directly initialise our own attributes only.
        self._device_mapping = device_mapping
        self._info = None
        # Production identifies the device by the TCP source IP.
        self._client_ip = client_ip
        self._event_queue: asyncio.Queue = asyncio.Queue()
        self._loop_task = None
        self.written_events: list = []

    async def write_event(self, event) -> None:
        self.written_events.append(event)


async def _feed_block(handler: _TestableHandler, seconds: float) -> None:
    """Feed one AudioStart/AudioChunk/AudioStop triple into the handler."""
    await handler.handle_event(_audio_start())
    await handler.handle_event(_audio_chunk(seconds))
    await handler.handle_event(_audio_stop())


def _written_types(handler: _TestableHandler) -> list[str]:
    return [e.type for e in handler.written_events]


# ---------------------------------------------------------------------------
# _collect_audio unit tests (no pipeline involved)
# ---------------------------------------------------------------------------

async def test_collect_audio_returns_pcm(monkeypatch):
    """_collect_audio returns (pcm_bytes, rate, width, channels) from AudioStart."""
    monkeypatch.setattr(config, "SILENCE_TIMEOUT_SECONDS", 1.0)
    handler = _TestableHandler({})

    pcm = _pcm(0.5)
    handler._event_queue.put_nowait(_audio_start())
    handler._event_queue.put_nowait(
        AudioChunk(rate=_RATE, width=_WIDTH, channels=_CHANNELS, audio=pcm).event()
    )
    handler._event_queue.put_nowait(_audio_stop())

    result = await handler._collect_audio()
    assert result is not None
    audio, rate, width, channels = result
    assert audio == pcm
    assert rate == _RATE
    assert width == _WIDTH
    assert channels == _CHANNELS


async def test_collect_audio_timeout(monkeypatch):
    """_collect_audio returns None when the silence timeout fires."""
    monkeypatch.setattr(config, "SILENCE_TIMEOUT_SECONDS", 0.05)
    handler = _TestableHandler({})

    result = await handler._collect_audio()
    assert result is None


# ---------------------------------------------------------------------------
# Continued conversation tests (pipeline monkeypatched)
# ---------------------------------------------------------------------------

async def test_continued_conversation_two_turns(monkeypatch):
    """
    BUG-4 regression: after the first turn, the session stays open and
    processes a second utterance using the same pipeline (same session_id).
    """
    monkeypatch.setattr(config, "SILENCE_TIMEOUT_SECONDS", 1.0)
    fake = FakePipeline([PipelineResult(), PipelineResult(conversation_ended=True)])
    _patch_loop(monkeypatch, fake, ["Wie spät ist es?", "Und morgen?"])

    handler = _TestableHandler({_CLIENT_IP: _device()})

    # Feed both utterances before awaiting the task (they queue up).
    await _feed_block(handler, 1.0)
    await _feed_block(handler, 1.0)

    assert handler._loop_task is not None
    await handler._loop_task

    assert fake.transcripts == ["Wie spät ist es?", "Und morgen?"]
    assert fake.first_turn_flags == [True, False]
    # Two audio-start/audio-stop pairs written back for the two responses.
    types = _written_types(handler)
    assert types.count("audio-start") == 2
    assert types.count("audio-stop") == 2


async def test_pipeline_built_once_with_token_factory(monkeypatch):
    """
    BUG-2 regression, moved with PROJ-43: the loop builds the pipeline once per
    session with the token of the turn's speaker (guest here) and hands over
    _service_token_for, so the pipeline re-mints the token for every
    recognised speaker (re-minting itself: test_tts_language.py).
    """
    from app import wyoming_transport

    monkeypatch.setattr(config, "SILENCE_TIMEOUT_SECONDS", 1.0)
    fake = FakePipeline([PipelineResult(), PipelineResult(conversation_ended=True)])
    constructed: list[dict] = []
    _patch_loop(monkeypatch, fake, ["Erste Frage", "Zweite Frage"], constructed)

    handler = _TestableHandler({_CLIENT_IP: _device()})
    await _feed_block(handler, 1.0)
    await _feed_block(handler, 1.0)

    assert handler._loop_task is not None
    await handler._loop_task

    assert len(fake.transcripts) == 2
    assert len(constructed) == 1
    assert constructed[0]["jwt_token"] == "tok-guest"
    assert constructed[0]["user_id"] == "guest"
    assert constructed[0]["jwt_factory"] is wyoming_transport._service_token_for


async def test_conversation_ended_signal_stops_after_one_turn(monkeypatch):
    """A conversation_end result ends the session without waiting for more audio."""
    monkeypatch.setattr(config, "SILENCE_TIMEOUT_SECONDS", 1.0)
    fake = FakePipeline([PipelineResult(conversation_ended=True)])
    _patch_loop(monkeypatch, fake, ["Tschüss", "nicht mehr verarbeitet"])

    handler = _TestableHandler({_CLIENT_IP: _device()})
    await _feed_block(handler, 1.0)
    await _feed_block(handler, 1.0)

    assert handler._loop_task is not None
    await handler._loop_task

    assert fake.transcripts == ["Tschüss"]


async def test_silence_timeout_between_turns_ends_session(monkeypatch):
    """Silence timeout after the first turn ends the session cleanly."""
    monkeypatch.setattr(config, "SILENCE_TIMEOUT_SECONDS", 0.05)
    fake = FakePipeline([PipelineResult()])  # first turn: no conversation_end
    _patch_loop(monkeypatch, fake, ["Wie spät ist es?"])

    handler = _TestableHandler({_CLIENT_IP: _device()})
    await _feed_block(handler, 1.0)

    assert handler._loop_task is not None
    await handler._loop_task  # loop exits on silence timeout after turn 1

    assert fake.transcripts == ["Wie spät ist es?"]


async def test_unknown_device_gets_spoken_error(monkeypatch):
    """
    Pre-existing behaviour: unknown device-id produces a spoken error and
    the loop then times out (no pipeline turn runs).
    """
    monkeypatch.setattr(config, "SILENCE_TIMEOUT_SECONDS", 0.05)
    spoken: list[str] = []

    async def fake_speak_error(self, message: str):
        spoken.append(message)

    monkeypatch.setattr(_TestableHandler, "_speak_error", fake_speak_error)

    handler = _TestableHandler(device_mapping={})
    await _feed_block(handler, 1.0)

    assert handler._loop_task is not None
    await handler._loop_task

    assert spoken == [config.SPEECH_ERRORS["unknown_device"]]


async def test_no_speech_result_ends_session(monkeypatch):
    """A no_speech result from the pipeline ends the session after one turn."""
    monkeypatch.setattr(config, "SILENCE_TIMEOUT_SECONDS", 1.0)
    fake = FakePipeline([PipelineResult(no_speech=True)])
    _patch_loop(monkeypatch, fake, ["äh", "nicht mehr verarbeitet"])

    handler = _TestableHandler({_CLIENT_IP: _device()})
    await _feed_block(handler, 1.0)
    await _feed_block(handler, 1.0)

    assert handler._loop_task is not None
    await handler._loop_task

    assert fake.transcripts == ["äh"]  # session ends; does NOT loop back for a second turn


async def test_empty_transcript_ends_session_quietly(monkeypatch):
    """
    Replaces the old speak_on_empty test: since PROJ-43 the loop handles an empty
    transcript itself. After an answered first turn, silence in the follow-up ends
    the session quietly, without a pipeline turn and without a spoken error.
    """
    monkeypatch.setattr(config, "SILENCE_TIMEOUT_SECONDS", 1.0)
    fake = FakePipeline([PipelineResult()])
    _patch_loop(monkeypatch, fake, ["Wie spät ist es?", "   "])
    spoken: list[str] = []

    async def fake_speak_error(self, message: str):
        spoken.append(message)

    monkeypatch.setattr(_TestableHandler, "_speak_error", fake_speak_error)

    handler = _TestableHandler({_CLIENT_IP: _device()})
    await _feed_block(handler, 1.0)
    await _feed_block(handler, 1.0)

    assert handler._loop_task is not None
    await handler._loop_task

    assert fake.transcripts == ["Wie spät ist es?"]
    assert spoken == []
    types = _written_types(handler)
    assert types.count("audio-start") == 1  # only the answer of turn 1
