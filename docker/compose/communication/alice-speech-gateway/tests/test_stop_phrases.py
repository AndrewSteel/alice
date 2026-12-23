"""PROJ-170 — stop words end the Wyoming session silently."""
from __future__ import annotations

import logging

import pytest

from app import config, hallucination
from app.hallucination import HallucinationFilter
from tests.test_hallucination_filter import _Pipeline, _run

_STOP = ["stopp", "halt", "hör auf", "das wars"]


@pytest.fixture(autouse=True)
def _stop_list(monkeypatch):
    monkeypatch.setattr("app.wyoming_transport.get_stop_filter", lambda: HallucinationFilter(_STOP))


def _stops(caplog):
    return [r.getMessage() for r in caplog.records if "stop word" in r.getMessage()]


async def test_followup_stop_word_ends_session(monkeypatch, caplog):
    with caplog.at_level(logging.INFO):
        h = await _run(monkeypatch, ["Licht an", "Stopp!", "Licht aus"])
    assert _Pipeline.turns == ["Licht an"]
    assert [e.type for e in h.events].count("audio-start") == 1
    msg = _stops(caplog)
    assert len(msg) == 1 and "turn=2" in msg[0] and "Stopp!" in msg[0] and "device=" in msg[0]


async def test_first_turn_stop_word(monkeypatch, caplog):
    with caplog.at_level(logging.INFO):
        await _run(monkeypatch, ["Halt."])
    assert _Pipeline.turns == [] and len(_stops(caplog)) == 1


async def test_known_speaker_also_ends(monkeypatch):
    await _run(monkeypatch, ["Licht an", "Stopp"], speaker=("u1", 0.9, "Anna"))
    assert _Pipeline.turns == ["Licht an"]


async def test_unknown_speaker_also_ends(monkeypatch):
    await _run(monkeypatch, ["Licht an", "Stopp"], speaker=(None, 0.1, None))
    assert _Pipeline.turns == ["Licht an"]


@pytest.mark.parametrize("text", ["Halt die Heizung auf 20 Grad", "Stopp den Timer in der Küche", "Stopp. Danke."])
async def test_sentences_remain_requests(monkeypatch, text):
    await _run(monkeypatch, ["Licht an", text])
    assert _Pipeline.turns == ["Licht an", text]


@pytest.mark.parametrize("text", ["Hör auf!", "hoer auf", "Das war's.", "  STOPP  "])
def test_normalisation(text):
    assert HallucinationFilter(_STOP).matches(text)


def test_example_list_content():
    phrases = config.load_stop_phrases("config/stop-phrases.example.yaml")
    for p in ["stopp", "stop", "halt", "ruhe", "abbrechen", "schluss", "ende",
              "sei still", "hör auf", "das reicht", "das wars"]:
        assert p in phrases
    assert "ausschalten" not in phrases


@pytest.mark.parametrize("content", [None, "", "phrases: {}\n", "phrases: [a]\n", "phrases:\n  de: []\n"])
def test_missing_or_empty_list_warns_and_matches_nothing(tmp_path, caplog, content):
    path = tmp_path / "s.yaml"
    if content is not None:
        path.write_text(content)
    with caplog.at_level(logging.WARNING):
        phrases = config.load_stop_phrases(str(path))
    assert phrases == []
    assert any(r.levelno == logging.WARNING for r in caplog.records)
    assert not HallucinationFilter(phrases).matches("Stopp")


def test_get_stop_filter_uses_loader(monkeypatch):
    hallucination.get_stop_filter.cache_clear()
    monkeypatch.setattr(config, "load_stop_phrases", lambda: ["ruhe"])
    assert hallucination.get_stop_filter().matches("Ruhe!")
    hallucination.get_stop_filter.cache_clear()
