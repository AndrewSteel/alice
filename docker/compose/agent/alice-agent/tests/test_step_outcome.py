"""PROJ-163: third step state (not executed / partially executed) for Home Assistant, display only."""
import json

from app import steps


def _r(status, command="Licht an", **kw):
    return {"command": command, "status": status, "message": "x", **kw}


# ---- LLM tool (AK-1 to AK-11) -----------------------------------------------------------------------
def test_single_rejections_have_reason():
    for status in ("denied", "needs_room", "not_recognized", "confirmation_required"):
        out = steps.ha_outcome({"results": [_r(status)]})
        assert out["outcome"] == "not_executed" and out["outcome_reason"] == status
        assert out["outcome_parts"][0]["status"] == status


def test_all_executed_has_no_outcome():
    assert steps.ha_outcome({"results": [_r("executed"), _r("executed", "Rollo runter")]}) == {}


def test_technical_error_stays_error():
    assert steps.ha_outcome({"error": "ha_unavailable", "message": "x"}) == {}
    assert steps.ha_outcome({"error": "ha_failed", "results": [_r("failed")]}) == {}


def test_mixed_is_partial_with_parts():
    out = steps.ha_outcome({"results": [_r("executed"), _r("denied", "Rollo runter", device="Rollo Schlafzimmer")]})
    assert out["outcome"] == "partial" and "outcome_reason" not in out
    assert out["outcome_parts"][1] == {"command": "Rollo runter", "status": "denied", "devices": "Rollo Schlafzimmer"}


def test_executed_with_denied_devices_is_partial():
    out = steps.ha_outcome({"results": [_r("executed", denied="Keine Berechtigung für A", denied_devices="A, B")]})
    assert out["outcome"] == "partial"
    assert out["outcome_parts"][0]["status"] == "partial" and out["outcome_parts"][0]["devices"] == "A, B"


def test_executed_plus_failed_is_partial():
    assert steps.ha_outcome({"results": [_r("executed"), _r("failed")]})["outcome"] == "partial"


def test_different_reasons_no_single_reason():
    out = steps.ha_outcome({"results": [_r("denied"), _r("needs_room")]})
    assert out["outcome"] == "not_executed" and "outcome_reason" not in out and len(out["outcome_parts"]) == 2


def test_unknown_status_never_executed():
    out = steps.ha_outcome({"results": [_r("brand_new")]})
    assert out["outcome"] == "not_executed" and out["outcome_reason"] == "unknown"
    assert steps.ha_outcome({"results": []})["outcome"] == "not_executed"


# ---- fast path (AK-12 to AK-15) ---------------------------------------------------------------------
class _I:
    domain, service, requires_confirmation = "light", "light.turn_on", False


class _Ask:
    mode = "ask"


def _events(step):
    return [json.loads(p[6:]) for p in steps.ha_fast_events(step).decode().strip().split("\n\n")]


def test_fast_question_is_not_executed():
    step = steps.ha_fast_step(["Licht an"], [_I()], [], 1, 2, area_targets=[_Ask()])
    assert step["outcome"] == "not_executed" and step["outcome_reason"] == "needs_room" and step["ok"]
    end = _events(step)[1]
    assert end["outcome"] == "not_executed" and "summary" not in end and end["summary_key"] is None


def test_fast_empty_results_not_executed():
    step = steps.ha_fast_step(["Licht an"], [_I()], [], 1, 2)
    assert step["outcome"] == "not_executed" and step["outcome_reason"] == "unknown"


def test_fast_mixed_is_partial():
    step = steps.ha_fast_step(["a", "b"], [_I(), _I()],
                              [{"entity": "light.a", "success": True}, {"entity": "light.b", "success": False}], 1, 2)
    assert step["outcome"] == "partial" and step["ok"]


def test_fast_all_ok_unchanged():
    step = steps.ha_fast_step(["a"], [_I()], [{"entity": "light.a", "success": True}], 1, 2)
    assert "outcome" not in step and step["ok"] and step["summary_key"] == "executed"
    assert _events(step)[1]["summary"] == "Ausgeführt"


def test_fast_all_failed_stays_error():
    step = steps.ha_fast_step(["a"], [_I()], [{"entity": "light.a", "success": False}], 1, 2)
    assert "outcome" not in step and step["ok"] is False


# ---- stream (AK-20, AK-21) --------------------------------------------------------------------------
def test_stream_carries_outcome_and_llm_message_is_unchanged(monkeypatch):
    import asyncio

    from app import streaming
    from tests.test_streaming_calendar import _FakeLLMClient, _text_round, _tool_call_round

    result = {"results": [_r("denied", "Licht an", device="Wohnzimmerlicht")]}

    async def fake_execute(name, args, user_id, client, **kw):
        return result

    monkeypatch.setattr(streaming.tools, "execute_tool", fake_execute)
    monkeypatch.setattr(streaming.httpx, "AsyncClient", _FakeLLMClient, raising=False)
    _FakeLLMClient.rounds = [_tool_call_round("home_assistant", {"command": "Licht an"}), _text_round("ok")]
    _FakeLLMClient.payloads = []
    log: list = []

    async def collect():
        return [(sse.decode(), side) async for sse, side in streaming.stream_chat(
            user_message="x", history=[], system_prompt="s", user_id="user-1", tool_log=log)]
    evs = [json.loads(e[len("data: "):]) for e, _ in asyncio.run(collect()) if e.startswith("data: {")]
    end = next(e for e in evs if e["type"] == "tool_end")
    assert end["ok"] is True and end["outcome"] == "not_executed" and end["outcome_reason"] == "denied"
    assert end["outcome_parts"][0]["devices"] == "Wohnzimmerlicht" and end["summary_key"] is None
    assert log[0]["outcome"] == "not_executed"
    tool_msg = next(m for m in _FakeLLMClient.payloads[-1]["messages"] if m.get("role") == "tool")
    assert json.loads(tool_msg["content"]) == result      # AK-21: the LLM still sees the plain result
