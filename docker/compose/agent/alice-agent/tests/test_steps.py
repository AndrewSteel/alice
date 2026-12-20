"""PROJ-135: step data of the chat stream — sanitising, language-neutral keys, cloud marking, persistence data."""
import asyncio
import json
import os

from app import mcp_client, steps, streaming
from tests import test_archive_tools as ta
from tests.test_streaming_calendar import _FakeLLMClient, _text_round, _tool_call_round


def _events(raw):
    return [json.loads(e[len("data: "):]) for e, _ in raw if e.startswith("data: {")]


# ---- sanitising (AK-7 to AK-9, EC-3) ---------------------------------------------------------------
def test_long_value_cut_at_200():
    out = steps.sanitize_args({"a": "x" * 200, "b": "y" * 201})
    assert out["a"] == "x" * 200 and out["b"] == "y" * 200 + "…"


def test_credential_field_names_hidden():
    out = steps.sanitize_args({"API_Key": "abc", "Passwort": "p", "my_token": "t", "Authorization": "z",
                               "nested": {"client_secret": "s", "ok": "fine"}, "query": "strom"})
    assert out["API_Key"] == out["Passwort"] == out["my_token"] == out["Authorization"] == steps.HIDDEN
    assert out["nested"] == {"client_secret": steps.HIDDEN, "ok": "fine"} and out["query"] == "strom"


def test_credential_looking_values_hidden(monkeypatch):
    monkeypatch.setenv("SOME_SERVICE_TOKEN", "super-secret-value-123")
    jwt = "eyJhbGciOi.eyJzdWIiOiIx.c2lnbmF0dXJl"
    out = steps.sanitize_args({"a": "Bearer abc", "b": jwt, "c": "super-secret-value-123", "d": "normal text"})
    assert [out[k] for k in "abc"] == [steps.HIDDEN] * 3 and out["d"] == "normal text"
    assert "super-secret" not in steps.sanitize_raw('{"x": "super-secret-value-123"')


def test_raw_arguments_cut():
    assert steps.sanitize_raw("{" * 500).endswith("…")


# ---- keys ------------------------------------------------------------------------------------------
def test_status_and_summary_refs():
    assert steps.status_ref("search_documents", {"query": "Strom"}) == ("search_documents", {"query": "Strom"})
    assert steps.status_ref("search_documents", {})[0] == "search_documents_empty"
    assert steps.status_ref("unknown_tool", {}) == ("unknown_tool", {"tool": "unknown_tool"})
    assert steps.summary_ref("search_documents", True, {"results": [1, 2, 3]}) == ("found_documents", {"count": 3})
    assert steps.summary_ref("search_emails", True, {"results": []}) == ("none_emails", {})
    assert steps.error_ref({"error": "timeout"})[0] == "timeout"
    assert steps.error_ref({"error": "whatever"}) == ("generic", {"detail": "whatever"})


