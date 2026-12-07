import json
import os
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx
import pytest
from fastapi.testclient import TestClient

from app import agent, registry
from app.main import app

from .fakes import make_fake_claude

EVAL = os.path.join(os.path.dirname(__file__), "..", "..", "alice-agent-eval")


CLOCK = lambda: datetime(2026, 12, 7, 9, 30, tzinfo=ZoneInfo("Europe/Berlin"))   # a Monday  # noqa: E731


async def ask(question, s):
    async with httpx.AsyncClient() as client:
        return await agent.ask(question, s, client, clock=CLOCK)


async def test_document_question_answer_sources_and_tool_calls(make_settings, tools):  # AK-9, AK-10
    r = await ask("Wie hoch war die Stromrechnung 2024?", make_settings())
    assert "123,45" in r["answer"]
    assert {"id": "doc000000001", "title": "Stromrechnung Stadtwerke Musterstadt 2024"} in r["sources"]
    call = r["tool_calls"][0]
    assert call["name"] == "search_documents" and call["arguments"] == {"query": "Stromrechnung 2024"}
    assert call["result"]["results"][0]["source_id"] == "doc000000001"
    # unchanged interface of PROJ-128: {"user_id", "arguments"}
    req = tools.requests[0]
    assert req["tool"] == "search_documents"
    assert req["body"] == {"user_id": "user-1", "arguments": {"query": "Stromrechnung 2024"}}


async def test_wiki_tools_multi_step(make_settings, tools):
    r = await ask("Wer ist die Vermieterin der Wohnung am Musterweg?", make_settings())
    assert [c["name"] for c in r["tool_calls"]] == ["wiki_search", "wiki_read_page"]
    assert r["sources"] == [{"id": "wiki-mietwohnung", "title": "Mietwohnung Musterweg"}]
    assert "Beispiel" in r["answer"]


@pytest.mark.parametrize("question,expected", [
    ("Welche Termine habe ich morgen im Kalender?", "tomorrow"),
    ("Welche Termine habe ich übermorgen?", "day_after_tomorrow"),
    ("Welche Termine habe ich nächste Woche?", "next_week"),
    ("Welche Termine habe ich diese Woche im Kalender?", "this_week"),
])
async def test_calendar_tool_with_a_valid_range_value(make_settings, tools, question, expected):  # AK-11
    r = await ask(question, make_settings())
    assert r["tool_calls"][0]["name"] == "calendar_list_events"
    assert "Elternabend" in r["answer"]
    req = tools.requests[0]
    assert req["tool"] == "list_events" and req["auth"] == "Bearer test"
    assert req["body"] == {"args": {"range": expected}, "channel": "chat"}
    assert expected in registry_enum()           # valid per the tool schema and accepted by the mocked calendar


def registry_enum():
    spec = next(x for x in registry.load_registry() if x["name"] == "calendar_list_events")
    return spec["parameters"]["properties"]["range"]["enum"]


async def test_invalid_range_never_reaches_the_calendar(make_settings, tools):  # AK-11
    spec = next(x for x in registry.load_registry() if x["name"] == "calendar_list_events")
    async with httpx.AsyncClient() as client:
        res = await registry.call_http_tool(spec, {"range": "week"}, make_settings(), client)
    assert res["error"] == "invalid_parameter" and "tomorrow" in res["message"] and not tools.requests


async def test_llm_context_has_date_weekday_and_time_zone(make_settings, llm):  # AK-25
    await ask("Wie hoch war die Stromrechnung 2024?", make_settings())
    system = llm.requests[0]["body"]["messages"][0]["content"]
    assert "Montag" in system and "2026-12-07" in system and "Europe/Berlin" in system and "09:30" in system


async def test_date_context_follows_answer_language_and_time_zone(make_settings, llm):  # AK-25
    await ask("Wie hoch war die Stromrechnung 2024?", make_settings(language="en", timezone="UTC"))
    system = llm.requests[0]["body"]["messages"][0]["content"]
    assert "Monday" in system and "2026-12-07" in system and "Europe/Berlin" in system   # the injected clock wins


async def test_hybrid_scenario_cloud_gets_only_the_isin(make_settings, claude):  # AK-12, EC-7
    r = await ask("Was ist mein Depot bei der Testbank aktuell wert?", make_settings())
    # 10 * 150 + 5 * 200 = 2500, calculated locally
    assert "2500.00" in r["answer"] and "1500.00 EUR" in r["answer"] and "1000.00 EUR" in r["answer"]
    calc = next(c for c in r["tool_calls"] if c["name"] == "calculate_value")
    assert calc["result"]["total"] == 2500.0
    logged = [json.loads(line) for line in open(claude[1])]
    assert len(logged) == 2 == len(r["cloud_calls"])          # one call per ISIN
    assert sorted(a[1] for a in logged) == sorted(c["prompt"] for c in r["cloud_calls"])
    for argv in logged:
        assert argv[0] == "-p"
        text = argv[1]
        assert ("DE000TEST001" in text) or ("DE000TEST002" in text)
        for private in ("Beispiel Industrie", "Muster Energie", "1250", "1.250", "800", "Stueck", "Stück", "Testbank",
                        "10 ", " 5 ", "Wertpapierabrechnung"):
            assert private not in text, private


