"""PROJ-150: Home Assistant over MCP — allow-list, roles, voice, enforced confirmation (fake MCP server, fake LLM)."""
import asyncio
import json
import logging

import pytest

from app import mcp_client, mcp_guard, streaming
from tests.test_agent_core import _events, _tool_msgs, real_tools
from tests.test_mcp import BEARER, FakeMcpServer, Net, _ChatNet, _Resp, _tool
from tests.test_streaming_calendar import _FakeLLMClient, _text_round, _tokens, _tool_call_round

READ = ["ha_get_state", "ha_search_entities", "ha_get_statistics", "ha_config_get_automation",
        "ha_list_automations"]
WRITE = {"ha_config_set_automation": {"action": "upsert", "get_tool": "ha_config_get_automation"},
         "ha_config_remove_automation": {"action": "delete", "get_tool": "ha_config_get_automation"},
         "ha_toggle_automation": {"action": "toggle", "get_tool": "ha_config_get_automation"}}
FORBIDDEN = ["ha_call_service", "ha_config_set_dashboard", "ha_write_file", "ha_trigger_automation"]
CFG = {"name": "ha", "url": "http://ha", "token_env": "MCP_T", "roles": ["admin", "haushalt"], "tools": READ,
       "write": WRITE, "prompt_rules": True}
AUTO = {"alias": "Flur Licht", "trigger": [{"platform": "state", "entity_id": "binary_sensor.flur"}],
        "action": [{"service": "light.turn_on", "entity_id": "light.flur"}]}


class HaServer(FakeMcpServer):
    def __init__(self):
        super().__init__([_tool(n) for n in READ + list(WRITE) + FORBIDDEN], token=BEARER)
        self.automations = {"automation.flur": dict(AUTO)}
        self.fail_write = None

    def handle(self, body, headers):
        if body.get("method") != "tools/call":
            return super().handle(body, headers)
        self.requests.append((body, dict(headers)))
        if not self.up:
            raise ConnectionError("down")
        name, args, rid = body["params"]["name"], body["params"]["arguments"], body.get("id")
        self.calls.append(body["params"])
        ident = args.get("identifier")
        if name == "ha_config_get_automation":
            if ident not in self.automations:
                res = {"isError": True, "content": [{"type": "text", "text": "not found"}]}
            else:
                res = {"content": [{"type": "text", "text": json.dumps({"config": self.automations[ident]})}]}
        elif name in WRITE and self.fail_write:
            res = {"isError": True, "content": [{"type": "text", "text": self.fail_write}]}
        else:
            res = {"content": [{"type": "text", "text": f"ok:{name}"}]}
        return _Resp(200, {"jsonrpc": "2.0", "id": rid, "result": res})

    def writes(self):
        return [c for c in self.calls if c["name"] in WRITE]


@pytest.fixture(autouse=True)
def _fresh_store(monkeypatch):
    monkeypatch.setattr(mcp_guard, "STORE", mcp_guard.ProposalStore())
    monkeypatch.setenv("MCP_T", BEARER)


def _mgr(cfg=CFG):
    return mcp_client.McpManager(mcp_client.parse_config(json.dumps([cfg])))


def _ctx(session="s1", user="u1", lang="de"):
    return mcp_guard.GuardCtx(user, session, lang)


def _view(mgr, net, role, voice=False, ctx=None):
    return asyncio.run(mgr.view(net, role, set(), voice=voice, guard=ctx or _ctx()))


def _names(v):
    return [t["function"]["name"] for t in v.schemas]


def _call(view, net, name, args):
    return asyncio.run(view.call(net, name, args, 5))


CREATE = {"identifier": "automation.neu", "config": {"alias": "Neu", "trigger": [{"platform": "time", "at": "07:00"}],
                                                      "action": [{"service": "light.turn_on"}]}}


