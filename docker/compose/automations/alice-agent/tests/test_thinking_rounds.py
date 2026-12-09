"""PROJ-152: thinking only in the first round and the answer round (AK-1..6, AK-10, EC-1, EC-2, EC-5)."""
import json

from app import streaming
from tests.test_agent_core import _FakeLLMClient, _events, _run_stream
from tests.test_streaming_calendar import _text_round, _tokens, _tool_call_round

TOOL = _tool_call_round("does_not_exist", {})


def _thinking_round(think, text):
    return [{"choices": [{"delta": {"reasoning_content": think}}]}] + _text_round(text)


def _think_flags():
    return ["chat_template_kwargs" not in p for p in _FakeLLMClient.payloads]


def _run(monkeypatch, rounds, think=True, **kw):
    monkeypatch.setattr(streaming, "OLLAMA_THINK", think)
    return _run_stream(monkeypatch, rounds, **kw)


def test_ak1_ak2_only_first_and_answer_round_think(monkeypatch):
    # rounds 1..3 call a tool, round 4 (no thinking) starts to write the answer -> repeated with thinking
    out = _run(monkeypatch, [TOOL, TOOL, TOOL, _text_round("Antwort ohne Denken"),
                             _thinking_round("ich rechne", "Antwort")])
    assert _think_flags() == [True, False, False, False, True]
    assert _tokens([e for e, _ in out]) == "Antwort"


def test_ak3_text_of_a_round_without_thinking_is_never_the_answer(monkeypatch):
    out = _run(monkeypatch, [TOOL, _text_round("ungeprüft"), _thinking_round("denke", "geprüft")])
    text = _tokens([e for e, _ in out])
    assert text == "geprüft" and "ungeprüft" not in out[-2][1]["final_text"]


def test_ak4_no_tool_call_is_one_round_with_thinking(monkeypatch):
    _run(monkeypatch, [_thinking_round("denke", "Hallo")])
    assert _think_flags() == [True] and len(_FakeLLMClient.payloads) == 1


def test_ak5_thinking_off_requests_no_thinking_in_any_round(monkeypatch):
    _run(monkeypatch, [TOOL, TOOL, _text_round("fertig")], think=False)
    assert _think_flags() == [False, False, False]


def test_ak6_thinking_events_only_from_first_and_answer_round(monkeypatch):
    out = _run(monkeypatch, [_thinking_round("erste", "")[:1] + TOOL, TOOL,
                             _text_round("x"), _thinking_round("letzte", "Antwort")])
    thinking = [e["content"] for e in _events(out) if e["type"] == "thinking"]
    assert thinking == ["erste", "letzte"]
    assert out[-2][1]["thinking_text"] == "ersteletzte"
    assert {e["type"] for e in _events(out)} <= {"thinking_start", "thinking", "tool_start", "tool_end",
                                                 "token", "done"}


def test_ec1_answer_round_may_still_call_a_tool(monkeypatch):
    _run(monkeypatch, [TOOL, _text_round("x"), TOOL, _text_round("y"), _thinking_round("d", "Ende")])
    # round 1 thinks, round 2 probes (text), repeat with thinking calls a tool, next round probes, repeat answers
    assert _think_flags() == [True, False, True, False, True]


def test_ec2_round_limit_answer_round_thinks_and_repeat_does_not_use_up_rounds(monkeypatch):
    monkeypatch.setattr(streaming, "MAX_TOOL_ROUNDS", 2)
    out = _run(monkeypatch, [TOOL, TOOL, _thinking_round("d", "Limit-Antwort")])
    assert _think_flags() == [True, False, True]
    assert "tools" not in _FakeLLMClient.payloads[2]
    assert _tokens([e for e, _ in out]) == "Limit-Antwort"


def test_ak10_voice_same_behaviour(monkeypatch):
    out = _run(monkeypatch, [TOOL, _text_round("x"), _thinking_round("d", "Sprache")], strip_links=True)
    assert _think_flags() == [True, False, True] and _tokens([e for e, _ in out]) == "Sprache"