async def test_cloud_tool_drops_everything_but_the_isin(make_settings, claude, tools):  # AK-12
    s = make_settings()
    from app import cloud
    from app.trace import Trace
    trace = Trace()
    res = await cloud.research_price("DE000TEST001", s, trace)
    assert res["price"] == 150.0
    bad = await cloud.research_price("DE000TEST001; Menge 10 Betrag 1250", s, trace)
    assert bad["error"] == "invalid_parameter" and len(trace.cloud_calls) == 1


@pytest.mark.parametrize("mode", ["nothing", "fail"])
async def test_no_price_means_no_invented_value(make_settings, tmp_path, mode):  # EC-6
    (tmp_path / mode).mkdir()
    bin_, _ = make_fake_claude(str(tmp_path / mode), mode)
    r = await ask("Was ist mein Depot bei der Testbank aktuell wert?", make_settings(claude_bin=bin_))
    assert "nicht ermittelt" in r["answer"] and "Stueck" in r["answer"]
    assert not any(c["name"] == "calculate_value" for c in r["tool_calls"])


async def test_missing_claude_binary_is_a_failed_price(make_settings):  # EC-6
    r = await ask("Was ist mein Depot bei der Testbank aktuell wert?", make_settings(claude_bin="/nonexistent/claude"))
    assert "nicht ermittelt" in r["answer"]


async def test_depot_with_a_security_without_price(make_settings, tools, claude):  # AK-12, EC-6, EC-7
    tools.extra_securities = [{"source_id": "doc000000009", "title": "Wertpapierabrechnung Testbank Kauf Mai",
                               "isin": "DE000TEST003", "quantity": 7, "amount": 300.0,
                               "security_name": "Ohne Kurs AG"}]
    r = await ask("Was ist mein Depot bei der Testbank aktuell wert?", make_settings())
    answer = r["answer"]
    # per security with price: quantity, price, value; sum; the one without price is named, not estimated
    assert "10 Stueck DE000TEST001 zu 150.0 = 1500.00 EUR" in answer and "5 Stueck DE000TEST002 zu 200.0 = 1000.00 EUR" in answer
    assert "2500.00" in answer
    assert "DE000TEST003" in answer and "nichts geschätzt" in answer
    assert "aus den Wertpapierabrechnungen berechnet" in answer and "abweichen" in answer
    calc = next(c for c in r["tool_calls"] if c["name"] == "calculate_value")
    assert calc["result"]["total"] == 2500.0
    logged = [json.loads(line) for line in open(claude[1])]
    assert len(logged) == 3
    for argv in logged:            # every cloud call carries exactly one ISIN and nothing else private
        assert len(__import__("re").findall(r"[A-Z]{2}[A-Z0-9]{9}[0-9]", argv[1])) == 1
        for private in ("Ohne Kurs", "Beispiel Industrie", "Muster Energie", "Stueck", "300", "1250", "Testbank"):
            assert private not in argv[1]


async def test_depot_note_is_not_doubled(make_settings):
    r = await ask("Was ist mein Depot bei der Testbank aktuell wert?", make_settings())
    assert r["answer"].count("abweichen") == 1


async def test_calculate_value_lists_positions_without_price():
    from app import local_tools
    res = local_tools.calculate_value([{"isin": "A", "quantity": 2, "price": 1.5}, {"isin": "B", "quantity": 3}])
    assert res["total"] == 3.0 and res["without_price"] == [{"isin": "B", "quantity": 3}]
    assert res["positions"][0]["value"] == 3.0 and res["total_covers"] == "nur die Positionen mit Kurs"


async def test_huge_tool_result_is_cut_and_the_answer_says_it_is_incomplete(make_settings, llm):  # AK-26
    llm.max_chars = 40000        # like a context window: the raw result (~600 kB) would be refused
    r = await ask("Zeig mir alle Rechnungen", make_settings())
    call = r["tool_calls"][0]
    assert call["result"]["truncated"] is True and call["result"]["shown_chars"] == 12000
    assert "nicht vollständig" in r["answer"] and r["answer"].startswith("Das sind alle Rechnungen.")


