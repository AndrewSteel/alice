"""PROJ-132: the chat offers wiki_search / wiki_read_page to admin and haushalt, calls alice-wiki-view directly
(no n8n), keeps the other tools unchanged, announces the delivered pages and reads no URLs aloud."""
import asyncio
import json

from app import streaming
from tests.test_archive_tools import _ArchiveClient, _Resp, real_tools
from tests.test_streaming_calendar import _Exc, _FakeLLMClient, _text_round, _tool_call_round

SEARCH = {"kind": "wiki", "total": 1, "more_available": False, "results": [
    {"id": "p-aaaaaaaaaa", "type": "organization", "title": "Stadtwerke", "url": "/wiki/p-aaaaaaaaaa"}]}
PAGE = {"kind": "wiki_page", "id": "p-aaaaaaaaaa", "title": "Stadtwerke", "page_links": [
    {"target_id": "p-bbbbbbbbbb", "title": "Vertrag"}, {"target_id": "p-zzzzzzzzzz", "broken": True}],
    "linked_from": [{"id": "p-cccccccccc", "type": "topic", "title": "T"}],
    "content": [{"section": "A", "statements": [{"state": "fact", "text": "x", "sources": ["a1b2c3d4e5f6"]}]}]}
DETAIL = {"kind": "source", "source_id": "a1b2c3d4e5f6", "title": "Rechnung"}


def _run(monkeypatch, rounds, results, archive_access=True, strip_links=False):
    monkeypatch.setattr(streaming.httpx, "AsyncClient", _ArchiveClient, raising=False)
    monkeypatch.setattr(streaming.httpx, "TimeoutException", _Exc, raising=False)
    monkeypatch.setattr(streaming.httpx, "HTTPError", _Exc, raising=False)
    monkeypatch.setattr(real_tools, "ARCHIVE_TOOLS_URL", "http://alice-search-tools:8023")
    monkeypatch.setattr(real_tools, "WIKI_TOOLS_URL", "http://alice-wiki-view:8025")
    monkeypatch.setattr(streaming, "tools", real_tools)
    _FakeLLMClient.rounds, _FakeLLMClient.payloads, _ArchiveClient.posts = list(rounds), [], []
    _ArchiveClient.results = results

    async def collect():
        return [(sse.decode(), side) async for sse, side in streaming.stream_chat(
            user_message="x", history=[], system_prompt="s", user_id="user-1", archive_access=archive_access,
            strip_links=strip_links)]
    return asyncio.run(collect())


def _names(access):
    return {t["function"]["name"] for t in real_tools.tool_schema(access)}


def test_offered_to_household_and_not_to_guests():
    """AK-1/AK-2"""
    full = _names(True)
    assert {"wiki_search", "wiki_read_page"} <= full and {"search_documents", "remember", "recall"} <= full
    assert not _names(False) & {"wiki_search", "wiki_read_page"}


def test_direct_call_of_a_guest_is_denied_without_request(monkeypatch):
    """AK-2"""
    for tool, args in (("wiki_search", {"query": "x"}), ("wiki_read_page", {"page_id": "p-aaaaaaaaaa"})):
        res = asyncio.run(real_tools.execute_tool(tool, args, "u", _ArchiveClient(), archive_access=False))
        assert res["error"] == "access_denied" and "results" not in res
    assert _ArchiveClient.posts == [] or all("wiki" not in u for u, _ in _ArchiveClient.posts)


def test_tool_loop_search_read_detail(monkeypatch):
    """AK-31: wiki_search → wiki_read_page → get_source_details; results reach the LLM, history is compact"""
    rounds = [_tool_call_round("wiki_search", {"query": "stadtwerke"}),
              _tool_call_round("wiki_read_page", {"page_id": "p-aaaaaaaaaa"}),
              _tool_call_round("get_source_details", {"source_id": "a1b2c3d4e5f6"}), _text_round("Fertig.")]
    events = _run(monkeypatch, rounds, {"wiki_search": SEARCH, "wiki_read_page": PAGE, "get_source_details": DETAIL})
    assert _ArchiveClient.posts == [
        ("http://alice-wiki-view:8025/internal/tools/wiki_search",
         {"user_id": "user-1", "arguments": {"query": "stadtwerke"}}),
        ("http://alice-wiki-view:8025/internal/tools/wiki_read_page",
         {"user_id": "user-1", "arguments": {"page_id": "p-aaaaaaaaaa"}}),
        ("http://alice-search-tools:8023/internal/tools/get_source_details",
         {"user_id": "user-1", "arguments": {"source_id": "a1b2c3d4e5f6"}})]
    last = _FakeLLMClient.payloads[-1]["messages"]
    tool_msgs = [m for m in last if m.get("role") == "tool"]
    assert [m["name"] for m in tool_msgs] == ["wiki_search", "wiki_read_page", "get_source_details"]
    assert "Stadtwerke" in tool_msgs[0]["content"] and "a1b2c3d4e5f6" in tool_msgs[1]["content"]
    side = next(side for _, side in events if side)
    assert [c["tool"] for c in side["tool_calls"]] == ["wiki_search", "wiki_read_page", "get_source_details"]
    assert all(len(c["result_preview"]) <= 300 for c in side["tool_calls"])
    # no vision cards for wiki hits
    assert not any('"vision_results"' in e for e, _ in events)


