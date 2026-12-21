"""PROJ-164 — fast path executes only matches that fit the wording."""
import asyncio
import time

import pytest

import app.ha_path as ha_path
import app.memory as memory
from app.fit_check import reject_reason
from app.ha_path import IntentMatch, decide_path


def run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


# (part, domain, service, timer_action, expected reason)
CASES = [
    ("Leg eine Automation an: um 23 Uhr Bürolicht aus", "light", "light.turn_on", None, "time_reference"),
    ("Schalte um 23 Uhr das Bürolicht aus", "light", "light.turn_off", None, "time_reference"),
    ("Mach das Licht in 10 Minuten aus", "light", "light.turn_off", None, "time_reference"),
    ("Turn off the light at 11 pm", "light", "light.turn_off", None, "time_reference"),
    ("Mach das Licht an, wenn ich zu Hause bin", "light", "light.turn_on", None, "time_reference"),
    ("Mach das Licht aus", "light", "light.turn_on", None, "direction"),
    ("Mach das Licht an", "light", "light.turn_off", None, "direction"),
    ("Schalte das Licht an der Decke aus", "light", "light.turn_on", None, "direction"),
    ("Close the blinds", "cover", "cover.open_cover", None, "direction"),
    ("Bis zum nächsten Mal.", "timer", "timer.query", "query", "timer_reference"),
    ("Stell 5 Minuten", "timer", "timer.query", "query", "timer_reference"),
    ("Ich sitze im Büro im Dunkeln, mach es mal heller.", "switch", "switch.turn_on", None, "domain"),
    ("Mach die Heizung wärmer", "light", "light.turn_on", None, "domain"),
    # fits
    ("Licht an", "light", "light.turn_on", None, None),
    ("Schalte das Licht im Büro aus", "light", "light.turn_off", None, None),
    ("Mach den Brunnen aus", "switch", "switch.turn_off", None, None),
    ("Rollo auf", "cover", "cover.open_cover", None, None),
    ("Rollo auf 50 Prozent", "cover", "cover.set_cover_position", None, None),
    ("Dimme das Licht auf 50 Prozent", "light", "light.turn_on", None, None),
    ("Stell die Heizung auf 21 Grad", "climate", "climate.set_temperature", None, None),
    ("Mach das Licht heller und die Heizung wärmer", "climate", "climate.set_temperature", None, None),
    ("Schalte die Heizung Büro aus", "climate", "climate.turn_off", None, None),
    ("Anlage an", "switch", "switch.turn_on", None, None),
    ("Stell einen Timer auf 5 Minuten", "timer", "timer.set", "set", None),
    ("Stell 5 Minuten", "timer", "timer.set", "set", None),
    ("Wecke mich in 10 Minuten", "timer", "timer.set", "set", None),
    ("Verlängere den Timer um 3 Minuten", "timer", "timer.extend", "extend", None),
    ("Wie lange läuft der Timer noch?", "timer", "timer.query", "query", None),
    ("Lösche den Kartoffel-Timer", "timer", "timer.delete", "delete", None),
]


@pytest.mark.parametrize("part,domain,service,action,expected", CASES)
def test_reject_reason(part, domain, service, action, expected):
    assert reject_reason(part, domain, service, action) == expected


def test_device_name_beats_domain_keyword():
    assert reject_reason("Schalte die Lampe Büro aus", "switch", "switch.turn_off", None) == "domain"
    assert reject_reason("Schalte die Lampe Büro aus", "switch", "switch.turn_off", None,
                         names_entity=True) is None


def test_checks_are_fast():
    t0 = time.perf_counter()
    for i in range(2000):
        for c in CASES[:10]:
            reject_reason(c[0], c[1], c[2], c[3])
    assert (time.perf_counter() - t0) / 20000 < 0.001


@pytest.fixture
def stub(monkeypatch):
    table = {c[0].lower().strip(" ."): c for c in CASES}

    async def fake(part, client):
        c = table.get(part.lower().strip(" ."))
        if not c:
            return IntentMatch(matched=False, certainty=0.0)
        return IntentMatch(matched=True, certainty=0.95, entity_id="x.y", domain=c[1], service=c[2])
    monkeypatch.setattr(ha_path, "lookup_intent", fake)
    monkeypatch.setattr(ha_path, "_load_area_names", lambda: asyncio.sleep(0, ["Büro"]))
    monkeypatch.setattr(ha_path, "_load_entity_name_index", lambda: asyncio.sleep(0, [("Lampe-Steckdose", "switch.l")]))
    monkeypatch.setattr(ha_path, "_load_area_entities", lambda a, d: asyncio.sleep(0, ["x.y"]))


def test_one_rejected_part_sends_whole_request_to_llm(stub):
    d = run(decide_path("Licht an und Schalte um 23 Uhr das Bürolicht aus", None))
    assert d.path == "LLM_ONLY" and d.fit_reasons == ["time_reference"]


def test_decide_logs_one_entry_per_rejected_part(stub, caplog):
    with caplog.at_level("INFO", logger="alice-agent.ha_path"):
        d = run(decide_path("Bis zum nächsten Mal.", None))
    assert d.path == "LLM_ONLY" and d.fit_reasons == ["timer_reference"]
    assert caplog.text.count("fast path skipped: timer_reference") == 1


def test_fitting_command_unchanged(stub, caplog):
    with caplog.at_level("INFO", logger="alice-agent.ha_path"):
        d = run(decide_path("Licht an", None))
    assert d.path == "HA_FAST" and not d.fit_reasons
    assert "fast path skipped" not in caplog.text


def test_check_fit_off_for_llm_tool(stub):
    d = run(decide_path("Bis zum nächsten Mal.", None, check_fit=False))
    assert not d.fit_reasons


def test_time_rule_in_user_language():
    assert "zeitgesteuerte" in memory.time_reference_rule("deutsch")
    assert "timed device commands" in memory.time_reference_rule("en")