# --- AK-1 .. AK-8: list and roles -------------------------------------------------------------------------------
def test_only_allowed_tools_visible_and_forbidden_not_callable():
    srv, net = HaServer(), None
    net = Net({"http://ha": srv})
    mgr = _mgr()
    view = _view(mgr, net, "admin")
    assert set(_names(view)) == set(READ) | set(WRITE)
    for f in FORBIDDEN:
        assert not view.owns(f)
    srv.calls.clear()
    # a forged mapping to a forbidden tool does not reach the server either (AK-2)
    forged = mcp_client.McpView(mgr, "admin", [], {"x": ("ha", "ha_call_service")})
    assert _call(forged, net, "x", {})["error"] == "access_denied" and srv.calls == []


def test_haushalt_reads_but_never_writes_and_server_not_reached():
    srv = HaServer()
    net = Net({"http://ha": srv})
    mgr = _mgr()
    view = _view(mgr, net, "haushalt")
    assert set(_names(view)) == set(READ)
    srv.calls.clear()
    forged = mcp_client.McpView(mgr, "haushalt", [], {"w": ("ha", "ha_config_set_automation")}, False, _ctx())
    assert _call(forged, net, "w", CREATE)["error"] == "access_denied" and srv.calls == []


@pytest.mark.parametrize("role", ["guest", None])
def test_guest_and_unknown_get_nothing(role):
    srv = HaServer()
    net = Net({"http://ha": srv})
    mgr = _mgr()
    view = _view(mgr, net, role)
    assert _names(view) == [] and srv.requests == []
    forged = mcp_client.McpView(mgr, role, [], {"r": ("ha", "ha_get_state")}, False, _ctx())
    assert _call(forged, net, "r", {})["error"] == "access_denied" and srv.requests == []


def test_voice_reads_only_even_for_admin():
    net = Net({"http://ha": HaServer()})
    mgr = _mgr()
    assert set(_names(_view(mgr, net, "admin", voice=True))) == set(READ)
    assert set(_names(_view(mgr, net, "haushalt", voice=True))) == set(READ)
    forged = mcp_client.McpView(mgr, "admin", [], {"w": ("ha", "ha_config_set_automation")}, True, _ctx())
    assert _call(forged, net, "w", CREATE)["error"] == "access_denied"


def test_config_rejects_unknown_write_action():
    with pytest.raises(ValueError, match="action"):
        mcp_client.parse_config(json.dumps([{"name": "a", "url": "u", "write": {"t": {"action": "x"}}}]))


# --- AK-17 .. AK-24: enforced confirmation ----------------------------------------------------------------------
def _setup():
    srv = HaServer()
    net = Net({"http://ha": srv})
    mgr = _mgr()
    return srv, net, _view(mgr, net, "admin"), mgr


def _confirm(msg="ja", session="s1", user="u1"):
    mcp_guard.STORE.begin(user, session, msg)


def test_first_call_is_a_preview_nothing_sent_then_confirmed_call_runs(caplog):
    srv, net, view, _ = _setup()
    res = _call(view, net, "ha_config_set_automation", CREATE)
    assert res["status"] == "confirmation_required" and res["executed"] is False and srv.writes() == []
    for part in ("Neu", "07:00", "light.turn_on", "NICHT ausgeführt"):
        assert part in res["preview"]
    _confirm("ja")
    with caplog.at_level(logging.INFO):
        res = _call(view, net, "ha_config_set_automation", CREATE)
    assert res["executed"] is True and res["automation"] == "Neu"
    assert srv.writes() == [{"name": "ha_config_set_automation", "arguments": CREATE}]
    assert "user=u1 action=upsert automation=Neu" in caplog.text
    assert BEARER not in caplog.text and "07:00" not in caplog.text


def test_changed_arguments_give_new_preview():
    srv, net, view, _ = _setup()
    _call(view, net, "ha_config_set_automation", CREATE)
    _confirm()
    other = {**CREATE, "config": {**CREATE["config"], "alias": "Anders"}}
    res = _call(view, net, "ha_config_set_automation", other)
    assert res["status"] == "confirmation_required" and "Anders" in res["preview"] and srv.writes() == []
    # the new preview needs its own confirmation
    assert _call(view, net, "ha_config_set_automation", other)["status"] == "confirmation_required"
    _confirm()
    assert _call(view, net, "ha_config_set_automation", other)["executed"] is True