def test_delivered_pages_are_announced(monkeypatch):
    """AK-32 (server part): the WebApp links /wiki/<id> only for pages a wiki tool delivered"""
    events = _run(monkeypatch, [_tool_call_round("wiki_search", {"query": "s"}),
                                _tool_call_round("wiki_read_page", {"page_id": "p-aaaaaaaaaa"}), _text_round("ok")],
                  {"wiki_search": SEARCH, "wiki_read_page": PAGE})
    ids = [json.loads(e[len("data: "):])["ids"] for e, _ in events if '"wiki_pages"' in e]
    assert ids[0] == ["p-aaaaaaaaaa"]
    assert ids[1] == ["p-aaaaaaaaaa", "p-bbbbbbbbbb", "p-cccccccccc"]  # broken link is not announced


def test_wiki_outage_is_an_error_for_the_llm(monkeypatch):
    """AK-26 (chat side)"""
    class Down(_ArchiveClient):
        async def post(self, url, json=None, timeout=None):
            raise _Exc("refused")
    monkeypatch.setattr(real_tools, "WIKI_TOOLS_URL", "http://alice-wiki-view:8025")
    monkeypatch.setattr(real_tools.httpx, "TimeoutException", _Exc, raising=False)
    monkeypatch.setattr(real_tools.httpx, "HTTPError", _Exc, raising=False)
    res = asyncio.run(real_tools.execute_tool("wiki_search", {"query": "x"}, "u", Down(), archive_access=True))
    assert res["error"] == "wiki_unavailable" and "nicht verfügbar" in res["message"]
    monkeypatch.setattr(real_tools, "WIKI_TOOLS_URL", "")
    res = asyncio.run(real_tools.execute_tool("wiki_search", {"query": "x"}, "u", Down(), archive_access=True))
    assert res["error"] == "wiki_unavailable"


def test_descriptions_carry_the_rules():
    """AK-30"""
    schema = {t["function"]["name"]: t["function"] for t in real_tools.tool_schema(True)}
    for name in ("wiki_search", "wiki_read_page"):
        d = schema[name]["description"]
        for needle in ("hypothesis", "NIE als Fakt", "contradiction", "beide Angaben", "outdated", "Entwicklung",
                       "query_", "get_source_details", "wiki_backlog", "wiki_unavailable", "Archivsuche",
                       "[Titel](/wiki/<seiten-id>)", "nie erfundene"):
            assert needle in d, (name, needle)
    assert "section" in schema["wiki_read_page"]["description"] and "truncated" in schema["wiki_read_page"]["description"]
    assert schema["wiki_search"]["parameters"]["properties"]["type"]["enum"] == [
        "person", "organization", "contract", "account", "security", "place", "topic"]


def test_other_tools_unchanged():
    """AK-35 (schema part)"""
    names = _names(True)
    assert {"remember", "recall", "search_documents", "query_bookings", "get_source_details"} <= names


def _strip(chunks):
    s = streaming.LinkStripper()
    return "".join(s.feed(c) for c in chunks) + s.flush()


def test_link_stripper_reduces_links_to_text():
    """AK-33"""
    text = "Siehe [Stadtwerke](/wiki/p-aaaaaaaaaa) und [Vertrag](/wiki/p-bbbbbbbbbb). Preis [35 €] ok [a] (x)."
    assert _strip([text]) == "Siehe Stadtwerke und Vertrag. Preis [35 €] ok [a] (x)."
    for size in (1, 2, 3, 7):  # also when a link is split across chunks
        assert _strip([text[i:i + size] for i in range(0, len(text), size)]) == "Siehe Stadtwerke und Vertrag. Preis [35 €] ok [a] (x)."
    assert _strip(["Ende [offen"]) == "Ende [offen"


def test_spoken_answer_has_no_url(monkeypatch):
    """AK-33 in the stream; web answers keep the link"""
    answer = ["Das steht bei [Stadtwerke](/wi", "ki/p-aaaaaaaaaa) im Wiki."]
    rounds = lambda: [_tool_call_round("wiki_search", {"query": "s"}),
                      [{"choices": [{"delta": {"content": c}}]} for c in answer]
                      + [{"choices": [{"delta": {}, "finish_reason": "stop"}]}]]
    ev = _run(monkeypatch, rounds(), {"wiki_search": SEARCH}, strip_links=True)
    text = "".join(json.loads(e[6:])["content"] for e, _ in ev if '"type": "token"' in e)
    assert text == "Das steht bei Stadtwerke im Wiki." and "/wiki/" not in text
    assert not any('"wiki_pages"' in e for e, _ in ev)
    assert next(side for _, side in ev if side)["final_text"] == text
    ev = _run(monkeypatch, rounds(), {"wiki_search": SEARCH})
    text = "".join(json.loads(e[6:])["content"] for e, _ in ev if '"type": "token"' in e)
    assert "[Stadtwerke](/wiki/p-aaaaaaaaaa)" in text


def test_wiki_search_description_rules():
    """AK-43: search rules in the tool description"""
    d = next(t["function"]["description"] for t in real_tools.tool_schema(True) if t["function"]["name"] == "wiki_search")
    for part in ("NICHT übersetzen", "ist deutsch", "kurze, markante", "bei 0 Treffern", "Teiltreffer", "wiki_read_page"):
        assert part in d