# ---- stream ----------------------------------------------------------------------------------------
def test_stream_events_and_log_carry_step_data(monkeypatch):
    log: list = []

    async def collect():
        return [(sse.decode(), side) async for sse, side in streaming.stream_chat(
            user_message="x", history=[], system_prompt="s", user_id="user-1", archive_access=True, tool_log=log)]
    rounds = [_tool_call_round("search_documents", {"query": "Strom", "api_key": "k"}), _text_round("ok")]
    monkeypatch.setattr(streaming.httpx, "AsyncClient", ta._ArchiveClient, raising=False)
    monkeypatch.setattr(streaming.httpx, "TimeoutException", ta._Exc, raising=False)
    monkeypatch.setattr(streaming.httpx, "HTTPError", ta._Exc, raising=False)
    monkeypatch.setattr(ta.real_tools, "ARCHIVE_TOOLS_URL", "http://alice-search-tools:8023")
    monkeypatch.setattr(streaming, "tools", ta.real_tools)
    _FakeLLMClient.rounds, _FakeLLMClient.payloads, ta._ArchiveClient.posts = list(rounds), [], []
    ta._ArchiveClient.results = {"search_documents": ta.DOC_RESULT}
    raw = asyncio.run(collect())
    evs = _events(raw)
    start = next(e for e in evs if e["type"] == "tool_start")
    end = next(e for e in evs if e["type"] == "tool_end")
    # legacy fields unchanged, new ones additive
    assert start["status"] == "Suche nach 'Strom'…" and start["query"] == "Strom" and end["summary"] == "1 Dokument gefunden"
    assert start["id"] == end["id"] == "c1" and start["origin"] == "own" and start["cloud"] is False
    assert start["args"] == {"query": "Strom", "api_key": steps.HIDDEN}
    assert start["status_key"] == "search_documents" and end["summary_key"] == "found_documents"
    assert end["summary_params"] == {"count": 1} and isinstance(end["duration_ms"], int)
    # log is shared with the caller and holds the same sanitised data (no raw secret)
    assert log and log[0]["v"] == 2 and log[0]["arguments"]["api_key"] == steps.HIDDEN and log[0]["duration_ms"] >= 0
    assert "api_key\": \"k\"" not in json.dumps(log)
    # the service still receives the real arguments (LLM path unchanged, AK-36)
    assert ta._ArchiveClient.posts[0][1]["arguments"] == {"query": "Strom", "api_key": "k"}


def test_invalid_json_arguments_shown_raw(monkeypatch):
    rounds = [[{"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "c9", "type": "function",
               "function": {"name": "nope", "arguments": "{bad Bearer abc"}}]}, "finish_reason": "tool_calls"}]}],
              _text_round("ok")]
    raw = ta._run(monkeypatch, rounds, {}, archive_access=False)
    start = next(e for e in _events(raw) if e["type"] == "tool_start")
    end = next(e for e in _events(raw) if e["type"] == "tool_end")
    assert start["args_raw"] == "{bad [hidden]"
    assert end["ok"] is False


def test_parallel_same_tool_steps_have_own_ids(monkeypatch):
    calls = [("search_documents", {"query": "a"}), ("search_documents", {"query": "b"})]
    rounds = [[{"choices": [{"delta": {"tool_calls": [
        {"index": i, "id": f"c{i}", "type": "function", "function": {"name": n, "arguments": json.dumps(a)}}
        for i, (n, a) in enumerate(calls)]}, "finish_reason": "tool_calls"}]}], _text_round("ok")]
    evs = _events(ta._run(monkeypatch, rounds, {"search_documents": ta.DOC_RESULT}))
    assert [e["id"] for e in evs if e["type"] == "tool_start"] == ["c0", "c1"]
    assert [e["id"] for e in evs if e["type"] == "tool_end"] == ["c0", "c1"]


# ---- cloud marking (AK-20, AK-21) ------------------------------------------------------------------
def test_registry_cloud_tool_marked(monkeypatch):
    from app import registry

    async def handler(name, args, ctx):
        return {"results": [1]}
    spec = registry.ToolSpec("cloud_probe", "d", {"type": "object", "properties": {}}, handler, cloud=True,
                             provider="ExampleCloud")
    ta.real_tools.REGISTRY.register(spec)
    try:
        monkeypatch.setattr(ta.real_tools, "ARCHIVE_TOOLS_URL", "http://alice-search-tools:8023")
        evs = _events(ta._run(monkeypatch, [_tool_call_round("cloud_probe", {}), _text_round("ok")], {}, archive_access=False))
    finally:
        ta.real_tools.REGISTRY.unregister("cloud_probe")
    start = next(e for e in evs if e["type"] == "tool_start")
    assert start["cloud"] is True and start["provider"] == "ExampleCloud"


def test_local_tool_not_marked(monkeypatch):
    evs = _events(ta._run(monkeypatch, [_tool_call_round("search_documents", {"query": "x"}), _text_round("ok")],
                          {"search_documents": ta.DOC_RESULT}))
    start = next(e for e in evs if e["type"] == "tool_start")
    assert start["cloud"] is False and "provider" not in start