@pytest.mark.parametrize("msg", ["Nein", "Danke, anderes Thema: wie warm ist es?", "ja, aber nur um 8 Uhr", ""])
def test_no_confirmation_drops_the_proposal(msg):
    srv, net, view, _ = _setup()
    _call(view, net, "ha_config_set_automation", CREATE)
    _confirm(msg)
    _confirm("ja")      # a later yes does not revive it
    assert _call(view, net, "ha_config_set_automation", CREATE)["status"] == "confirmation_required"
    assert srv.writes() == []


def test_expiry_after_ten_minutes():
    t = [0.0]
    mcp_guard.STORE = mcp_guard.ProposalStore(lambda: t[0])
    srv, net, view, _ = _setup()
    _call(view, net, "ha_config_set_automation", CREATE)
    t[0] = 601
    _confirm()
    assert _call(view, net, "ha_config_set_automation", CREATE)["status"] == "confirmation_required"
    assert srv.writes() == []


def test_same_turn_call_never_executes():
    srv, net, view, _ = _setup()
    for _ in range(3):
        assert _call(view, net, "ha_config_set_automation", CREATE)["status"] == "confirmation_required"
    assert srv.writes() == []


def test_other_session_or_user_cannot_confirm():
    srv, net, view, mgr = _setup()
    _call(view, net, "ha_config_set_automation", CREATE)
    _confirm("ja", session="s2")
    _confirm("ja", user="u2")
    other = _view(mgr, net, "admin", ctx=_ctx(session="s2"))
    assert _call(other, net, "ha_config_set_automation", CREATE)["status"] == "confirmation_required"
    assert srv.writes() == []


def test_only_latest_proposal_counts():
    srv, net, view, _ = _setup()
    a = {**CREATE, "identifier": "automation.a"}
    _call(view, net, "ha_config_set_automation", a)
    _call(view, net, "ha_config_set_automation", CREATE)
    _confirm()
    assert _call(view, net, "ha_config_set_automation", a)["status"] == "confirmation_required"


def test_proposal_is_used_up_after_one_execution():
    srv, net, view, _ = _setup()
    _call(view, net, "ha_config_set_automation", CREATE)
    _confirm()
    _call(view, net, "ha_config_set_automation", CREATE)
    assert _call(view, net, "ha_config_set_automation", CREATE)["status"] == "confirmation_required"
    assert len(srv.writes()) == 1


def test_update_preview_shows_old_and_new_and_checks_state_before_running():
    srv, net, view, _ = _setup()
    args = {"identifier": "automation.flur", "config": {**AUTO, "alias": "Flur Licht neu"}}
    res = _call(view, net, "ha_config_set_automation", args)
    assert "Alter Stand" in res["preview"] and "Neuer Stand" in res["preview"] and "Flur Licht neu" in res["preview"]
    srv.automations["automation.flur"] = {**AUTO, "alias": "Heimlich geändert"}   # EC-1
    _confirm()
    res = _call(view, net, "ha_config_set_automation", args)
    assert res["status"] == "confirmation_required" and "Heimlich geändert" in res["preview"]
    assert srv.writes() == []


def test_delete_preview_full_old_state_then_runs():
    srv, net, view, _ = _setup()
    res = _call(view, net, "ha_config_remove_automation", {"identifier": "automation.flur"})
    assert "Vollständiger alter Stand" in res["preview"] and "light.turn_on" in res["preview"]
    _confirm("ok, mach das")
    assert _call(view, net, "ha_config_remove_automation", {"identifier": "automation.flur"})["executed"] is True


