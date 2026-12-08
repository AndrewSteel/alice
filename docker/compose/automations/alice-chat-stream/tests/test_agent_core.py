"""PROJ-134: agent core — tool registry (AK-1..4), tool loop (AK-12..15), model per task (AK-16/17),
answer rules (AK-26/27), no n8n for Home Assistant (AK-25)."""
import asyncio
import importlib.util
import json
import re
from pathlib import Path

import pytest

from app import memory, registry, streaming
from tests.test_streaming_calendar import _Exc, _FakeLLMClient, _FakeStreamResp, _text_round, _tokens, _tool_call_round

APP = Path(__file__).parent.parent
_spec = importlib.util.spec_from_file_location("app._tools_agent_core", APP / "app" / "tools.py")
real_tools = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(real_tools)


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
class _PostResp:
    def __init__(self, data, status=200):
        self.data, self.status_code = data, status

    def json(self):
        return self.data


class _ToolClient(_FakeLLMClient):
    """LLM stream as in the other tests + `post` for tool services."""
    posts: list = []
    result: dict = {}

    async def post(self, url, json=None, timeout=None):
        _ToolClient.posts.append((url, json))
        return _PostResp(_ToolClient.result)


def _patch_httpx(monkeypatch, client=_ToolClient):
    monkeypatch.setattr(streaming.httpx, "AsyncClient", client, raising=False)
    monkeypatch.setattr(streaming.httpx, "TimeoutException", _Exc, raising=False)
    monkeypatch.setattr(streaming.httpx, "HTTPError", _Exc, raising=False)


def _run_stream(monkeypatch, rounds, tools_module=real_tools, **kw):
    _patch_httpx(monkeypatch)
    monkeypatch.setattr(streaming, "tools", tools_module)
    _FakeLLMClient.rounds, _FakeLLMClient.payloads, _ToolClient.posts = list(rounds), [], []

    async def collect():
        return [(sse.decode(), side) async for sse, side in streaming.stream_chat(
            user_message="x", history=[], system_prompt="s", user_id="user-1", **kw)]
    return asyncio.run(collect())


def _events(out):
    return [json.loads(e[6:]) for e, _ in out if e.startswith("data: {")]


def _tool_msgs():
    return [m for p in _FakeLLMClient.payloads for m in p["messages"] if m.get("role") == "tool"]


# ---------------------------------------------------------------------------
# AK-2: tool lists unchanged
# ---------------------------------------------------------------------------
def test_tool_lists_identical_to_the_recorded_ones(monkeypatch):
    golden = json.loads((Path(__file__).parent / "golden_tool_schema.json").read_text())
    for ha in (False, True):
        monkeypatch.setattr(real_tools.ha_tool.ha_path, "HA_TOKEN", "t" if ha else "")
        for archive in (False, True):
            assert real_tools.tool_schema(archive) == golden[f"ha={ha},archive={archive}"], (ha, archive)


# ---------------------------------------------------------------------------
# AK-1: a new tool with one entry
# ---------------------------------------------------------------------------
def test_new_tool_with_one_entry(monkeypatch):
    _ToolClient.result = {"count": 2, "results": [{"name": "a"}, {"name": "b"}]}
    monkeypatch.setattr(real_tools, "ARCHIVE_TOOLS_URL", "http://alice-search-tools:8023")
    url = "http://new-service:9000"
    spec = registry.ToolSpec(
        "search_recipes", "Sucht Rezepte.", {"type": "object", "properties": {"q": {"type": "string"}}},
        registry.http_service(lambda: url, {"error": "recipes_unavailable"}, lambda: 5.0),
        status=lambda args: f"Suche Rezepte nach '{args.get('q')}'…")
    real_tools.REGISTRY.register(spec)
    try:
        assert "search_recipes" in {t["function"]["name"] for t in real_tools.tool_schema(False)}
        out = _run_stream(monkeypatch, [_tool_call_round("search_recipes", {"q": "Pasta"}), _text_round("Zwei Rezepte.")])
    finally:
        real_tools.REGISTRY.unregister("search_recipes")
    first_tools = {t["function"]["name"] for t in _FakeLLMClient.payloads[0]["tools"]}
    assert "search_recipes" in first_tools
    assert _ToolClient.posts == [("http://new-service:9000/internal/tools/search_recipes",
                                  {"user_id": "user-1", "arguments": {"q": "Pasta"}})]
    start = next(e for e in _events(out) if e.get("type") == "tool_start")
    assert start["status"] == "Suche Rezepte nach 'Pasta'…"
    assert any("Rezepte" in m["content"] or '"count": 2' in m["content"] for m in _tool_msgs())


def test_duplicate_tool_name_fails_at_registration():
    with pytest.raises(ValueError, match="already registered"):
        real_tools.REGISTRY.register(registry.ToolSpec("recall", "x", {}, real_tools._recall_handler))


