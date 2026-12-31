"""PROJ-183: the fixed notice appears only when a tool reports missing entries (AK-13..24, AK-28)."""
import json
import logging
from pathlib import Path

from app import answer_quality, fit, registry, streaming
from tests.test_agent_core import _events, _run_stream, _tokens, _tool_call_round, _text_round, real_tools
from tests.test_answer_quality import run
from tests.test_streaming_calendar import _FakeLLMClient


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


# Live test 2026-12-31: the additional search with the user's terms (PROJ-151) made the merged result too large
def _mails(prefix, n, text=900):
    return [{"source_id": f"{prefix}{i}", "kind": "email", "title": f"Mail {prefix}{i}", "summary": "s" * 200,
             "passages": [{"text": "p" * text}]} for i in range(n)]


def _tool_result(hits, **extra):
    """As the search tool delivers it: shortened to the limit, the full hits in `_meta`."""
    out = {"kind": "email", "results": hits, "count": len(hits), "more_available": False, **extra}
    return fit.fit_list(out, streaming.TOOL_RESULT_MAX_CHARS, "results",
                        [fit.passage_step(), fit.field_step("summary")], keep_full=True)


def _merged_run(monkeypatch, caplog, first, extra):
    caplog.set_level(logging.WARNING)
    out, calls = run(monkeypatch, "Gibt es eine Mail zum Zählerausbau?",
                     [_tool_call_round("search_emails", {"query": "Gas Zähler"}), _text_round("Antwort.")],
                     {"search_emails": [first, extra]})
    assert len(calls) == 2, "the additional search did not run"
    payload = next(m for m in _FakeLLMClient.payloads[1]["messages"] if m["role"] == "tool")["content"]
    assert len(payload) <= streaming.TOOL_RESULT_MAX_CHARS
    assert not any("Tool result cut" in r.getMessage() for r in caplog.records)
    return json.loads(payload), _tokens([e for e, _ in out])


def test_merged_results_are_shortened_without_a_notice(monkeypatch, caplog):
    first, extra = _tool_result(_mails("a", 15)), _tool_result(_mails("b", 10))
    assert len(json.dumps(first["results"])) + len(json.dumps(extra["results"])) > streaming.TOOL_RESULT_MAX_CHARS
    seen, text = _merged_run(monkeypatch, caplog, first, extra)
    assert [r["source_id"] for r in seen["results"]] == [f"a{i}" for i in range(15)] + [f"b{i}" for i in range(10)]
    assert "Hinweis" not in text


def test_merged_results_with_missing_hits_give_the_numbers(monkeypatch, caplog):
    first, extra = _tool_result(_mails("a" * 200, 60)), _tool_result(_mails("b" * 200, 60))
    assert first["incomplete"]["found"] == 60
    seen, text = _merged_run(monkeypatch, caplog, first, extra)
    n = len(seen["results"])
    assert seen["incomplete"] == {"shown": n, "found": 120, "found_at_least": False}
    assert f"nur {n} von 120 Einträgen" in text


def test_merged_results_keep_all_hits_for_the_cards():
    merged = answer_quality.merge_results(_tool_result(_mails("a", 100)), _tool_result(_mails("b", 100)),
                                          streaming.TOOL_RESULT_MAX_CHARS)
    full = merged["_meta"]["full_results"]
    assert len(full) == 200 and full[-1]["passages"][0]["text"] == "p" * 900


def test_fit_copies_are_identical():
    compose = Path(__file__).resolve().parents[3]
    copies = [compose / p / "app/fit.py" for p in
              ("agent/alice-agent", "tools/alice-search-tools", "communication/alice-wiki-view")]
    assert len({p.read_text() for p in copies}) == 1
