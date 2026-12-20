"""PROJ-134: MCP servers as tool sources (AK-5..11), tested against a fake MCP server that speaks the
Streamable-HTTP transport (JSON-RPC over POST, session header, JSON or event-stream answers)."""
import asyncio
import json
import logging

import pytest

from app import mcp_client, registry, streaming
from tests.test_agent_core import _events, _run_stream, _tool_msgs, real_tools
from tests.test_streaming_calendar import _FakeLLMClient, _text_round, _tokens, _tool_call_round

BEARER = "test-bearer-value"


class _Resp:
    def __init__(self, status=200, body=None, headers=None, sse=False):
        self.status_code, self._body, self.headers, self._sse = status, body, headers or {}, sse
        if sse:
            self.headers = {**self.headers, "content-type": "text/event-stream"}

    @property
    def text(self):
        return f"event: message\ndata: {json.dumps(self._body)}\n\n"

    def json(self):
        return self._body


class FakeMcpServer:
    """One MCP endpoint: initialize / notifications / tools/list / tools/call."""

    def __init__(self, tools, token=None, sse=False):
        self.tools, self.token, self.sse = tools, token, sse
        self.up, self.requests, self.calls = True, [], []

    def handle(self, body, headers):
        self.requests.append((body, dict(headers)))
        if not self.up:
            raise ConnectionError("down")
        if self.token and headers.get("Authorization") != f"Bearer {self.token}":
            return _Resp(401)
        method, rid = body["method"], body.get("id")
        if method == "notifications/initialized":
            return _Resp(202)
        if method == "initialize":
            return _Resp(200, {"jsonrpc": "2.0", "id": rid, "result": {"protocolVersion": "2025-03-26"}},
                         {"mcp-session-id": "sess-1"}, self.sse)
        assert headers.get("Mcp-Session-Id") == "sess-1"
        if method == "tools/list":
            return _Resp(200, {"jsonrpc": "2.0", "id": rid, "result": {"tools": self.tools}}, sse=self.sse)
        if method == "tools/call":
            self.calls.append(body["params"])
            if body["params"]["name"] == "boom":
                result = {"isError": True, "content": [{"type": "text", "text": "kaputt"}]}
            else:
                result = {"content": [{"type": "text", "text": f"ok:{body['params']['name']}"}]}
            return _Resp(200, {"jsonrpc": "2.0", "id": rid, "result": result}, sse=self.sse)
        return _Resp(200, {"jsonrpc": "2.0", "id": rid, "error": {"message": "unknown method"}})


class Net:
    """httpx-like client routing by URL to fake servers (and answering the LLM-side calls of the chat)."""

    def __init__(self, servers):
        self.servers = servers

    async def post(self, url, json=None, headers=None, timeout=None):
        return self.servers[url].handle(json, headers or {})


def _tool(name, desc="d", props=None):
    return {"name": name, "description": desc, "inputSchema": {"type": "object", "properties": props or {"x": {"type": "string"}}}}


def _mgr(entries, monkeypatch, env=None):
    for k, v in (env or {}).items():
        monkeypatch.setenv(k, v)
    return mcp_client.McpManager(mcp_client.parse_config(json.dumps(entries)))


def _view(mgr, net, role, own=frozenset()):
    return asyncio.run(mgr.view(net, role, set(own)))


def _names(view):
    return [t["function"]["name"] for t in view.schemas]


# ---------------------------------------------------------------------------
@pytest.mark.parametrize("sse", [False, True])
def test_tools_listed_as_reported_and_call_reaches_server(monkeypatch, sse):
    """AK-5"""
    srv = FakeMcpServer([_tool("get_state", "Liest einen Zustand", {"entity": {"type": "string"}})], token=BEARER, sse=sse)
    mgr = _mgr([{"name": "ha", "url": "http://ha", "token_env": "T", "roles": ["admin"]}], monkeypatch, {"T": BEARER})
    net = Net({"http://ha": srv})
    view = _view(mgr, net, "admin")
    fn = view.schemas[0]["function"]
    assert fn == {"name": "get_state", "description": "Liest einen Zustand",
                  "parameters": {"type": "object", "properties": {"entity": {"type": "string"}}}}
    res = asyncio.run(view.call(net, "get_state", {"entity": "x"}, 5))
    assert res == {"content": "ok:get_state"} and srv.calls == [{"name": "get_state", "arguments": {"entity": "x"}}]


def test_second_server_needs_only_configuration(monkeypatch):
    a, b = FakeMcpServer([_tool("one")]), FakeMcpServer([_tool("two")])
    mgr = _mgr([{"name": "a", "url": "http://a", "roles": ["admin"]}, {"name": "b", "url": "http://b", "roles": ["admin"]}],
               monkeypatch)
    assert _names(_view(mgr, Net({"http://a": a, "http://b": b}), "admin")) == ["one", "two"]