# ---------------------------------------------------------------------------
# AK-3 / AK-4
# ---------------------------------------------------------------------------
def test_wiki_and_archive_denied_without_access():
    for name in sorted(real_tools.ARCHIVE_TOOLS | real_tools.WIKI_TOOLS):
        res = asyncio.run(real_tools.execute_tool(name, {}, "u", None, archive_access=False))
        assert res["error"] == "access_denied"


def test_unknown_tool_gives_error_result_and_loop_continues(monkeypatch):
    out = _run_stream(monkeypatch, [_tool_call_round("does_not_exist", {}), _text_round("Das Werkzeug gibt es nicht.")])
    assert "Unbekanntes Tool" in _tool_msgs()[0]["content"]
    assert _tokens([e for e, _ in out]) == "Das Werkzeug gibt es nicht."
    assert len(_FakeLLMClient.payloads) == 2


# ---------------------------------------------------------------------------
# AK-12: rounds configurable
# ---------------------------------------------------------------------------
def test_round_limit_is_configurable(monkeypatch):
    monkeypatch.setattr(streaming, "MAX_TOOL_ROUNDS", 2)
    rounds = [_tool_call_round("does_not_exist", {})] * 2 + [_text_round("Ende.")]
    out = _run_stream(monkeypatch, rounds)
    payloads = _FakeLLMClient.payloads
    assert len(payloads) == 3 and "tools" in payloads[1] and "tools" not in payloads[2]
    assert _tokens([e for e, _ in out]) == "Ende."


def test_round_limit_default_is_four():
    assert streaming.MAX_TOOL_ROUNDS == 4 and streaming.TOOL_RESULT_MAX_CHARS == 12000


# ---------------------------------------------------------------------------
# AK-13: truncation with a fixed notice
# ---------------------------------------------------------------------------
def _big_tool(monkeypatch, size):
    real_tools.REGISTRY.register(registry.ToolSpec(
        "big", "x", {"type": "object", "properties": {}}, _const({"data": "y" * size})))


def _const(value):
    async def handler(name, args, ctx):
        return dict(value)
    return handler


def test_large_result_is_truncated_marked_and_notice_appended(monkeypatch):
    _big_tool(monkeypatch, 20000)
    try:
        out = _run_stream(monkeypatch, [_tool_call_round("big", {}), _text_round("Hier die Daten.")])
    finally:
        real_tools.REGISTRY.unregister("big")
    content = json.loads(_tool_msgs()[0]["content"])
    assert content["truncated"] is True and content["shown_chars"] == 12000 and content["total_chars"] > 20000
    assert content["note"] and len(content["partial_result"]) == 12000
    text = _tokens([e for e, _ in out])
    assert text.startswith("Hier die Daten.") and text.endswith(streaming._INCOMPLETE_NOTICE["de"][0])


def test_result_exactly_at_the_limit_is_not_truncated():
    text = "x" * streaming.TOOL_RESULT_MAX_CHARS
    assert streaming._limit_result(text) == (text, False)
    assert streaming._limit_result(text + "x")[1] is True


def test_notice_voice_is_short_without_markdown_and_follows_language(monkeypatch):
    _big_tool(monkeypatch, 20000)
    try:
        out = _run_stream(monkeypatch, [_tool_call_round("big", {}), _text_round("Fertig.")], strip_links=True, lang="en")
    finally:
        real_tools.REGISTRY.unregister("big")
    text = _tokens([e for e, _ in out])
    assert text.endswith(streaming._INCOMPLETE_NOTICE["en"][1])
    assert not re.search(r"[*_#`\[]", streaming._INCOMPLETE_NOTICE["en"][1] + streaming._INCOMPLETE_NOTICE["de"][1])


def test_small_result_has_no_notice(monkeypatch):
    out = _run_stream(monkeypatch, [_tool_call_round("does_not_exist", {}), _text_round("Fertig.")])
    assert _tokens([e for e, _ in out]) == "Fertig."


# ---------------------------------------------------------------------------
# AK-14: context overflow ends with an answer
# ---------------------------------------------------------------------------
class _OverflowResp:
    def __init__(self, status, body):
        self.status_code, self._body = status, body

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def aread(self):
        return self._body.encode()

    async def aiter_lines(self):
        raise AssertionError("an error response must not be read as a stream")
        yield


class _OverflowClient(_ToolClient):
    status, body = 400, '{"error":{"message":"request (20000 tokens) exceeds the available context size","type":"exceed_context_size_error"}}'

    def stream(self, method, url, json=None, headers=None):
        _FakeLLMClient.payloads.append(json)
        if len(_FakeLLMClient.payloads) >= 2:
            return _OverflowResp(self.status, self.body)
        return _FakeStreamResp(_FakeLLMClient.rounds.pop(0))


def _run_overflow(monkeypatch, **kw):
    _patch_httpx(monkeypatch, _OverflowClient)
    monkeypatch.setattr(streaming, "tools", real_tools)
    _FakeLLMClient.rounds, _FakeLLMClient.payloads = [_tool_call_round("recall_x", {})], []
    real_tools.REGISTRY.register(registry.ToolSpec(
        "recall_x", "x", {"type": "object", "properties": {}}, _const({"count": 3, "results": [1, 2, 3]})))

    async def collect():
        return [sse.decode() async for sse, _ in streaming.stream_chat(
            user_message="x", history=[], system_prompt="s", user_id="u", **kw)]
    try:
        return asyncio.run(collect())
    finally:
        real_tools.REGISTRY.unregister("recall_x")


