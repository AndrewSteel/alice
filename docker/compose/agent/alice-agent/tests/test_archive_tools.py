"""PROJ-128: the chat calls alice-search-tools directly — no n8n webhook (AK-49), no leftovers of
alice-tool-search / alice-mail-tools (AK-50), vision_results with source ids (AK-52), compact history (AK-53)."""
import asyncio
import importlib.util
import json
import re
from pathlib import Path
from unittest.mock import AsyncMock

from app import streaming
from tests.test_streaming_calendar import _Exc, _FakeLLMClient, _text_round, _tool_call_round, _tokens

APP = Path(__file__).parent.parent
_spec = importlib.util.spec_from_file_location("app._tools_archive_tools", APP / "app" / "tools.py")
real_tools = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(real_tools)

DOC_RESULT = {"kind": "document", "count": 1, "more_available": False, "results": [{
    "source_id": "doc000000001", "kind": "document", "title": "Mietvertrag", "doc_type": "Contract",
    "document_date": "2023-05-01", "sender": "Vermieter", "summary": "Ein Vertrag", "page": "7", "page_type": "Seite",
    "passages": [{"text": "Kündigungsfrist drei Monate", "page": "7"}]}]}


class _Resp:
    def __init__(self, data, status=200):
        self.data, self.status_code = data, status

    def json(self):
        return self.data


class _ArchiveClient(_FakeLLMClient):
    """LLM stream as in the other tests + `post` for the archive service."""
    posts: list = []
    results: dict = {}

    async def post(self, url, json=None, timeout=None):
        _ArchiveClient.posts.append((url, json))
        return _Resp(_ArchiveClient.results.get(url.rsplit("/", 1)[1], {"results": []}))


def _run(monkeypatch, rounds, results, archive_access=True):
    monkeypatch.setattr(streaming.httpx, "AsyncClient", _ArchiveClient, raising=False)
    monkeypatch.setattr(streaming.httpx, "TimeoutException", _Exc, raising=False)
    monkeypatch.setattr(streaming.httpx, "HTTPError", _Exc, raising=False)
    monkeypatch.setattr(real_tools, "ARCHIVE_TOOLS_URL", "http://alice-search-tools:8023")
    monkeypatch.setattr(streaming, "tools", real_tools)
    _FakeLLMClient.rounds, _FakeLLMClient.payloads, _ArchiveClient.posts = list(rounds), [], []
    _ArchiveClient.results = results

    async def collect():
        return [(sse.decode(), side) async for sse, side in streaming.stream_chat(
            user_message="x", history=[], system_prompt="s", user_id="user-1", archive_access=archive_access)]
    return asyncio.run(collect())


def test_every_archive_tool_goes_to_the_new_service(monkeypatch):
    """AK-49"""
    calls = [("search_documents", {"query": "Kündigungsfrist"}), ("search_emails", {"query": "Zahnarzt"}),
             ("search_images", {"location": "Rimini"}), ("get_source_details", {"source_id": "doc000000001", "pages": "7"}),
             ("query_bookings", {"mode": "summary", "counterparty": "Strom", "date_from": "2024-01-01"})]
    rounds = [[{"choices": [{"delta": {"tool_calls": [
        {"index": i, "id": f"c{i}", "type": "function", "function": {"name": n, "arguments": json.dumps(a)}}
        for i, (n, a) in enumerate(calls)]}, "finish_reason": "tool_calls"}]}], _text_round("Fertig.")]
    results = {"search_documents": DOC_RESULT, "search_images": {"kind": "image", "results": [{"source_id": "img000000001"}], "count": 1},
                   "query_bookings": {"kind": "booking", "mode": "summary",
               "totals": [{"currency": "EUR", "sum": "-150.30", "count": 3}]}}
    events = _run(monkeypatch, rounds, results)
    assert _ArchiveClient.posts == [
        (f"http://alice-search-tools:8023/internal/tools/{n}", {"user_id": "user-1", "arguments": a}) for n, a in calls]
    assert not any("n8n" in url or "webhook" in url for url, _ in _ArchiveClient.posts)
    # the result reaches the LLM in the next round
    tool_msgs = [m for p in _FakeLLMClient.payloads for m in p["messages"] if m.get("role") == "tool"]
    assert any('"sum": "-150.30"' in m["content"] for m in tool_msgs)
    assert any("Kündigungsfrist drei Monate" in m["content"] for m in tool_msgs)
    # PROJ-151: the system appends the sources line (fallback: strongest hits)
    assert _tokens([e for e, _ in events]).startswith("Fertig.\n\nQuellen: Mietvertrag")