def test_toggle_preview_names_automation_and_new_state():
    srv, net, view, _ = _setup()
    res = _call(view, net, "ha_toggle_automation", {"identifier": "automation.flur", "enabled": False})
    assert "Flur Licht" in res["preview"] and "ausschalten" in res["preview"] and "aus" in res["preview"]


@pytest.mark.parametrize("tool,args", [("ha_config_remove_automation", {"identifier": "automation.nope"}),
                                       ("ha_toggle_automation", {"identifier": "automation.nope", "enabled": True}),
                                       ("ha_config_remove_automation", {})])
def test_unknown_automation_sends_nothing_and_makes_no_proposal(tool, args):
    srv, net, view, _ = _setup()
    res = _call(view, net, tool, args)
    assert res["error"] == "automation_not_found" and srv.writes() == []
    _confirm()
    assert _call(view, net, tool, args)["error"] == "automation_not_found" and srv.writes() == []


def test_sensitive_automation_gets_warning():
    srv, net, view, _ = _setup()
    args = {"identifier": "automation.x", "config": {"alias": "Tür", "action": [{"service": "lock.unlock",
                                                                                  "entity_id": "lock.haustuer"}]}}
    assert "Schloss" in _call(view, net, "ha_config_set_automation", args)["preview"]


def test_preview_follows_language():
    srv, net, _, mgr = _setup()
    view = _view(mgr, net, "admin", ctx=_ctx(lang="en"))
    res = _call(view, net, "ha_config_set_automation", CREATE)
    assert "NOT executed yet" in res["preview"] and "Create automation" in res["preview"]


def test_ha_error_on_confirmed_write_is_reported_not_success():
    srv, net, view, _ = _setup()
    srv.fail_write = "invalid trigger"
    _call(view, net, "ha_config_set_automation", CREATE)
    _confirm()
    res = _call(view, net, "ha_config_set_automation", CREATE)
    assert res["error"] == "mcp_tool_error" and "invalid trigger" in res["message"] and res["executed"] is False
    assert _call(view, net, "ha_config_set_automation", CREATE)["status"] == "confirmation_required"   # used up


def test_server_down_gives_error_result_and_recovers(monkeypatch):
    monkeypatch.setattr(mcp_client, "FAILURE_TTL_SECONDS", 0)
    srv, net, view, mgr = _setup()
    srv.up = False
    res = _call(view, net, "ha_config_remove_automation", {"identifier": "automation.flur"})
    assert res["error"] == "mcp_unavailable" and res["executed"] is False
    srv.up = True
    assert set(_names(_view(mgr, net, "admin"))) == set(READ) | set(WRITE)


@pytest.mark.parametrize("msg,expected", [("ja", True), ("Ja, bitte", True), ("ok mach das", True), ("Yes please", True),
                                          ("bestätigt", True), ("nein", False), ("ja aber ändere die Uhrzeit", False),
                                          ("Wie warm ist es?", False), ("mach das nicht", False),
                                          ("ja " * 8, False)])
def test_confirmation_detection(msg, expected):
    assert mcp_guard.is_confirmation(msg) is expected


# --- chat loop: prompt rules, voice, full flow over two messages ----------------------------------------------
def _chat(monkeypatch, srv, rounds, role="admin", message="x", session_id="s1", **kw):
    mgr = _mgr()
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
                user_message=message, history=[], system_prompt="SYS", user_id="u1", role=role,
                session_id=session_id, **kw)]
        return asyncio.run(collect())
    finally:
        mcp_client.set_manager(None)


def _system(i=0):
    return _FakeLLMClient.payloads[i]["messages"][0]["content"]


def test_two_message_flow_through_the_chat(monkeypatch):
    srv = HaServer()
    out = _chat(monkeypatch, srv, [_tool_call_round("ha_config_set_automation", CREATE), _text_round("Vorschau …")],
                message="Leg eine Automation an")
    assert srv.writes() == [] and "Vorschau" in _tool_msgs()[0]["content"]
    assert "ausdrücklichen Bestätigung" in _system()
    out = _chat(monkeypatch, srv, [_tool_call_round("ha_config_set_automation", CREATE), _text_round("Angelegt.")],
                message="ja")
    assert len(srv.writes()) == 1 and json.loads(_tool_msgs()[0]["content"])["executed"] is True
    assert BEARER not in "".join(e for e, _ in out) and BEARER not in json.dumps(_FakeLLMClient.payloads)