def test_context_overflow_mid_loop_ends_with_incomplete_answer(monkeypatch):
    events = _run_overflow(monkeypatch)
    text = _tokens(events)
    assert "unvollständig" in text and "recall_x" in text
    assert not any(json.loads(e[6:]).get("type") == "error" for e in events if e.startswith("data: {"))
    assert events[-1] == "data: [DONE]\n\n" and any('"type": "done"' in e for e in events)


def test_context_overflow_voice_is_short(monkeypatch):
    text = _tokens(_run_overflow(monkeypatch, strip_links=True))
    assert "recall_x" not in text and "unvollständig" in text and len(text) < 120


def test_other_llm_errors_stay_errors(monkeypatch):
    monkeypatch.setattr(_OverflowClient, "status", 500)
    monkeypatch.setattr(_OverflowClient, "body", "boom")
    events = _run_overflow(monkeypatch)
    assert any(json.loads(e[6:]).get("type") == "error" for e in events if e.startswith("data: {"))


def test_overflow_detection():
    assert streaming._is_context_overflow(400, "exceeds the available context size")
    assert streaming._is_context_overflow(400, "maximum context length is 8192 tokens")
    assert not streaming._is_context_overflow(500, "context")
    assert not streaming._is_context_overflow(400, "invalid json")


# ---------------------------------------------------------------------------
# AK-16 / AK-17: model per task
# ---------------------------------------------------------------------------
def test_chat_uses_chat_model(monkeypatch):
    monkeypatch.setattr(streaming, "CHAT_MODEL", "chat-model")
    _run_stream(monkeypatch, [_text_round("Hallo.")])
    assert _FakeLLMClient.payloads[0]["model"] == "chat-model"


def test_title_uses_title_model(monkeypatch):
    sent = []

    class _Client:
        def __init__(self, timeout):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, url, json=None, headers=None):
            sent.append(json["model"])
            return _PostResp({"choices": [{"message": {"content": "Titel"}}]})

    class _Pool:
        async def execute(self, *a):
            pass

    monkeypatch.setattr(memory.httpx, "AsyncClient", _Client)
    monkeypatch.setattr(memory, "pool", lambda: _Pool())
    monkeypatch.setattr(memory, "TITLE_MODEL", "title-model")
    asyncio.run(memory._generate_title("s", "f", "a"))
    assert sent == ["title-model"]


def test_models_default_to_the_existing_one(monkeypatch):
    monkeypatch.delenv("LLM_MODEL_CHAT", raising=False)
    monkeypatch.delenv("LLM_MODEL_TITLE", raising=False)
    assert streaming.CHAT_MODEL == streaming.OLLAMA_MODEL
    assert memory.TITLE_MODEL == memory.OLLAMA_MODEL


# ---------------------------------------------------------------------------
# AK-26 / AK-27: answer rules
# ---------------------------------------------------------------------------
def test_answer_rules_only_with_archive_access():
    with_rules = memory.build_system_prompt({"preferences": {"sprache": "de"}}, archive_access=True)
    assert "Antwortregeln" in with_rules and "Quelle" in with_rules and "rate nie" in with_rules.lower()
    assert "rechne" in with_rules and "gekürzt" in with_rules
    assert "Answer rules" in memory.build_system_prompt({"preferences": {"sprache": "en"}}, archive_access=True)
    without = memory.build_system_prompt({"preferences": {"sprache": "de"}}, archive_access=False)
    assert "Antwortregeln" not in without and "Quelle" not in without


# ---------------------------------------------------------------------------
# AK-25: no n8n for Home Assistant
# ---------------------------------------------------------------------------
def test_no_n8n_ha_setting_left():
    for f in list((APP / "app").glob("*.py")) + [APP / ".env.example", APP / "compose.yml"]:
        assert "N8N_TOOL_HA_URL" not in f.read_text(), f


# ---------------------------------------------------------------------------
# Regression (deploy 2026-12-08): `lang` re-assigned inside event_generator made
# it a local there → UnboundLocalError on every LLM_ONLY chat.
# ---------------------------------------------------------------------------
def test_event_generator_does_not_shadow_endpoint_variables():
    import symtable

    top = symtable.symtable((APP / "app" / "main.py").read_text(), "main.py", "exec")
    endpoint = next(c for c in top.get_children() if c.get_name() == "stream_chat_endpoint")
    gen = next(c for c in endpoint.get_children() if c.get_name() == "event_generator")
    outer = {s.get_name() for s in endpoint.get_symbols() if s.is_assigned()}
    inner = {s.get_name() for s in gen.get_symbols() if s.is_local() and s.is_assigned()}
    assert outer & inner - {"exc"} == set()
