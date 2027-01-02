"""PROJ-188: after an empty archive search with a weak trigger the tasks are queried exactly once (AK-12 ... AK-15)."""
import asyncio

from app import lists_tools, streaming
from tests.test_streaming_calendar import _Exc, _FakeLLMClient, _text_round, _tool_call_round

SEARCH = {"type": "function", "function": {"name": "search_documents", "parameters": {}}}
MSG = "Wann ist die Steuererklärung fällig?"


def _run(monkeypatch, rounds, *, hits=False, error=False, lists=None):
    monkeypatch.setattr(streaming.httpx, "AsyncClient", _FakeLLMClient, raising=False)
    monkeypatch.setattr(streaming.httpx, "TimeoutException", _Exc, raising=False)
    monkeypatch.setattr(streaming.httpx, "HTTPError", _Exc, raising=False)
    _FakeLLMClient.rounds = list(rounds)
    _FakeLLMClient.payloads = []
    streaming.tools.tool_schema.return_value = [SEARCH]
    calls = []

    async def fake_execute(name, *a, **k):
        calls.append(name)
        if error:
            return {"error": "search_failed"}
        return {"results": [{"id": "d1", "title": "Steuer"}], "count": 1} if hits else {"results": [], "count": 0}
    monkeypatch.setattr(streaming.tools, "execute_tool", fake_execute)

    async def fake_lists(name, *a, **k):
        calls.append(name)
        return {"status": "lists", "items": [{"title": "Steuererklärung abgeben", "due": "2027-01-15"}]}
    monkeypatch.setattr(lists_tools, "execute", fake_lists)
    lt = lists if lists is not None else lists_tools.ListsTurn(enabled=True, lang="de", intent="archive", task_fallback=True)

    async def collect():
        return [sse.decode() async for sse, _ in streaming.stream_chat(
            user_message=MSG, history=[], system_prompt="s", user_id="u", archive_access=True, lang="de", lists=lt)]
    asyncio.run(collect())
    return calls


def test_empty_archive_forces_one_task_query_then_answer_hint(monkeypatch):
    calls = _run(monkeypatch, [_tool_call_round("search_documents", {"query": "Steuererklärung fällig"}),
                               _tool_call_round("lists_query_items", {"query": "Steuererklärung fällig"}), _text_round("Aus den Aufgaben.")])
    p = _FakeLLMClient.payloads
    assert calls == ["search_documents", "lists_query_items"]
    assert p[0]["tool_choice"] == "required" and not any(t["function"]["name"].startswith("lists_") for t in p[0]["tools"])
    assert p[1]["tool_choice"] == "required" and [t["function"]["name"] for t in p[1]["tools"]] == ["lists_query_items"]
    assert p[2]["messages"][-1]["content"] == streaming.TASK_ANSWER_HINT    # source + "nothing anywhere" wording (AK-13/14)
    assert len(p) == 3    # exactly one forced task query


def test_archive_hit_forces_no_task_query(monkeypatch):
    calls = _run(monkeypatch, [_tool_call_round("search_documents", {"query": "Steuererklärung fällig"}), _text_round("Im Archiv.")], hits=True)
    p = _FakeLLMClient.payloads
    assert calls == ["search_documents"] and len(p) == 2
    assert p[1].get("tool_choice") != "required"


def test_archive_error_forces_no_task_query(monkeypatch):    # EC-2
    calls = _run(monkeypatch, [_tool_call_round("search_documents", {"query": "Steuererklärung fällig"}), _text_round("Nicht verfügbar.")],
                 error=True)
    assert calls == ["search_documents"] and len(_FakeLLMClient.payloads) == 2


def test_no_lists_access_forces_no_task_query(monkeypatch):    # EC-3
    lt = lists_tools.ListsTurn(enabled=False, intent="archive", task_fallback=False)
    calls = _run(monkeypatch, [_tool_call_round("search_documents", {"query": "Steuererklärung fällig"}), _text_round("Nichts.")], lists=lt)
    assert calls == ["search_documents"] and len(_FakeLLMClient.payloads) == 2


def test_lists_down_adds_note_after_empty_archive(monkeypatch):    # EC-1
    lt = lists_tools.ListsTurn(enabled=False, intent="archive", lists_down=True)
    _run(monkeypatch, [_tool_call_round("search_documents", {"query": "Preisliste"}), _text_round("Nichts.")], lists=lt)
    assert _FakeLLMClient.payloads[1]["messages"][-1]["content"] == streaming.LISTS_DOWN_HINT