def test_confirmation_message_with_same_turn_repeat_still_needs_own_message(monkeypatch):
    srv = HaServer()
    _chat(monkeypatch, srv, [_tool_call_round("ha_config_set_automation", CREATE), _tool_call_round(
        "ha_config_set_automation", CREATE), _text_round("x")], message="Leg an")
    assert srv.writes() == []


def test_prompt_rules_per_role_and_voice(monkeypatch):
    srv = HaServer()
    _chat(monkeypatch, srv, [_text_round("a")], role="admin")
    assert "nie geraten" in _system() and "nie aus Rohdaten" in _system() and "ausdrücklichen Bestätigung" in _system()
    _chat(monkeypatch, srv, [_text_round("a")], role="haushalt")
    assert "nie geraten" in _system() and "ausdrücklichen Bestätigung" not in _system() and "nur der Admin" in _system()
    _chat(monkeypatch, srv, [_text_round("a")], role="admin", strip_links=True)
    assert "nur in der WebApp" in _system() and "ohne Markdown" in _system()
    _chat(monkeypatch, srv, [_text_round("a")], role="guest")
    assert _system() == "SYS"
    assert not {t["function"]["name"] for t in _FakeLLMClient.payloads[0].get("tools", [])} & set(READ)
    _chat(monkeypatch, srv, [_text_round("a")], role="admin", lang="en")
    assert "never guessed" in _system()


def test_unlisted_tool_call_gets_error_result_and_chat_answers(monkeypatch):
    srv = HaServer()
    out = _chat(monkeypatch, srv, [_tool_call_round("ha_call_service", {"x": 1}), _text_round("Das kann ich nicht.")])
    assert _tokens([e for e, _ in out]) == "Das kann ich nicht." and srv.calls == []
    assert "Unbekanntes Tool" in _tool_msgs()[0]["content"]


def test_env_example_documents_ha_mcp():
    from pathlib import Path
    text = (Path(__file__).parent.parent / ".env.example").read_text()
    assert "ha_config_set_automation" in text and "ha-mcp:8086/your-random-secret-path" in text


# --- deploy fixes: real ha-mcp toggles via ha_config_set_automation(enabled=…) and offers python_transform ---
def test_enabled_only_upsert_is_previewed_as_toggle_then_runs():
    srv, net, view, _ = _setup()
    args = {"identifier": "automation.flur", "enabled": False}
    res = _call(view, net, "ha_config_set_automation", args)
    assert "ausschalten" in res["preview"] and "Flur Licht" in res["preview"] and "Neuer Stand" not in res["preview"]
    _confirm()
    assert _call(view, net, "ha_config_set_automation", args)["executed"] is True
    assert srv.writes() == [{"name": "ha_config_set_automation", "arguments": args}]


def test_enabled_only_upsert_of_unknown_automation_sends_nothing():
    srv, net, view, _ = _setup()
    res = _call(view, net, "ha_config_set_automation", {"identifier": "automation.nope", "enabled": True})
    assert res["error"] == "automation_not_found" and srv.writes() == []


@pytest.mark.parametrize("args", [
    {"identifier": "automation.flur", "python_transform": "config['alias'] = 'x'"},
    {"identifier": "automation.flur", "config": dict(AUTO), "python_transform": "config['alias'] = 'x'"},
    {"identifier": "automation.flur"},
    {}])
def test_upsert_without_visible_content_is_rejected_without_proposal(args):
    srv, net, view, _ = _setup()
    res = _call(view, net, "ha_config_set_automation", args)
    assert res["executed"] is False and res["error"] in ("unsupported_arguments", "config_missing")
    _confirm()
    assert _call(view, net, "ha_config_set_automation", args)["executed"] is False
    assert srv.writes() == []