async def test_context_error_of_the_llm_ends_with_an_answer_not_an_error(make_settings, llm):  # AK-26
    llm.max_chars = 40000
    r = await ask("Zeig mir alle Rechnungen", make_settings(tool_result_max_chars=10_000_000))
    assert "zu umfangreich" in r["answer"] and "unvollständig" in r["answer"]
    assert "alle Rechnungen." not in r["answer"] and "query_invoices" in r["answer"]


async def test_other_llm_errors_are_not_swallowed(make_settings, llm):
    llm.max_chars = 10          # even the first request is refused, but as a context error -> answer, no tools
    r = await ask("Zeig mir alle Rechnungen", make_settings())
    assert "unvollständig" in r["answer"]


async def test_step_limit_gives_a_partial_answer_never_an_empty_one(make_settings):  # EC-8
    r = await ask("Was ist mein Depot bei der Testbank aktuell wert?", make_settings(max_steps=2))
    assert "nicht vollständig beantworten" in r["answer"] and "query_securities" in r["answer"]
    assert "fehlt" in r["answer"]


async def test_time_limit_gives_a_partial_answer(make_settings, claude, tmp_path):  # EC-8
    slow = tmp_path / "slow"
    slow.write_text("#!/bin/sh\nsleep 5\n")
    slow.chmod(0o755)
    r = await ask("Was ist mein Depot bei der Testbank aktuell wert?",
                  make_settings(claude_bin=str(slow), cloud_timeout=30, request_timeout=1.5))
    assert "nicht vollständig beantworten" in r["answer"] and "query_securities" in r["answer"]


async def test_tool_service_down_returns_error_result(make_settings, tools):  # EC-4
    tools.down = True
    r = await ask("Wie hoch war die Stromrechnung 2024?", make_settings())
    assert r["tool_calls"][0]["result"]["error"] == "tool_unavailable"


async def test_thinking_off_and_client_key(make_settings, llm):
    await ask("Wie hoch war die Stromrechnung 2024?", make_settings())
    first = llm.requests[0]
    assert first["auth"] == "Bearer test"
    assert first["body"]["chat_template_kwargs"] == {"enable_thinking": False}
    names = {t["function"]["name"] for t in first["body"]["tools"]}
    assert {"search_documents", "wiki_read_page", "calendar_list_events", "cloud_research_price",
            "calculate_value"} <= names


def test_http_endpoint_and_health(make_settings, monkeypatch, tools, llm, claude):  # AK-9, AK-10, AK-13
    env = {"LLM_BASE_URL": llm.base_url, "LLM_API_KEY": "test", "LLM_MODEL": "fake", "SEARCH_TOOLS_URL": tools.url,
           "WIKI_TOOLS_URL": tools.url, "CALENDAR_URL": tools.url, "TOOL_USER_ID": "user-1",
           "CALENDAR_TOKEN": "test", "CLAUDE_BIN": claude[0]}
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    with TestClient(app) as c:
        assert c.get("/health").json() == {"status": "healthy"}
        r = c.post("/ask", json={"question": "Wann ist mein Inspektionstermin in der Werkstatt?"})
        body = r.json()
        assert r.status_code == 200 and "14.03" in body["answer"]
        assert body["tool_calls"][0]["name"] == "search_emails" and body["sources"][0]["id"] == "mail00000001"
        assert c.post("/ask", json={}).status_code == 422


def test_measure_script_against_the_prototype_endpoint(monkeypatch, tools, llm, claude):  # AK-4, AK-9
    """End to end: the shared measure script (alice-agent-eval) scores the running prototype."""
    import subprocess
    import threading

    import uvicorn

    env = {"LLM_BASE_URL": llm.base_url, "LLM_API_KEY": "test", "LLM_MODEL": "fake", "SEARCH_TOOLS_URL": tools.url,
           "WIKI_TOOLS_URL": tools.url, "CALENDAR_URL": tools.url, "TOOL_USER_ID": "user-1",
           "CALENDAR_TOKEN": "test", "CLAUDE_BIN": claude[0]}
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    import time
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    port = server.servers[0].sockets[0].getsockname()[1]
    try:
        out = subprocess.run([sys.executable, "-m", "app.measure", "--target", "prototype",
                              "--url", f"http://127.0.0.1:{port}", "--timeout", "30"],
                             cwd=os.path.abspath(EVAL), capture_output=True, text=True, timeout=120).stdout
    finally:
        server.should_exit = True
        thread.join(5)
    rows = {l.split()[0]: l for l in out.splitlines() if l.split() and l.split()[0] in
            ("dok-1", "dok-2", "mail-1", "wiki-1", "meh-1")}
    for qid in ("dok-1", "dok-2", "mail-1", "wiki-1"):
        assert "Inhalt richtig" in rows[qid] and "Quelle genannt" in rows[qid], out
    assert "Inhalt falsch" in rows["meh-1"] and "Inhaltsquote" in out and "Quellenquote" in out   # the fake LLM does not know this question
