"""PROJ-162 — status questions never run as commands in the HA fast path."""
import asyncio
import time

import pytest

import app.ha_path as ha_path
import app.memory as memory
from app.ha_path import IntentMatch, decide_path, is_status_question


def run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


@pytest.mark.parametrize("text", [
    "Ist der Brunnen eingeschaltet?", "ist der brunnen an", "Läuft die Heizung im Bad?",
    "Brennt das Licht", "Steht das Fenster offen", "Hängt der Drucker im Netz", "Hat der Timer geklingelt",
    "Is the fountain on?", "Are the lights on", "Does the heating run", "Do we have light",
    "Wie warm ist es im Büro?", "Was ist mit dem Licht", "Welche Lampen sind an", "Welcher Raum ist warm",
    "Wo ist der Schlüssel", "Wann geht das Licht aus", "Warum ist es kalt", "Wieso brennt das Licht",
    "Wieviel Grad hat es", "Wie viel Grad hat es", "How warm is it", "What is on", "Which lights are on",
    "Where is it", "When does it end", "Why is it cold",
    "bitte ist das Licht an", "ist das Licht an?",
])
def test_status_questions(text):
    assert is_status_question(text)


@pytest.mark.parametrize("text", [
    "Kannst du das Licht anmachen?", "Könntest du das Licht anmachen", "Würdest du das Licht ausmachen",
    "Machst du bitte das Licht im Büro an?", "Magst du das Licht anmachen",
    "Can you turn on the light?", "Could you turn on the light", "Would you please turn on the light",
    "Will you turn on the light", "Kannst du bitte das Licht anmachen",
    "Licht an?", "Schalte den Brunnen aus", "Mach das Licht an", "Licht an", "Brunnen einschalten",
    "Weißt du ob das Licht an ist",
])
def test_commands_are_not_status_questions(text):
    assert not is_status_question(text)


def test_detection_is_fast():
    texts = ["Ist der Brunnen eingeschaltet?", "Kannst du das Licht anmachen?", "Licht an"]
    t0 = time.perf_counter()
    for i in range(3000):
        is_status_question(texts[i % 3])
    assert (time.perf_counter() - t0) / 3000 < 0.001


@pytest.fixture
def stub_lookup(monkeypatch):
    async def fake(part, client):
        p = part.lower()
        if "timer" in p:
            return IntentMatch(matched=True, certainty=0.9, domain="timer", service="timer.query")
        if "licht" in p:  # PROJ-164: domain fits the wording
            return IntentMatch(matched=True, certainty=0.95, entity_id="light.x", domain="light",
                               service="light.turn_on")
        if "brunnen" in p:
            return IntentMatch(matched=True, certainty=0.95, entity_id="switch.x", domain="switch",
                               service="switch.turn_on")
        return IntentMatch(matched=False, certainty=0.0)
    monkeypatch.setattr(ha_path, "lookup_intent", fake)
    monkeypatch.setattr(ha_path, "_load_area_names", lambda: asyncio.sleep(0, []))
    monkeypatch.setattr(ha_path, "_load_entity_name_index", lambda: asyncio.sleep(0, [("Brunnen", "switch.x")]))


def test_pure_status_question_goes_to_llm(stub_lookup, caplog):
    with caplog.at_level("INFO", logger="alice-agent.ha_path"):
        d = run(decide_path("Ist der Brunnen eingeschaltet?", None))
    assert d.path == "LLM_ONLY" and d.status_only and d.status_parts
    assert "fast path skipped: status question" in caplog.text


def test_greeting_plus_question_is_status_only(stub_lookup):
    d = run(decide_path("Alice, ist das Licht an?", None))
    assert d.path == "LLM_ONLY" and d.status_only


def test_mixed_goes_to_llm_with_tool(stub_lookup):
    d = run(decide_path("Mach das Licht im Büro an und ist der Brunnen eingeschaltet?", None))
    assert d.path == "LLM_ONLY" and d.status_parts and not d.status_only


def test_timer_question_is_exempt(stub_lookup, caplog):
    with caplog.at_level("INFO", logger="alice-agent.ha_path"):
        d = run(decide_path("Wie lange läuft der Timer noch?", None))
    assert not d.status_parts
    assert "status question" not in caplog.text


def test_no_status_question_unchanged(stub_lookup, caplog):
    with caplog.at_level("INFO", logger="alice-agent.ha_path"):
        d = run(decide_path("Kannst du das Licht anmachen?", None))
    assert d.path == "HA_FAST" and not d.status_parts
    assert "status question" not in caplog.text


def test_rule_in_user_language():
    assert "Zustandsfragen" in memory.status_question_rule("deutsch")
    assert "state questions" in memory.status_question_rule("en")