def test_role_not_allowed_sees_nothing_and_server_is_not_reached(monkeypatch):
    """AK-6"""
    srv = FakeMcpServer([_tool("t")])
    net = Net({"http://s": srv})
    mgr = _mgr([{"name": "s", "url": "http://s", "roles": ["admin"]}], monkeypatch)
    for role in ("haushalt", "guest", None):
        assert _names(_view(mgr, net, role)) == []
    assert srv.requests == []
    admin_view = _view(mgr, net, "admin")
    srv.requests.clear()
    # a call by a role that is not allowed is rejected without reaching the server
    forged = mcp_client.McpView(mgr, "guest", admin_view.schemas, admin_view._mapping)
    assert asyncio.run(forged.call(net, "t", {}, 5))["error"] == "access_denied" and srv.requests == []


def test_no_roles_means_admin_only(monkeypatch):
    srv = FakeMcpServer([_tool("t")])
    mgr = _mgr([{"name": "s", "url": "http://s"}], monkeypatch)
    net = Net({"http://s": srv})
    assert _names(_view(mgr, net, "haushalt")) == [] and _names(_view(mgr, net, "admin")) == ["t"]


def test_household_role_can_be_allowed(monkeypatch):
    mgr = _mgr([{"name": "s", "url": "http://s", "roles": ["admin", "haushalt"]}], monkeypatch)
    assert _names(_view(mgr, Net({"http://s": FakeMcpServer([_tool("t")])}), "haushalt")) == ["t"]


def test_tool_restriction(monkeypatch):
    """AK-7"""
    srv = FakeMcpServer([_tool("a"), _tool("b"), _tool("c")])
    net = Net({"http://s": srv})
    restricted = _mgr([{"name": "s", "url": "http://s", "tools": ["b"]}], monkeypatch)
    view = _view(restricted, net, "admin")
    assert _names(view) == ["b"]
    assert not view.owns("a")
    assert _names(_view(_mgr([{"name": "s", "url": "http://s"}], monkeypatch), net, "admin")) == ["a", "b", "c"]


def test_name_collisions_are_made_unique(monkeypatch):
    """AK-8"""
    a, b = FakeMcpServer([_tool("search"), _tool("only_a")]), FakeMcpServer([_tool("search"), _tool("recall")])
    net = Net({"http://a": a, "http://b": b})
    mgr = _mgr([{"name": "a", "url": "http://a"}, {"name": "b", "url": "http://b"}], monkeypatch)
    view = _view(mgr, net, "admin", own={"recall"})
    assert _names(view) == ["a__search", "only_a", "b__search", "b__recall"]
    asyncio.run(view.call(net, "b__search", {}, 5))
    asyncio.run(view.call(net, "a__search", {}, 5))
    assert [c["name"] for c in b.calls] == ["search"] and [c["name"] for c in a.calls] == ["search"]


def test_invalid_parameter_description_skips_only_that_tool(monkeypatch, caplog):
    """EC-10"""
    bad = {"name": "bad", "description": "x", "inputSchema": "not a schema"}
    mgr = _mgr([{"name": "s", "url": "http://s"}], monkeypatch)
    with caplog.at_level(logging.WARNING):
        view = _view(mgr, Net({"http://s": FakeMcpServer([bad, _tool("good")])}), "admin")
    assert _names(view) == ["good"] and "bad" in caplog.text


def test_server_down_then_back_without_restart(monkeypatch, caplog):
    """AK-9"""
    srv = FakeMcpServer([_tool("t")])
    net = Net({"http://s": srv})
    monkeypatch.setattr(mcp_client, "FAILURE_TTL_SECONDS", 0)
    mgr = _mgr([{"name": "s", "url": "http://s"}], monkeypatch)
    srv.up = False
    with caplog.at_level(logging.WARNING):
        assert _names(_view(mgr, net, "admin")) == []
    assert "unreachable" in caplog.text
    srv.up = True
    assert _names(_view(mgr, net, "admin")) == ["t"]


def test_down_server_is_not_asked_again_immediately(monkeypatch):
    srv = FakeMcpServer([_tool("t")])
    srv.up = False
    net = Net({"http://s": srv})
    mgr = _mgr([{"name": "s", "url": "http://s"}], monkeypatch)
    _view(mgr, net, "admin")
    n = len(srv.requests)
    _view(mgr, net, "admin")
    assert len(srv.requests) == n


def test_call_failure_is_an_error_result(monkeypatch):
    srv = FakeMcpServer([_tool("t"), _tool("boom")])
    net = Net({"http://s": srv})
    mgr = _mgr([{"name": "s", "url": "http://s"}], monkeypatch)
    view = _view(mgr, net, "admin")
    res = asyncio.run(view.call(net, "boom", {}, 5))
    assert res["error"] == "mcp_tool_error" and res["message"] == "kaputt"
    srv.up = False
    res = asyncio.run(view.call(net, "t", {}, 5))
    assert res["error"] == "mcp_unavailable" and "http://s" not in json.dumps(res)


