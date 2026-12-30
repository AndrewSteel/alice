"""PROJ-183: the fixed notice appears only when a tool reports missing entries (AK-13..24, AK-28)."""
import logging

from app import registry, streaming
from tests.test_agent_core import _events, _run_stream, _tokens, _tool_call_round, _text_round, real_tools


def _seq(values):
    items = list(values)

    async def handler(name, args, ctx):
        return dict(items.pop(0) if len(items) > 1 else items[0])
    return handler


def _run(monkeypatch, tool_results, rounds_tools, **kw):
    """tool_results: {tool: [result, ...]}; rounds_tools: tools called, one per round."""
    for name, vals in tool_results.items():
        real_tools.REGISTRY.register(registry.ToolSpec(name, "x", {"type": "object", "properties": {}}, _seq(vals)))
    try:
        rounds = [_tool_call_round(t, {}) for t in rounds_tools] + [_text_round("Antwort.")]
        out = _run_stream(monkeypatch, rounds, **kw)
    finally:
        for name in tool_results:
            real_tools.REGISTRY.unregister(name)
    return out, _tokens([e for e, _ in out])


MISSING = {"results": [{"a": 1}], "incomplete": {"shown": 45, "found": 100, "found_at_least": False}}
COMPLETE = {"results": [{"a": 1}], "count": 1}


def test_notice_with_numbers_web_voice_and_english(monkeypatch):
    _, text = _run(monkeypatch, {"tool_a": [MISSING]}, ["tool_a"])
    assert text == ("Antwort.\n\nHinweis: Es wurden nur 45 von 100 Einträgen berücksichtigt. Mit einer genaueren "
                    "Frage, z. B. einem kürzeren Zeitraum, bekommst du den Rest.")
    _, text = _run(monkeypatch, {"tool_a": [MISSING]}, ["tool_a"], strip_links=True)
    assert text.endswith("Das waren 45 von 100 Einträgen.") and "Hinweis" not in text
    _, text = _run(monkeypatch, {"tool_a": [MISSING]}, ["tool_a"], lang="en")
    assert text.endswith("Only 45 of 100 entries were considered. With a more specific question, e.g. a shorter "
                         "period, you can get the rest.")
    _, text = _run(monkeypatch, {"tool_a": [MISSING]}, ["tool_a"], lang="en", strip_links=True)
    assert text.endswith("That was 45 of 100 entries.")


def test_more_than_when_the_total_is_unknown(monkeypatch):
    res = {"results": [{"a": 1}], "incomplete": {"shown": 45, "found": 100, "found_at_least": True}}
    _, text = _run(monkeypatch, {"tool_a": [res]}, ["tool_a"])
    assert "nur 45 von mehr als 100 Einträgen" in text


def test_no_notice_when_only_texts_were_shortened(monkeypatch):
    _, text = _run(monkeypatch, {"tool_a": [{**COMPLETE, "texts_shortened": True}]}, ["tool_a"])
    assert text == "Antwort."


def test_notice_gone_when_the_same_tool_later_delivers_completely(monkeypatch):
    _, text = _run(monkeypatch, {"tool_a": [MISSING, COMPLETE]}, ["tool_a", "tool_a"])
    assert text == "Antwort."


def test_notice_stays_for_another_tool_empty_result_or_error(monkeypatch):
    _, text = _run(monkeypatch, {"tool_a": [MISSING], "tool_b": [COMPLETE]}, ["tool_a", "tool_b"])
    assert "45 von 100" in text
    _, text = _run(monkeypatch, {"tool_a": [MISSING, {"results": [], "count": 0}]}, ["tool_a", "tool_a"])
    assert "45 von 100" in text
    _, text = _run(monkeypatch, {"tool_a": [MISSING, {"error": "x"}]}, ["tool_a", "tool_a"])
    assert "45 von 100" in text


def test_last_incomplete_result_of_a_tool_counts(monkeypatch):
    second = {"results": [{"a": 1}], "incomplete": {"shown": 10, "found": 20, "found_at_least": False}}
    _, text = _run(monkeypatch, {"tool_a": [MISSING, second]}, ["tool_a", "tool_a"])
    assert "10 von 20" in text and "45" not in text


def test_several_tools_give_one_notice_without_numbers(monkeypatch):
    _, text = _run(monkeypatch, {"tool_a": [MISSING], "tool_b": [MISSING]}, ["tool_a", "tool_b"])
    assert text.count("Hinweis:") == 1 and text.endswith(streaming._INCOMPLETE_NOTICE["de"][0])


def test_fallback_cut_in_the_agent_logs_tool_and_size(monkeypatch, caplog):
    caplog.set_level(logging.WARNING)
    _, text = _run(monkeypatch, {"tool_big": [{"data": "y" * 20000}]}, ["tool_big"])
    assert text.endswith(streaming._INCOMPLETE_NOTICE["de"][0])
    assert any("tool=tool_big" in r.getMessage() and "size=" in r.getMessage() for r in caplog.records)


def test_cut_result_repaired_by_a_complete_one_of_the_same_tool(monkeypatch):
    _, text = _run(monkeypatch, {"tool_big": [{"data": "y" * 20000}, COMPLETE]}, ["tool_big", "tool_big"])
    assert text == "Antwort."


# ---------------------------------------------------------------- cards and images
def _image_tool(monkeypatch, name, kind):
    full = [{"source_id": f"s{i:011d}", "kind": kind, "title": f"T{i}"} for i in range(100)]
    res = {"kind": kind, "results": full[:40], "count": 40, "incomplete": {"shown": 40, "found": 100, "found_at_least": False},
           "_meta": {"full_results": full}}
    monkeypatch.setattr(real_tools, "ARCHIVE_TOOLS_URL", "http://x")
    from tests.test_agent_core import _ToolClient
    _ToolClient.result = res


def test_images_web_all_cards_no_notice_and_voice_notice(monkeypatch):
    _image_tool(monkeypatch, "search_images", "image")
    out = _run_stream(monkeypatch, [_tool_call_round("search_images", {"query": "Strand"}), _text_round("Bilder."), _text_round("Bilder.")],
                      archive_access=True)
    cards = [e for e in _events(out) if e.get("type") == "vision_results"]
    assert len(cards) == 1 and len(cards[0]["results"]) == 100
    assert "Hinweis" not in _tokens([e for e, _ in out]) and "von 100" not in _tokens([e for e, _ in out])
    out = _run_stream(monkeypatch, [_tool_call_round("search_images", {"query": "Strand"}), _text_round("Bilder."), _text_round("Bilder.")],
                      archive_access=True, strip_links=True)
    assert _tokens([e for e, _ in out]).endswith("Das waren 40 von 100 Einträgen.")
    assert '"_meta"' not in _FakeLLMClient_tool_content()


def test_documents_keep_all_cards_and_still_get_the_notice(monkeypatch):
    _image_tool(monkeypatch, "search_documents", "document")
    out = _run_stream(monkeypatch, [_tool_call_round("search_documents", {"query": "Noten"}), _text_round("Liste."), _text_round("Liste.")],
                      archive_access=True)
    cards = [e for e in _events(out) if e.get("type") == "vision_results"]
    assert len(cards[0]["results"]) == 100
    assert "40 von 100" in _tokens([e for e, _ in out])


def _FakeLLMClient_tool_content():
    from tests.test_agent_core import _tool_msgs
    return "".join(m["content"] for m in _tool_msgs())
