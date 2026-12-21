"""PROJ-157 — drop Whisper hallucinations in follow-up turns (Wyoming)."""
from __future__ import annotations

import asyncio
import logging

import pytest
from wyoming.audio import AudioChunk, AudioStart, AudioStop

from app import config, hallucination, speaker_db, speaker_id
from app.hallucination import HallucinationFilter, normalize
from app.pipeline import PipelineResult
from app.wyoming_transport import GatewayWyomingHandler

_IP = "192.0.2.10"


# --- matcher / loader -------------------------------------------------------

@pytest.mark.parametrize("text", [
    "Bis zum nächsten Mal.", "bis zum nächsten mal!", "Bis zum naechsten Mal",
    " Bis zum   nächsten Mal … ",
])
def test_normalized_match_variants(text):
    assert HallucinationFilter(["Bis zum nächsten Mal"]).matches(text)


def test_match_across_languages_and_eszett():
    f = HallucinationFilter(["Tschüss", "Thank you", "Gruß"])
    assert f.matches("Tschuess") and f.matches("THANK YOU.") and f.matches("Gruss")


def test_partial_match_does_not_count():
    f = HallucinationFilter(["Tschüss"])
    assert not f.matches("Tschüss, mach noch das Licht aus")
    assert not f.matches("Licht aus")
    assert not f.matches("")


def test_normalize():
    assert normalize("Amara.org-Community!") == "amaraorgcommunity"


def test_loader_valid(tmp_path):
    f = tmp_path / "p.yaml"
    f.write_text("phrases:\n  de:\n    - Tschüss\n  en:\n    - Bye\n")
    assert config.load_hallucination_phrases(str(f)) == ["Tschüss", "Bye"]


def test_loader_example_file_has_start_list():
    phrases = config.load_hallucination_phrases("config/hallucination-phrases.example.yaml")
    assert len(phrases) == 17 and "Danke" in phrases and "Bye" in phrases


@pytest.mark.parametrize("content", [None, "", "phrases: {}\n", "phrases: [a]\n", ": : :\n[", "phrases:\n  de: []\n"])
def test_loader_fallback(tmp_path, caplog, content):
    path = tmp_path / "p.yaml"
    if content is not None:
        path.write_text(content)
    with caplog.at_level(logging.WARNING):
        phrases = config.load_hallucination_phrases(str(path))
    assert len(phrases) == 17 and "Bis zum nächsten Mal" in phrases
    assert any(r.levelno == logging.WARNING for r in caplog.records)


# --- transport --------------------------------------------------------------

class _Pipeline:
    turns: list[str] = []

    def __init__(self, **kw):
        pass

    async def run_text_turn(self, transcript, **kw):
        _Pipeline.turns.append(transcript)
        return PipelineResult()


class _Handler(GatewayWyomingHandler):
    def __init__(self):
        self._device_mapping = {_IP: config.Device(name="Dev", room="Room")}
        self._info = None
        self._client_ip = _IP
        self._event_queue = asyncio.Queue()
        self._loop_task = None
        self.events = []

        class _W:
            def close(self): pass
            async def wait_closed(self): pass
        self.writer = _W()

    async def write_event(self, event):
        self.events.append(event)

    async def _announce_expired_timers(self, *a, **k):
        return None, False


class _Engine:
    def __init__(self, texts):
        self.texts = list(texts)

    async def transcribe(self, wav, lang):
        return self.texts.pop(0)


async def _run(monkeypatch, texts, speaker=None):
    _Pipeline.turns = []
    monkeypatch.setattr(config, "SILENCE_TIMEOUT_SECONDS", 0.5)
    monkeypatch.setattr("app.wyoming_transport.VoicePipeline", _Pipeline)
    monkeypatch.setattr("app.wyoming_transport._service_token_for", lambda uid: "tok")
    monkeypatch.setattr("app.wyoming_transport._token_for", lambda uid: "tok")
    eng = _Engine(texts)
    monkeypatch.setattr("app.wyoming_transport.get_engine", lambda: eng)
    monkeypatch.setattr(hallucination, "get_filter",
                        lambda: HallucinationFilter(["Bis zum nächsten Mal", "Danke"]))
    monkeypatch.setattr("app.wyoming_transport.get_hallucination_filter", hallucination.get_filter)
    if speaker:
        monkeypatch.setattr(speaker_db, "is_ready", lambda: True)

        async def _profiles():
            return [{"x": 1}]
        monkeypatch.setattr(speaker_db, "load_all_profiles", _profiles)
        monkeypatch.setattr(speaker_id, "is_ready", lambda: True)

        async def _ident(*a):
            uid, conf, name = speaker
            return speaker_id.Decision(uid, name, uid, conf, None, None, None, 0.75, 0.05, "all", uid is not None)
        monkeypatch.setattr(speaker_id, "identify_from_audio", _ident)
    h = _Handler()
    for _ in texts:
        await h.handle_event(AudioStart(rate=16000, width=2, channels=1).event())
        await h.handle_event(AudioChunk(rate=16000, width=2, channels=1, audio=b"\0" * 32000).event())
        await h.handle_event(AudioStop().event())
    await h._loop_task
    return h


async def test_followup_phrase_without_speaker_is_dropped(monkeypatch, caplog):
    with caplog.at_level(logging.INFO):
        h = await _run(monkeypatch, ["Licht an", "Bis zum nächsten Mal.", "Licht aus"])
    assert _Pipeline.turns == ["Licht an"]  # 3rd turn never processed: session ended
    assert [e.type for e in h.events].count("audio-start") == 1  # no output for dropped turn
    msg = [r.getMessage() for r in caplog.records if "discarded" in r.getMessage()]
    assert len(msg) == 1 and "turn=2" in msg[0] and "1.0s" in msg[0] and "Bis zum nächsten Mal." in msg[0]


async def test_followup_phrase_with_known_speaker_goes_on(monkeypatch):
    await _run(monkeypatch, ["Licht an", "Danke"], speaker=("u1", 0.9, "Anna"))
    assert _Pipeline.turns == ["Licht an", "Danke"]


async def test_first_turn_never_dropped(monkeypatch):
    await _run(monkeypatch, ["Danke"])
    assert _Pipeline.turns == ["Danke"]


async def test_followup_unknown_or_partial_text_goes_on(monkeypatch):
    await _run(monkeypatch, ["Licht an", "Licht aus", "Danke, mach das Licht aus"])
    assert len(_Pipeline.turns) == 3