def test_config_errors_fail_clearly():
    with pytest.raises(ValueError, match="valid JSON"):
        mcp_client.parse_config("{nope")
    with pytest.raises(ValueError, match="name and url"):
        mcp_client.parse_config('[{"name":"a"}]')
    with pytest.raises(ValueError, match="used twice"):
        mcp_client.parse_config('[{"name":"a","url":"u"},{"name":"a","url":"v"}]')
    assert mcp_client.parse_config("") == []


# ---------------------------------------------------------------------------
# through the chat loop: same rules as own tools (AK-10), credentials never leak (AK-11)
# ---------------------------------------------------------------------------
class _ChatNet(Net):
    """The chat's httpx client: LLM stream from the fake LLM, MCP POSTs from the fake servers."""
    servers: dict = {}

    def __init__(self, *a, **k):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    stream = _FakeLLMClient.stream

    async def post(self, url, json=None, headers=None, timeout=None):
        return type(self).servers[url].handle(json, headers or {})


def _chat(monkeypatch, srv, rounds, role="admin", **kw):
    monkeypatch.setenv("MCP_T", BEARER)
    mgr = _mgr([{"name": "ha", "url": "http://ha", "token_env": "MCP_T", "roles": ["admin"]}], monkeypatch)
    mcp_client.set_manager(mgr)
    _ChatNet.servers = {"http://ha": srv}
    monkeypatch.setattr(streaming.mcp_client, "manager", lambda: mgr)
    try:
        from tests.test_agent_core import _patch_httpx
        _patch_httpx(monkeypatch, _ChatNet)
        monkeypatch.setattr(streaming, "tools", real_tools)
        _FakeLLMClient.rounds, _FakeLLMClient.payloads = list(rounds), []

        async def collect():
            return [(sse.decode(), side) async for sse, side in streaming.stream_chat(
                user_message="x", history=[], system_prompt="s", user_id="u", role=role, **kw)]
        return asyncio.run(collect())
    finally:
        mcp_client.set_manager(None)


def test_chat_offers_and_runs_mcp_tools_with_status_and_no_secrets(monkeypatch, caplog):
    srv = FakeMcpServer([_tool("get_state")], token=BEARER)
    with caplog.at_level(logging.DEBUG):
        out = _chat(monkeypatch, srv, [_tool_call_round("get_state", {"x": "1"}), _text_round("Ist an.")])
    assert "get_state" in {t["function"]["name"] for t in _FakeLLMClient.payloads[0]["tools"]}
    assert _tokens([e for e, _ in out]) == "Ist an."
    evs = _events(out)
    start = next(e for e in evs if e["type"] == "tool_start")
    assert start["status"] == "Rufe get_state auf (ha)…"
    assert next(e for e in evs if e["type"] == "tool_end")["ok"] is True
    assert BEARER not in "".join(e for e, _ in out) and BEARER not in caplog.text
    assert BEARER not in json.dumps(_FakeLLMClient.payloads)


def test_status_text_follows_language(monkeypatch):
    out = _chat(monkeypatch, FakeMcpServer([_tool("get_state")]), [_tool_call_round("get_state", {}), _text_round("ok")], lang="en")
    assert next(e for e in _events(out) if e["type"] == "tool_start")["status"] == "Calling get_state (ha)…"


def test_chat_without_mcp_role_gets_no_mcp_tools(monkeypatch):
    srv = FakeMcpServer([_tool("get_state")])
    out = _chat(monkeypatch, srv, [_tool_call_round("get_state", {}), _text_round("Kein Zugriff.")], role="haushalt")
    assert "get_state" not in {t["function"]["name"] for t in _FakeLLMClient.payloads[0].get("tools", [])}
    assert srv.requests == [] and "Unbekanntes Tool" in _tool_msgs()[0]["content"]


def test_mcp_outage_does_not_break_the_chat(monkeypatch):
    srv = FakeMcpServer([_tool("get_state")])
    srv.up = False
    out = _chat(monkeypatch, srv, [_text_round("Alles andere läuft.")])
    assert _tokens([e for e, _ in out]) == "Alles andere läuft."


def test_mcp_result_is_truncated_like_own_results(monkeypatch):
    srv = FakeMcpServer([_tool("get_state")])
    srv.handle_orig = srv.handle

    def big(body, headers):
        r = srv.handle_orig(body, headers)
        if body["method"] == "tools/call":
            r._body["result"]["content"][0]["text"] = "z" * 20000
        return r
    srv.handle = big
    out = _chat(monkeypatch, srv, [_tool_call_round("get_state", {}), _text_round("Daten.")])
    assert json.loads(_tool_msgs()[0]["content"])["truncated"] is True
    assert _tokens([e for e, _ in out]).endswith(streaming._INCOMPLETE_NOTICE["de"][0])


def test_env_example_has_placeholders_only():
    from pathlib import Path
    text = (Path(__file__).parent.parent / ".env.example").read_text()
    assert "MCP_SERVERS=" in text and "your-mcp-token" in text