def test_vision_results_event_has_source_id_and_page(monkeypatch):
    """AK-52"""
    events = _run(monkeypatch, [_tool_call_round("search_documents", {"query": "x"}), _text_round("ok")],
                  {"search_documents": DOC_RESULT})
    vision = [json.loads(e[len("data: "):]) for e, _ in events if '"vision_results"' in e]
    assert len(vision) == 1
    card = vision[0]["results"][0]
    assert (card["source_id"], card["kind"], card["filename"], card["summary"], card["page"]) == (
        "doc000000001", "document", "Mietvertrag", "Ein Vertrag", "7")
    assert card["metadata"]["date"] == "2023-05-01"


def test_no_vision_event_for_structured_queries(monkeypatch):
    events = _run(monkeypatch, [_tool_call_round("query_invoices", {}), _text_round("ok")],
                  {"query_invoices": {"kind": "invoice", "results": [{"source_id": "inv000000001"}]}})
    assert not any('"vision_results"' in e for e, _ in events)


def test_result_is_stored_compactly(monkeypatch):
    """AK-53"""
    big = {**DOC_RESULT, "results": [{**DOC_RESULT["results"][0], "summary": "x" * 5000}]}
    events = _run(monkeypatch, [_tool_call_round("search_documents", {"query": "x"}), _text_round("ok")],
                  {"search_documents": big})
    side = next(side for _, side in events if side)
    entry = side["tool_calls"][0]
    assert entry["tool"] == "search_documents" and entry["ok"] is True and len(entry["result_preview"]) <= 300


def test_service_outage_is_an_error_for_the_llm(monkeypatch):
    class Down(_ArchiveClient):
        async def post(self, url, json=None, timeout=None):
            raise _Exc("connection refused")
    monkeypatch.setattr(streaming.httpx, "AsyncClient", Down, raising=False)
    monkeypatch.setattr(streaming.httpx, "TimeoutException", _Exc, raising=False)
    monkeypatch.setattr(streaming.httpx, "HTTPError", _Exc, raising=False)
    monkeypatch.setattr(real_tools, "ARCHIVE_TOOLS_URL", "http://alice-search-tools:8023")
    monkeypatch.setattr(real_tools.httpx, "TimeoutException", _Exc, raising=False)
    monkeypatch.setattr(real_tools.httpx, "HTTPError", _Exc, raising=False)
    res = asyncio.run(real_tools.execute_tool("search_documents", {"query": "x"}, "u", Down(), archive_access=True))
    assert res["error"] == "search_unavailable" and "nicht verfügbar" in res["message"]


def test_guest_gets_no_tools_and_denied_call_makes_no_request(monkeypatch):
    """AK-1/AK-2 in the chat service"""
    names = {t["function"]["name"] for t in real_tools.tool_schema(False)}
    assert not names & real_tools.ARCHIVE_TOOLS
    events = _run(monkeypatch, [_tool_call_round("search_documents", {"query": "x"}), _text_round("Keine Berechtigung.")],
                  {"search_documents": DOC_RESULT}, archive_access=False)
    assert _ArchiveClient.posts == []
    assert not any('"vision_results"' in e for e, _ in events)


def test_no_leftovers_of_the_n8n_search_tools():
    """AK-50: neither calls nor configuration of alice-tool-search / alice-mail-tools in the chat service"""
    pattern = re.compile(r"tool-search|mail-tools|N8N_TOOL_SEARCH|N8N_TOOL_MAIL|_call_n8n_search|_call_n8n_mail|"
                         r"get_document_details|get_email_body|EMAIL_BODY_MAX_CHARS|weaviate_id")
    files = [*APP.glob("app/*.py"), APP / ".env.example", APP / "compose.yml", APP / "Dockerfile", APP / "requirements.txt"]
    hits = [(str(f.relative_to(APP)), m.group(0)) for f in files for m in pattern.finditer(f.read_text())]
    assert hits == []


def test_tool_descriptions_keep_the_proven_rules():
    """The LLM is told: take search terms verbatim, ask before limit=100, mention more_available, recency,
    use the structured queries for sums and counts, report outages."""
    schema = {t["function"]["name"]: t["function"] for t in real_tools.tool_schema(True)}
    text = json.dumps(schema, ensure_ascii=False)
    for needle in ("unverändert", "limit=100", "more_available", "recency", "summary", "search_unavailable",
                   "index_backlog", "NICHT paraphrasieren"):
        assert needle in text, needle
    assert "query_bookings" in schema["search_documents"]["description"] or "query_" in schema["search_documents"]["description"]
    assert set(schema["search_images"]["parameters"]["properties"]) >= {"location", "query", "date_from", "date_to", "limit"}