def test_null_optional_arguments_do_not_block_upsert():
    srv, net, view, _ = _setup()
    res = _call(view, net, "ha_config_set_automation", {**CREATE, "python_transform": None, "BestPracticeKey": None})
    assert res["status"] == "confirmation_required"


def test_search_rule_and_household_hints_in_prompt(monkeypatch):
    srv = HaServer()
    monkeypatch.setitem(CFG, "hints", "TS = Raumsensor, HT = Heizkörperthermostat")
    _chat(monkeypatch, srv, [_text_round("a")], role="haushalt")
    assert "Raum und Messgröße" in _system() and "TS = Raumsensor, HT = Heizkörperthermostat" in _system()
    monkeypatch.delitem(CFG, "hints")
    _chat(monkeypatch, srv, [_text_round("a")], role="haushalt")
    assert "Raum und Messgröße" in _system() and "Hinweise zu den Geräten" not in _system()


# -- AK-4: the MCP URL (secret path) never reaches the logs --------------------------------------------------
SECRET_URL = "http://ha-mcp:8086/0123456789abcdef0123456789abcdef"


def _log_line(msg, exc=None):
    from app import main
    rec = logging.LogRecord("httpx", logging.INFO, __file__, 1, msg, None, exc)
    return main._JsonFormatter().format(rec)


def test_log_lines_redact_configured_mcp_url():
    mcp_client.set_manager(mcp_client.McpManager(mcp_client.parse_config(json.dumps([dict(CFG, url=SECRET_URL)]))))
    try:
        line = _log_line(f'HTTP Request: POST {SECRET_URL} "HTTP/1.1 200 OK"')
        assert "0123456789abcdef" not in line and "<mcp:ha>" in line
        try:
            raise RuntimeError(f"Server error '503' for url '{SECRET_URL}'")
        except RuntimeError:
            import sys
            line = _log_line("mcp call failed", sys.exc_info())
        assert "0123456789abcdef" not in line and "<mcp:ha>" in line
        other = _log_line('HTTP Request: POST http://llm-gateway:8000/v1/chat/completions "HTTP/1.1 200 OK"')
        assert "llm-gateway:8000/v1/chat/completions" in other
    finally:
        mcp_client.set_manager(None)


def test_redact_survives_broken_mcp_config(monkeypatch):
    mcp_client.set_manager(None)
    monkeypatch.setenv("MCP_SERVERS", "{nope")
    assert mcp_client.redact("plain text") == "plain text"
    mcp_client.set_manager(None)


# -- live test 2026-12-20: "ja" after a preview ---------------------------------------------------------------
def test_write_rule_says_the_tool_makes_the_preview():
    for lang, words in (("de", "Schreibe nie eine eigene Vorschau"), ("en", "Never write a preview of your own")):
        text = mcp_guard.prompt_rules(lang, "admin", False, True)
        assert words in text


@pytest.mark.parametrize("msg", ["ja", "Ja", "ok, mach das", "yes please"])
def test_bare_confirmation_skips_fast_path(msg):
    import inspect
    from app import main
    assert mcp_guard.is_confirmation(msg)
    assert "skip_fast_path or mcp_guard.is_confirmation(user_message)" in inspect.getsource(main)


def test_control_arguments_do_not_change_the_confirmed_call():
    srv, net, view, _ = _setup()
    assert _call(view, net, "ha_config_set_automation", CREATE)["status"] == "confirmation_required"
    _confirm("Ja")
    res = _call(view, net, "ha_config_set_automation", {**CREATE, "wait": True})
    assert res["executed"] is True and len(srv.writes()) == 1


