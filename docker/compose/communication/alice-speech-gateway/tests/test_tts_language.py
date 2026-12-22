"""
PROJ-144: voice language per request and the alice-tts Wyoming client.

The TTS client is tested against a fake Wyoming TTS server on localhost;
the pipeline tests fake the TTS client and the profile lookup (no DB).
"""
import asyncio

import pytest
from wyoming.audio import AudioChunk, AudioStart, AudioStop
from wyoming.error import Error
from wyoming.event import async_read_event, async_write_event
from wyoming.tts import Synthesize

from app import config, pipeline, speaker_db, tts
from app.chat_client import ChatError, ChatEvent
from app.pipeline import _ThinkingMessage
from app.stt import STTEngine

RATE = 24000
CHUNK_BYTES = 3840  # 80 ms of 16-bit mono at 24 kHz


# --------------------------------------------------------------------------
# Fake alice-tts server
# --------------------------------------------------------------------------

@pytest.fixture
async def fake_tts(monkeypatch):
    """Fake Wyoming TTS server. `state["mode"]` selects its behaviour."""
    state = {"requests": [], "mode": "ok", "chunks": 3}

    async def on_connect(reader, writer):
        event = await async_read_event(reader)
        synth = Synthesize.from_event(event)
        state["requests"].append(
            (synth.text, synth.voice.language if synth.voice else None)
        )
        mode = state["mode"]
        if mode == "error":
            await async_write_event(Error(text="model crashed").event(), writer)
        else:
            await async_write_event(AudioStart(rate=RATE, width=2, channels=1).event(), writer)
            for i in range(state["chunks"]):
                await async_write_event(
                    AudioChunk(rate=RATE, width=2, channels=1, audio=bytes([i]) * CHUNK_BYTES).event(),
                    writer,
                )
            if mode == "ok":
                await async_write_event(AudioStop().event(), writer)
        await writer.drain()
        writer.close()

    server = await asyncio.start_server(on_connect, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    monkeypatch.setattr(config, "TTS_URI", f"tcp://127.0.0.1:{port}")
    yield state
    server.close()
    await server.wait_closed()


async def _collect(**kwargs):
    rates = []

    async def on_rate(r):
        rates.append(r)

    chunks = [c async for c in tts.synthesize(on_first_rate=on_rate, **kwargs)]
    return chunks, rates


async def test_client_sends_language_and_streams_chunks(fake_tts):
    """AK-1/AK-8: language goes to alice-tts; chunks are passed on one by one."""
    chunks, rates = await _collect(text="Hello there.", language="en")
    assert fake_tts["requests"] == [("Hello there.", "en")]
    assert len(chunks) == 3 and all(len(c) == CHUNK_BYTES for c in chunks)
    assert rates == [RATE]  # actual rate reported (WebApp path)


async def test_client_default_language_is_german(fake_tts):
    """AK-6: system texts (no language given) are synthesised in German."""
    await _collect(text="Einrollung abgebrochen.")
    assert fake_tts["requests"] == [("Einrollung abgebrochen.", "de")]


async def test_client_resamples_to_48k_for_voice_pe(fake_tts):
    """AK-9: Voice PE path gets 48 kHz."""
    chunks, rates = await _collect(text="Hallo.", target_rate=48000)
    assert rates == [48000]
    total = sum(len(c) for c in chunks)
    assert abs(total - 2 * 3 * CHUNK_BYTES) <= 8


async def test_client_blank_text_does_not_call_tts(fake_tts):
    """EC-4."""
    chunks, _ = await _collect(text="   ")
    assert chunks == [] and fake_tts["requests"] == []


async def test_client_error_event_raises(fake_tts):
    """AK-11: synthesis failure → TTSError."""
    fake_tts["mode"] = "error"
    with pytest.raises(tts.TTSError):
        await _collect(text="Hallo.")


async def test_client_cut_off_stream_raises(fake_tts):
    """AK-11: alice-tts dies mid-sentence → TTSError, not a silent cut."""
    fake_tts["mode"] = "cut"
    with pytest.raises(tts.TTSError):
        await _collect(text="Hallo.")


async def test_client_unreachable_raises(monkeypatch):
    """AK-11: alice-tts not reachable → TTSError."""
    monkeypatch.setattr(config, "TTS_URI", "tcp://127.0.0.1:9")
    with pytest.raises(tts.TTSError):
        await _collect(text="Hallo.")


# --------------------------------------------------------------------------
# Language per turn in the pipeline
# --------------------------------------------------------------------------

class FakeSTT(STTEngine):
    def __init__(self, transcript: str = "Wie spät ist es?"):
        self._transcript = transcript

    async def transcribe(self, audio: bytes, language=None) -> str:
        return self._transcript


@pytest.fixture
def spoken(monkeypatch):
    """Captures (text, language) for every synthesised sentence."""
    calls = []

    async def _fake_synthesize(text, target_rate=None, on_first_rate=None, language="de"):
        calls.append((text, language))
        if on_first_rate is not None:
            await on_first_rate(RATE)
        yield b"pcm"

    monkeypatch.setattr(tts, "synthesize", _fake_synthesize)
    return calls


@pytest.fixture
def profiles(monkeypatch):
    """user_id → stored `sprache`; the dict can be changed between turns."""
    data = {"u-en": "en", "u-de": "de", "u-legacy": "englisch", "u-none": None, "u-fr": "fr"}

    async def _get_language(user_id):
        if user_id == "u-broken":
            raise OSError("db down")
        return data.get(user_id)

    monkeypatch.setattr(speaker_db, "is_ready", lambda: True)
    monkeypatch.setattr(speaker_db, "get_language", _get_language)
    return data


def _reply(*events):
    async def _gen(*_a, **_k):
        for e in events:
            yield e
    return _gen


def _pipe(user_id, formats=None, jwt_factory=None, target_rate=None):
    async def noop(*_a):
        return None

    async def send_format(rate):
        formats.append(rate)

    return pipeline.VoicePipeline(
        session_id="s", user_id=user_id, jwt_token="t", stt=FakeSTT(),
        send_status=noop, send_audio=noop,
        send_audio_format=send_format if formats is not None else None,
        jwt_factory=jwt_factory, tts_target_rate=target_rate,
    )


@pytest.mark.parametrize("user_id,expected", [
    ("u-en", "en"),        # AK-1
    ("u-de", "de"),        # AK-2
    ("u-none", "de"),      # AK-2: no language set
    ("unknown", "de"),     # AK-2: no profile
    ("u-legacy", "en"),    # legacy word form
    ("u-fr", "fr"),        # AK-5: passed on, alice-tts falls back to German
    ("guest", "de"),       # AK-4: unrecognised speaker
    ("u-broken", "de"),    # DB problem never breaks the turn
])
async def test_answer_language_follows_user(user_id, expected, spoken, profiles, monkeypatch):
    monkeypatch.setattr(pipeline, "stream_reply", _reply(
        ChatEvent("token", "First sentence. "), ChatEvent("token", "Second one."),
        ChatEvent("done"),
    ))
    await _pipe(user_id).run_turn(b"x" * 100)
    assert spoken == [("First sentence.", expected), ("Second one.", expected)]


async def test_no_database_means_german(spoken, monkeypatch):
    monkeypatch.setattr(speaker_db, "is_ready", lambda: False)
    monkeypatch.setattr(pipeline, "stream_reply", _reply(ChatEvent("token", "Hi."), ChatEvent("done")))
    await _pipe("u-en").run_turn(b"x" * 100)
    assert spoken == [("Hi.", "de")]


async def test_waiting_message_is_german_in_english_session(spoken, profiles, monkeypatch):
    """AK-6: waiting message (PROJ-48) in German, the answer in English."""
    monkeypatch.setattr(pipeline, "stream_reply", _reply(
        ChatEvent("thinking_start", "du"), ChatEvent("token", "It is ten o'clock."),
        ChatEvent("done"),
    ))
    await _pipe("u-en").run_turn(b"x" * 100)
    assert spoken == [
        (config.SPEECH_THINKING["du"], "de"),
        ("It is ten o'clock.", "en"),
    ]


async def test_greeting_waiting_message_is_german(spoken, profiles, monkeypatch):
    """AK-6: the first-turn greeting spoken as waiting message is German."""
    monkeypatch.setattr(pipeline, "stream_reply", _reply(
        ChatEvent("thinking_start", "du"), ChatEvent("token", "Sure."), ChatEvent("done"),
    ))
    p = _pipe("u-en", jwt_factory=lambda uid: f"jwt-{uid}")
    await p.run_text_turn("hi", speaker_user_id="u-en", speaker_display_name="Ann",
                          is_first_turn=True)
    assert spoken[0] == (config.SPEECH_GREETING_THINKING["known"].format(name="Ann"), "de")
    assert spoken[1] == ("Sure.", "en")


@pytest.mark.parametrize("error,key", [(ChatError("x"), "ai_failed")])
async def test_spoken_error_is_german_in_english_session(error, key, spoken, profiles, monkeypatch):
    """AK-6: spoken error messages always use the German voice."""
    async def _failing(*_a, **_k):
        raise error
        yield  # pragma: no cover

    monkeypatch.setattr(pipeline, "stream_reply", _failing)
    await _pipe("u-en").run_turn(b"x" * 100)
    assert spoken == [(config.SPEECH_ERRORS[key], "de")]


async def test_empty_transcript_error_is_german(spoken, profiles):
    p = _pipe("u-en")
    p._stt = FakeSTT("  ")
    await p.run_turn(b"x" * 100)
    assert spoken == [(config.SPEECH_ERRORS["stt_empty"], "de")]


async def test_rate_announced_when_first_audio_is_an_error(spoken, profiles):
    """AK-8: the client learns the rate even if the first audio is an error."""
    formats = []
    p = _pipe("u-en", formats=formats)
    p._stt = FakeSTT("  ")
    await p.run_turn(b"x" * 100)
    await p.run_turn(b"x" * 100)
    assert formats == [RATE]  # once per session, before the first chunk


async def test_language_change_applies_from_next_turn(spoken, profiles, monkeypatch):
    """EC-2: a changed profile language is used from the next request on."""
    monkeypatch.setattr(pipeline, "stream_reply", _reply(ChatEvent("token", "Answer."), ChatEvent("done")))
    p = _pipe("u-de")
    await p.run_turn(b"x" * 100)
    profiles["u-de"] = "en"
    await p.run_turn(b"x" * 100)
    assert [lang for _t, lang in spoken] == ["de", "en"]


async def test_voice_pe_speaker_switch(spoken, profiles, monkeypatch):
    """AK-3/AK-4/EC-6: each Voice PE turn uses the recognised speaker's language."""
    monkeypatch.setattr(pipeline, "stream_reply", _reply(ChatEvent("token", "Answer."), ChatEvent("done")))
    p = _pipe("guest", jwt_factory=lambda uid: f"jwt-{uid}", target_rate=48000)
    await p.run_text_turn("a")                              # nobody recognised
    await p.run_text_turn("b", speaker_user_id="u-en")      # English speaker
    await p.run_text_turn("c", speaker_user_id="u-de")      # German speaker
    assert [lang for _t, lang in spoken] == ["de", "en", "de"]


async def test_parallel_sessions_keep_their_language(spoken, profiles, monkeypatch):
    """EC-7: concurrent sessions of different languages do not mix."""
    async def _slow(*_a, **_k):
        for word in ("One.", "Two.", "Three."):
            await asyncio.sleep(0.01)
            yield ChatEvent("token", word + " ")
        yield ChatEvent("done")

    monkeypatch.setattr(pipeline, "stream_reply", _slow)
    await asyncio.gather(_pipe("u-en").run_turn(b"x"), _pipe("u-de").run_turn(b"x"))
    assert sorted(spoken) == sorted(
        [(w, "en") for w in ("One.", "Two.", "Three.")]
        + [(w, "de") for w in ("One.", "Two.", "Three.")]
    )


def test_thinking_message_type_still_str():
    assert isinstance(_ThinkingMessage("x"), str)


@pytest.mark.parametrize("value,expected", [
    (None, "de"), ("", "de"), (" EN ", "en"), ("deutsch", "de"), ("Englisch", "en"), ("fr", "fr"),
])
def test_normalize_language(value, expected):
    assert config.normalize_language(value) == expected


# --------------------------------------------------------------------------
# PROJ-159: spoken text is prepared, unspeakable sentences are skipped
# --------------------------------------------------------------------------

async def test_spoken_text_is_cleaned_and_language_table_applied(spoken, profiles, monkeypatch):
    monkeypatch.setattr(pipeline, "stream_reply", _reply(
        ChatEvent("token", "**Summe:** 5"), ChatEvent("token", " € am 15.01.2015 😊"),
        ChatEvent("token", " z. B. heute."), ChatEvent("done"),
    ))
    await _pipe("u-de").run_turn(b"x" * 100)
    assert spoken == [("Summe: 5 Euro am 15.01.2015 zum Beispiel heute.", "de")]


async def test_same_answer_english_table(spoken, profiles, monkeypatch):
    monkeypatch.setattr(pipeline, "stream_reply", _reply(
        ChatEvent("token", "It costs 5 € e.g. today."), ChatEvent("done"),
    ))
    await _pipe("u-en").run_turn(b"x" * 100)
    assert spoken == [("It costs 5 euros for example today.", "en")]


async def test_unspeakable_sentence_is_skipped_and_next_is_spoken(spoken, profiles, monkeypatch):
    monkeypatch.setattr(pipeline, "stream_reply", _reply(
        ChatEvent("token", "😊\nWeiter geht es."), ChatEvent("done"),
    ))
    await _pipe("u-de").run_turn(b"x" * 100)
    assert spoken == [("Weiter geht es.", "de")]


async def test_emoji_only_answer_is_silent_without_error_message(spoken, profiles, monkeypatch):
    monkeypatch.setattr(pipeline, "stream_reply", _reply(ChatEvent("token", "😊"), ChatEvent("done")))
    result = await _pipe("u-de").run_turn(b"x" * 100)
    assert spoken == []  # no TTS call, no "KI fehlgeschlagen"
    assert result is not None


async def test_empty_answer_still_announces_failure(spoken, profiles, monkeypatch):
    monkeypatch.setattr(pipeline, "stream_reply", _reply(ChatEvent("done")))
    await _pipe("u-de").run_turn(b"x" * 100)
    assert spoken == [(config.SPEECH_ERRORS["ai_failed"], "de")]


async def test_guest_greeting_waiting_message_has_no_question(spoken, profiles, monkeypatch):
    """PROJ-168 AK-1/AK-2: guest greeting is exact, then the LLM reply follows."""
    monkeypatch.setattr(pipeline, "stream_reply", _reply(
        ChatEvent("thinking_start", "du"), ChatEvent("token", "Sure."), ChatEvent("done"),
    ))
    p = _pipe("u-en", jwt_factory=lambda uid: f"jwt-{uid}")
    await p.run_text_turn("hi", speaker_user_id=None, speaker_display_name=None,
                          is_first_turn=True)
    assert spoken[0] == ("Hallo Gast, einen Moment…", "de")
    assert spoken[1][0] == "Sure."


def test_greeting_texts_have_no_question():
    """PROJ-168 AK-9."""
    for text in config.SPEECH_GREETING_THINKING.values():
        assert "?" not in text
        assert "was kann ich" not in text.lower()