def test_mcp_config_cloud_flag():
    cfg = mcp_client.parse_config(json.dumps([
        {"name": "web", "url": "http://x/mcp", "cloud": True, "provider": "Acme"},
        {"name": "local", "url": "http://y/mcp"}]))
    assert (cfg[0].cloud, cfg[0].provider, cfg[1].cloud, cfg[1].provider) == (True, "Acme", False, None)
    view = mcp_client.McpView(mcp_client.McpManager(cfg), "admin", [], {"web__t": ("web", "t"), "t2": ("local", "t2")})
    assert view.cloud_info("web__t") == (True, "Acme") and view.cloud_info("t2") == (False, None)


# ---- HA fast path ----------------------------------------------------------------------------------
def test_ha_fast_step_events():
    class I:
        domain, service = "light", "light.turn_on"  # as delivered by ha_path (service carries the domain)
    step = steps.ha_fast_step(["Licht an"], [I()], [{"entity": "light.kueche", "success": True}], 1000, 3)
    assert step["ok"] and step["arguments"] == {"command": ["Licht an"], "device": ["light.kueche"],
                                                "action": ["light.turn_on"]}
    evs = [json.loads(p[6:]) for p in steps.ha_fast_events(step).decode().strip().split("\n\n")]
    assert [e["type"] for e in evs] == ["tool_start", "tool_end"] and evs[0]["origin"] == "ha_fast"


def test_ha_fast_events_are_cheap():
    """AK-27: building the two events costs far less than the 10 ms budget."""
    import time

    class I:
        domain, service = "light", "light.turn_on"  # as delivered by ha_path (service carries the domain)
    t0 = time.perf_counter()
    for _ in range(200):
        step = steps.ha_fast_step(["Licht an"], [I()], [{"entity": "light.kueche", "success": True}], 1, 3)
        steps.ha_fast_events(step)
    assert (time.perf_counter() - t0) / 200 < 0.002


# ---- credentials in status/summary fields (AK-8/AK-9) -----------------------------------------------
def test_status_ref_hides_credentials(monkeypatch):
    monkeypatch.setenv("MY_API_TOKEN", "supersecretvalue123")
    assert steps.status_ref("search_documents", {"query": "supersecretvalue123"})[1] == {"query": steps.HIDDEN}
    assert "abcdef" not in str(steps.status_ref("search_documents", {"query": "Bearer abcdef.ghi"}))
    assert "supersecretvalue123" not in steps.sanitize_text("Suche nach 'supersecretvalue123'…")
    assert steps.sanitize_params({"a": ["Bearer xyz.123"]}) == {"a": [steps.HIDDEN]}
    assert steps.sanitize_text("Suche nach Hund") == "Suche nach Hund"


def test_sanitize_raw_hides_secret_fields():
    out = steps.sanitize_raw('{"query": "Bearer abc.def.ghi", "token":"zzz')
    assert "zzz" not in out and "abc" not in out
    assert "hello" in steps.sanitize_raw('{"query": "hello"')


def test_dotted_names_are_not_taken_for_jwts():
    """Live finding after deploy: "light.light.turn_on" was hidden as a JWT."""
    out = steps.sanitize_args({"action": "light.turn_on", "service": "switch.switch.turn_on",
                               "query": "mail.example.com", "jwt": "eyJhbGciOi.eyJzdWIiOiIx.c2lnbmF0dXJl"})
    assert out["action"] == "light.turn_on" and out["service"] == "switch.switch.turn_on"
    assert out["query"] == "mail.example.com" and out["jwt"] == steps.HIDDEN
    assert steps.sanitize_text("Suche mail.example.com") == "Suche mail.example.com"
    assert steps.HIDDEN in steps.sanitize_text("t eyJhbGciOi.eyJzdWIiOiIx.c2lnbmF0dXJl x")