def test_changed_content_after_confirmation_still_needs_a_new_preview():
    srv, net, view, _ = _setup()
    _call(view, net, "ha_config_set_automation", CREATE)
    _confirm("ja")
    other = {**CREATE, "config": {**CREATE["config"], "alias": "Anders"}, "wait": True}
    assert _call(view, net, "ha_config_set_automation", other)["status"] == "confirmation_required"
    assert srv.writes() == []


def _names_in(payload):
    return [t["function"]["name"] for t in payload.get("tools") or []]


def test_confirmation_forces_the_write_call_in_round_one(monkeypatch):
    srv = HaServer()
    _chat(monkeypatch, srv, [_tool_call_round("ha_config_set_automation", CREATE), _text_round("Vorschau")],
          message="Leg eine Automation an")
    assert _FakeLLMClient.payloads[0].get("tool_choice") != "required"
    _chat(monkeypatch, srv, [_tool_call_round("ha_config_set_automation", CREATE), _text_round("Angelegt.")],
          message="Ja")
    first = _FakeLLMClient.payloads[0]
    assert _names_in(first) == ["ha_config_set_automation"] and first["tool_choice"] == "required"
    assert "eben bestätigt" in _system() and len(srv.writes()) == 1
    assert _FakeLLMClient.payloads[1].get("tool_choice") != "required"


def test_yes_without_pending_preview_forces_nothing(monkeypatch):
    srv = HaServer()
    _chat(monkeypatch, srv, [_text_round("Wozu ja?")], message="ja", session_id="other")
    first = _FakeLLMClient.payloads[0]
    assert first.get("tool_choice") != "required" and "eben bestätigt" not in _system()
    assert len(_names_in(first)) > 1


def test_dropped_empty_fields_do_not_change_the_confirmed_call():
    srv, net, view, _ = _setup()
    full = {**CREATE, "config": {**CREATE["config"], "condition": [], "description": ""}}
    assert _call(view, net, "ha_config_set_automation", full)["status"] == "confirmation_required"
    _confirm("ja")
    assert _call(view, net, "ha_config_set_automation", CREATE)["executed"] is True


def test_dropped_description_still_needs_a_new_preview():
    srv, net, view, _ = _setup()
    _call(view, net, "ha_config_set_automation", {**CREATE, "config": {**CREATE["config"], "description": "Abends"}})
    _confirm("ja")
    assert _call(view, net, "ha_config_set_automation", CREATE)["status"] == "confirmation_required"
    assert srv.writes() == []


def test_confirmation_hint_repeats_the_exact_arguments(monkeypatch):
    srv = HaServer()
    args = {**CREATE, "config": {**CREATE["config"], "description": "Morgens Licht an"}}
    _chat(monkeypatch, srv, [_tool_call_round("ha_config_set_automation", args), _text_round("Vorschau")],
          message="Leg eine Automation an")
    _chat(monkeypatch, srv, [_tool_call_round("ha_config_set_automation", args), _text_round("Angelegt.")],
          message="ja")
    assert json.dumps(args, ensure_ascii=False) in _system() and len(srv.writes()) == 1


def test_ha_mcp_env_example_turns_off_best_practice_guides():
    from pathlib import Path
    text = (Path(__file__).resolve().parents[3] / "mcps" / "ha-mcp" / ".env.example").read_text()
    assert "ENABLE_MANDATORY_BPS=false" in text


# -- live test 2026-12-20: replacing an existing automation needs the server's config_hash ---------------------
class HashServer(HaServer):
    def handle(self, body, headers):
        p = body.get("params") or {}
        if body.get("method") == "tools/call" and p.get("name") == "ha_config_get_automation" \
                and p["arguments"].get("identifier") in self.automations:
            self.requests.append((body, dict(headers)))
            self.calls.append(p)
            cfg = self.automations[p["arguments"]["identifier"]]
            text = json.dumps({"config": cfg, "config_hash": "h-" + cfg["alias"]})
            return _Resp(200, {"jsonrpc": "2.0", "id": body.get("id"),
                               "result": {"content": [{"type": "text", "text": text}]}})
        return super().handle(body, headers)


