"""PROJ-165: a forced round without tool call is not repeated; one fallback round, pleasantries need no search."""
import asyncio
import json

import pytest

from app import answer_quality, streaming
from tests.test_streaming_calendar import (
    _Exc, _FakeLLMClient, _text_round, _tokens, _tool_call_round,
)

SEARCH = {"type": "function", "function": {"name": "search_documents", "parameters": {}}}
OTHER = {"type": "function", "function": {"name": "recall", "parameters": {}}}


def _length_round(text=""):
    return [{"choices": [{"delta": {"content": text}, "finish_reason": "length"}], "usage": {"completion_tokens": 7}}]


def _run(monkeypatch, rounds, message, archive=True):
    monkeypatch.setattr(streaming.httpx, "AsyncClient", _FakeLLMClient, raising=False)
    monkeypatch.setattr(streaming.httpx, "TimeoutException", _Exc, raising=False)
    monkeypatch.setattr(streaming.httpx, "HTTPError", _Exc, raising=False)
    _FakeLLMClient.rounds = list(rounds)
    _FakeLLMClient.payloads = []
    streaming.tools.tool_schema.return_value = [SEARCH, OTHER]

    async def fake_execute(*a, **k):
        return {"results": [], "count": 0}
    monkeypatch.setattr(streaming.tools, "execute_tool", fake_execute)

    async def collect():
        return [sse.decode() async for sse, _ in streaming.stream_chat(
            user_message=message, history=[], system_prompt="s", user_id="u", archive_access=archive, lang="en")]
    return asyncio.run(collect())


def test_always_length_gives_two_calls_and_error(monkeypatch):
    events = _run(monkeypatch, [_length_round()] * 6, "Wann kam die Stromrechnung?")
    p = _FakeLLMClient.payloads
    assert len(p) == 2
    assert p[0]["tool_choice"] == "required"
    assert p[1]["tool_choice"] == "auto" and p[1]["chat_template_kwargs"] == {"enable_thinking": False}
    assert {t["function"]["name"] for t in p[1]["tools"]} == {"search_documents", "recall"}
    # same conversation; only the hint of the search duty round is gone (PROJ-151)
    assert p[0]["messages"][-1]["content"] == streaming.SEARCH_ROUND_HINT
    assert p[1]["messages"] == p[0]["messages"][:-1]
    errors = [json.loads(e[6:]) for e in events if e.startswith('data: {"type": "error"')]
    assert errors and errors[0]["code"] == streaming.NO_ANSWER_ERROR_CODE
    assert events[-1].strip() == "data: [DONE]"


def test_fallback_text_is_streamed_and_forced_text_dropped(monkeypatch):
    events = _run(monkeypatch, [_text_round("dropped"), _text_round("Gern geschehen.")], "Wann kam die Rechnung?")
    assert _tokens(events) == "Gern geschehen."
    assert len(_FakeLLMClient.payloads) == 2


def test_no_duty_after_fallback_tool_call(monkeypatch):
    # fallback calls a tool (nothing found); the search duty must not come back
    events = _run(monkeypatch, [_length_round(), _tool_call_round("search_documents", {"query": "x"}),
                                _text_round("Nichts gefunden.")], "Wann kam die Rechnung?")
    p = _FakeLLMClient.payloads
    assert [x.get("tool_choice") for x in p] == ["required", "auto", None]   # later rounds free (no duty)
    assert _tokens(events).startswith("Nichts gefunden.")


def test_normal_forced_round_unchanged(monkeypatch):
    _run(monkeypatch, [_tool_call_round("search_documents", {"query": "x"}), _text_round("ok")],
         "Wann kam die Rechnung?")
    assert _FakeLLMClient.payloads[0]["tool_choice"] == "required"


def test_thanks_runs_free_first_round(monkeypatch):
    events = _run(monkeypatch, [_text_round("Gern geschehen.")], "Vielen Dank.")
    assert len(_FakeLLMClient.payloads) == 1
    assert "tool_choice" not in _FakeLLMClient.payloads[0]
    assert _tokens(events) == "Gern geschehen."


@pytest.mark.parametrize("msg", [
    "Vielen Dank.", "Danke schön", "Dankeschön", "Danke sehr", "Super, danke!", "Alles klar", "Okay", "OK danke",
    "Passt", "Prima", "Bis später", "Bis dann", "Tschüss", "Gute Nacht", "Thank you", "Thanks a lot",
    "Okay, bye", "Good night",
])
def test_pleasantries_need_no_search(msg):
    assert answer_quality.needs_search(msg) is False


@pytest.mark.parametrize("msg", [
    "Danke, und wann kam die Stromrechnung?", "Okay, was hat die Versicherung gekostet?", "Vielen Dank für den Vertrag",
])
def test_pleasantry_plus_question_still_searches(msg):
    assert answer_quality.needs_search(msg) is True