def _hash_setup():
    srv = HashServer()
    net = Net({"http://ha": srv})
    return srv, net, _view(_mgr(), net, "admin")


UPDATE = {"identifier": "automation.flur", "config": {**AUTO, "alias": "Flur Licht spät"}}


def test_update_sends_the_hash_of_the_guards_own_read():
    srv, net, view = _hash_setup()
    assert _call(view, net, "ha_config_set_automation", UPDATE)["status"] == "confirmation_required"
    _confirm("ja")
    assert _call(view, net, "ha_config_set_automation", UPDATE)["executed"] is True
    sent = srv.writes()[0]["arguments"]
    assert sent["config_hash"] == "h-Flur Licht" and sent["config"]["alias"] == "Flur Licht spät"


def test_hash_from_the_llm_is_allowed_but_replaced():
    srv, net, view = _hash_setup()
    with_hash = {**UPDATE, "config_hash": "stale"}
    assert _call(view, net, "ha_config_set_automation", with_hash)["status"] == "confirmation_required"
    _confirm("ja")
    assert _call(view, net, "ha_config_set_automation", with_hash)["executed"] is True
    assert srv.writes()[0]["arguments"]["config_hash"] == "h-Flur Licht"


def test_create_and_toggle_send_no_hash():
    srv, net, view = _hash_setup()
    for args in (CREATE, {"identifier": "automation.flur", "enabled": False}):
        _call(view, net, "ha_config_set_automation", args)
        _confirm("ja")
        assert _call(view, net, "ha_config_set_automation", args)["executed"] is True
    assert all("config_hash" not in w["arguments"] for w in srv.writes()) and len(srv.writes()) == 2


def test_transform_is_still_rejected_with_a_hash():
    srv, net, view = _hash_setup()
    res = _call(view, net, "ha_config_set_automation",
                {"identifier": "automation.flur", "config_hash": "x", "python_transform": "config['alias'] = 'y'"})
    assert res["error"] == "unsupported_arguments" and "python_transform" in res["message"]
    assert "config_hash" not in res["message"]


# -- live test 2026-12-20: write tools show only accepted arguments; automation requests skip the fast path ----
def test_write_tools_show_only_the_arguments_the_guard_accepts():
    props = {k: {"type": "string"} for k in ("identifier", "config", "enabled", "config_hash", "wait",
                                             "python_transform", "BestPracticeKey", "MandatoryBPS", "force_replace")}
    srv = HaServer()
    srv.tools = [dict(t, inputSchema={"type": "object", "properties": dict(props),
                                      "required": ["identifier", "python_transform"]}) for t in srv.tools]
    net = Net({"http://ha": srv})
    view = _view(_mgr(), net, "admin")
    schema = {t["function"]["name"]: t["function"]["parameters"] for t in view.schemas}
    assert set(schema["ha_config_set_automation"]["properties"]) == {"identifier", "config", "enabled",
                                                                     "config_hash", "wait"}
    assert schema["ha_config_set_automation"]["required"] == ["identifier"]
    assert set(schema["ha_config_remove_automation"]["properties"]) == {"identifier", "wait"}
    assert set(schema["ha_get_state"]["properties"]) == set(props)      # read tools stay untouched


@pytest.mark.parametrize("msg,hit", [
    ("Leg eine Automation an: um 23 Uhr Bürolicht aus", True),
    ("Lösche die Automatisierung Flurlicht", True),
    ("create an automation that turns off the porch light", True),
    ("Welche Automationen gibt es?", True),
    ("Mach das Bürolicht aus", False),
    ("Automatik-Modus der Heizung an", False)])
def test_automation_requests_are_recognised(msg, hit):
    assert mcp_guard.mentions_automation(msg) is hit


def test_automation_request_skips_the_fast_path():
    import inspect
    from app import main
    src = inspect.getsource(main)
    assert "mcp_guard.mentions_automation(user_message)" in src and "fast path skipped: automation request" in src
