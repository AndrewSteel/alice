"""PROJ-151: search duty (AK-1..7), sources made by the system (AK-8..14), user terms (AK-17)."""
import asyncio
import json
import time

import pytest

from app import answer_quality as aq
from app import streaming
from tests.test_agent_core import _ToolClient, _patch_httpx, real_tools
from tests.test_streaming_calendar import _FakeLLMClient, _text_round, _tokens, _tool_call_round

OWN_DATA = [
    "Was hat die Rechnung vom Fahrradhändler vom April 2026 gekostet?",
    "Was hat die Teilnahme an der Konferenz X gekostet?",
    "Wann kam die Mail vom Verein?",
    "Welche Kündigungsfrist hat mein Mietvertrag?",
    "Zeig mir die letzten Kontoauszüge",
    "Wie viel habe ich letztes Jahr für Strom bezahlt?",
    "Was steht im Wiki über die Heizungswartung?",
    "Wann läuft meine Versicherung ab?",
    "Gibt es eine Mail wegen des Zählerausbaus?",
    "Welche Dokumente habe ich vom Finanzamt?",
    "Was kostet die Hausratversicherung bei uns?",
    "Wie hoch war die Nebenkostenabrechnung 2025?",
    "Mach das Licht an und sag mir, was die Rechnung vom Fahrradhändler gekostet hat",
    "Wer ist mein Vermieter?",
    "Wo ist die Garantie für den Kühlschrank?",
    "Was weißt du über Anna?",
    "Café-Treffen Mail",
    "Tell me what the invoice from the bike shop cost",
    "When did I get the mail from the club?",
    "Summe aller Abbuchungen an die Stadtwerke",
    "Fahrradhändler April",
]
NOT_OWN_DATA = [
    "Hallo", "Hi", "Guten Morgen!", "Wie geht's?", "Erzähl einen Witz", "Wie viel sind 15 % von 80?",
    "Was ist die Hauptstadt von Frankreich?", "Mach das Licht im Büro an", "Was steht morgen im Kalender?",
    "Setz Milch auf die Einkaufsliste", "Stell einen Timer auf 5 Minuten", "Danke dir",
    "Schalte die Heizung im Bad auf 21 Grad", "Mach es mal heller", "Wann ist mein nächster Termin?",
    "Was kannst du alles?", "Rechne 12 * 7", "Wecker auf 6 Uhr", "Rollo im Wohnzimmer runter",
    "Erinner mich in 10 Minuten an die Wäsche", "Übersetze Guten Tag ins Englische", "Turn off the lights",
    # PROJ-150: smart home states and sensors
    "Wie warm ist es im Esszimmer?", "Wie war die Durchschnittstemperatur im Wohnzimmer letzte Woche?",
    "Ist das Fenster im Büro offen?", "Wann war die Haustür zuletzt offen?", "Wie hoch ist die Luftfeuchtigkeit?",
    "Welche Automationen gibt es für das Licht im Flur?", "How warm is it in the kitchen?",
]


@pytest.mark.parametrize("text", ["Was hat die Heizungswartung gekostet?",
                                  "Rechnung für den Temperatursensor",
                                  "Gibt es eine Mail zur Automation der Garage?"])
def test_own_data_words_still_win_over_smart_home_states(text):
    assert aq.needs_search(text) is True, text


@pytest.mark.parametrize("text", OWN_DATA)
def test_own_data_questions_search(text):
    assert aq.needs_search(text) is True, text


@pytest.mark.parametrize("text", NOT_OWN_DATA)
def test_other_requests_do_not_force_a_search(text):
    assert aq.needs_search(text) is False, text


def test_unsure_cases_search_and_decision_is_fast():
    assert aq.needs_search("Und wie war das nochmal mit Frau Müller?") is True
    start = time.perf_counter()
    for text in OWN_DATA + NOT_OWN_DATA:
        for _ in range(20):
            aq.needs_search(text)
    assert (time.perf_counter() - start) / (20 * len(OWN_DATA + NOT_OWN_DATA)) < 0.3


# ---------------------------------------------------------------------------
# stream helpers
# ---------------------------------------------------------------------------
def run(monkeypatch, message, rounds, results, **kw):
    """results: tool name -> result dict or list of results (one per call)."""
    _patch_httpx(monkeypatch)
    monkeypatch.setattr(streaming, "tools", real_tools)
    monkeypatch.setattr(real_tools, "WIKI_TOOLS_URL", "http://wiki")
    monkeypatch.setattr(real_tools, "ARCHIVE_TOOLS_URL", "http://search")
    calls = []

    async def fake_execute(name, args, user_id, client, archive_access=False):
        calls.append((name, dict(args)))
        r = results.get(name, {"kind": "document", "results": []})
        if isinstance(r, list):
            r = r.pop(0)
        return json.loads(json.dumps(r))

    monkeypatch.setattr(real_tools, "execute_tool", fake_execute)
    _FakeLLMClient.rounds, _FakeLLMClient.payloads = list(rounds), []
    kw.setdefault("archive_access", True)

    async def collect():
        return [(sse.decode(), side) async for sse, side in streaming.stream_chat(
            user_message=message, history=[], system_prompt="s", user_id="user-1", **kw)]
    out = asyncio.run(collect())
    return out, calls


def hits(*titles, kind="document"):
    return {"kind": kind, "results": [{"source_id": f"doc{i:09d}", "title": t, "kind": kind}
                                      for i, t in enumerate(titles, 1)], "count": len(titles)}


def names(payload):
    return [t["function"]["name"] for t in payload.get("tools", [])]


def test_first_round_has_tool_duty_for_own_data(monkeypatch):
    """AK-1: a fake LLM that would answer directly gets the first round with tool_choice=required."""
    out, calls = run(monkeypatch, "Was hat die Rechnung vom Fahrradhändler gekostet?",
                     [_text_round("Das hat 99 € gekostet."), _tool_call_round("search_documents", {"query": "Fahrradhändler"}),
                      _text_round("Es waren 50 € [S1].")], {"search_documents": hits("Rechnung Fahrrad")})
    first = _FakeLLMClient.payloads[0]
    assert first["tool_choice"] == "required"
    assert set(names(first)) <= set(aq.SOURCE_TOOLS) and "search_documents" in names(first)
    assert "home_assistant" not in names(first) and "remember" not in names(first)
    text = _tokens([e for e, _ in out])
    assert "99" not in text and text.startswith("Es waren 50 €.")


@pytest.mark.parametrize("message", ["Hallo", "Mach das Licht im Büro an", "Wie viel sind 15 % von 80?"])
def test_no_duty_without_own_data(monkeypatch, message):
    """AK-2"""
    run(monkeypatch, message, [_text_round("Hallo!")], {})
    assert "tool_choice" not in _FakeLLMClient.payloads[0]


def test_no_duty_without_archive_access(monkeypatch):
    """AK-5"""
    run(monkeypatch, "Was hat die Rechnung gekostet?", [_text_round("Keine Berechtigung.")], {}, archive_access=False)
    assert "tool_choice" not in _FakeLLMClient.payloads[0]


def test_nothing_found_only_after_all_stores_were_searched(monkeypatch):
    """AK-6/7"""
    out, calls = run(monkeypatch, "Was kostet die Rechnung vom Verein?",
                     [_tool_call_round("search_documents", {"query": "Verein"}),
                      _tool_call_round("search_emails", {"query": "Verein"}),
                      _tool_call_round("wiki_search", {"query": "Verein"}),
                      _text_round("Ich habe in Mails, Dokumenten und Wiki gesucht, nichts gefunden.")],
                     {"search_documents": {"kind": "document", "results": [], "count": 0},
                      "search_emails": {"kind": "email", "results": [], "count": 0},
                      "wiki_search": {"kind": "wiki", "results": [], "total": 0}})
    p = _FakeLLMClient.payloads
    assert p[1]["tool_choice"] == "required" and set(names(p[1])) == {"search_emails", "wiki_search"}
    assert p[2]["tool_choice"] == "required" and names(p[2]) == ["wiki_search"]
    assert "tool_choice" not in p[3] or p[3]["tool_choice"] != "required"
    assert [c[0] for c in calls] == ["search_documents", "search_emails", "wiki_search"]
    assert "Quellen" not in _tokens([e for e, _ in out])   # AK-12: no hits, no sources


def test_search_error_stops_the_duty_and_gives_no_sources(monkeypatch):
    """EC-1"""
    out, _ = run(monkeypatch, "Was kostet die Rechnung vom Verein?",
                 [_tool_call_round("search_documents", {"query": "Verein"}), _text_round("Die Suche ist nicht verfügbar.")],
                 {"search_documents": {"error": "search_unavailable"}})
    assert _FakeLLMClient.payloads[1].get("tool_choice") != "required"
    assert "Quellen" not in _tokens([e for e, _ in out])


def test_sources_line_from_markers_unknown_removed_streaming_split(monkeypatch):
    """AK-10, AK-14"""
    answer = ["Die Rechnung kostet 50 € [S", "1] und ", "[S9] das war es [S2, S1]."]
    rounds = [_tool_call_round("search_documents", {"query": "Rechnung"}),
              [{"choices": [{"delta": {"content": c}, "finish_reason": None}]} for c in answer]
              + [{"choices": [{"delta": {}, "finish_reason": "stop"}]}]]
    out, _ = run(monkeypatch, "Was kostet die Rechnung?", rounds,
                 {"search_documents": hits("Rechnung A", "Rechnung B", "Rechnung C")})
    text = _tokens([e for e, _ in out])
    assert text == "Die Rechnung kostet 50 € und das war es.\n\nQuellen: Rechnung A, Rechnung B"
    side = out[-2][1] if out[-2][1] else out[-1][1]
    assert any(s.get("final_text") == text for _, s in out)
    types = {json.loads(e[6:])["type"] for e, _ in out if e.startswith("data: {")}
    assert types <= {"token", "tool_start", "tool_end", "vision_results", "done", "thinking", "thinking_start",
                     "wiki_pages", "conversation_end"}


def test_fallback_to_three_strongest_hits(monkeypatch):
    """AK-11"""
    out, _ = run(monkeypatch, "Was kostet die Rechnung?",
                 [_tool_call_round("search_documents", {"query": "Rechnung"}), _text_round("Es waren 50 €.")],
                 {"search_documents": hits("A", "B", "C", "D", "E")})
    assert _tokens([e for e, _ in out]) == "Es waren 50 €.\n\nQuellen: A, B, C"


def test_voice_has_no_markers_and_no_sources(monkeypatch):
    """AK-13"""
    out, _ = run(monkeypatch, "Was kostet die Rechnung?",
                 [_tool_call_round("search_documents", {"query": "Rechnung"}), _text_round("Es waren 50 € [S1].")],
                 {"search_documents": hits("A")}, strip_links=True)
    assert _tokens([e for e, _ in out]) == "Es waren 50 €."


def test_english_label_wiki_link_and_dedupe(monkeypatch):
    """EC-5, EC-7, AK-10"""
    wiki = {"kind": "wiki", "results": [{"id": "heizung", "title": "Heizung", "type": "topic"}], "total": 1}
    doc = {"kind": "document", "results": [{"source_id": "doc000000001", "title": "Heizung", "kind": "document"}]}
    out, _ = run(monkeypatch, "What did the heating invoice cost?",
                 [_tool_call_round("wiki_search", {"query": "heating"}),
                  _tool_call_round("search_documents", {"query": "heating"}), _text_round("It cost 5 [S1] [S2].")],
                 {"wiki_search": wiki, "search_documents": doc}, lang="en")
    assert _tokens([e for e, _ in out]) == "It cost 5.\n\nSources: [Heizung](/wiki/heizung)"


def test_every_hit_carries_a_reference_for_the_llm(monkeypatch):
    """AK-8"""
    run(monkeypatch, "Was kostet die Rechnung?",
        [_tool_call_round("search_documents", {"query": "Rechnung"}), _text_round("ok")],
        {"search_documents": hits("A", "B")})
    tool_msg = next(m for m in _FakeLLMClient.payloads[1]["messages"] if m["role"] == "tool")
    refs = [r["ref"] for r in json.loads(tool_msg["content"])["results"]]
    assert refs == ["S1", "S2"]


def test_evidence_of_a_sum_gets_references(monkeypatch):
    """AK-9"""
    summary = {"kind": "invoice", "mode": "summary", "totals": [{"currency": "EUR", "sum": "10", "count": 2}],
               "evidence": [{"source_id": "d1", "title": "Rechnung 1"}, {"source_id": "d2", "title": "Rechnung 2"}],
               "evidence_total": 2}
    out, _ = run(monkeypatch, "Wie viel habe ich für Strom bezahlt?",
                 [_tool_call_round("query_invoices", {"mode": "summary"}), _text_round("Es waren 10 € [S2].")],
                 {"query_invoices": summary})
    assert _tokens([e for e, _ in out]) == "Es waren 10 €.\n\nQuellen: Rechnung 2"


def test_user_terms_are_searched_additionally(monkeypatch):
    """AK-17: the fake LLM paraphrases 'Zählerausbau'; both result lists go to the LLM."""
    results = {"search_emails": [
        {"kind": "email", "results": [{"source_id": "m1", "title": "Gas Zähler Abrechnung"}]},
        {"kind": "email", "results": [{"source_id": "m2", "title": "Zählerausbau Termin"}]}]}
    out, calls = run(monkeypatch, "Gibt es eine Mail zum Zählerausbau?",
                     [_tool_call_round("search_emails", {"query": "Gas Zähler Abrechnung"}), _text_round("Ja [S2].")], results)
    assert calls == [("search_emails", {"query": "Gas Zähler Abrechnung"}), ("search_emails", {"query": "Zählerausbau"})]
    tool_msg = next(m for m in _FakeLLMClient.payloads[1]["messages"] if m["role"] == "tool")
    assert [r["source_id"] for r in json.loads(tool_msg["content"])["results"]] == ["m1", "m2"]
    assert _tokens([e for e, _ in out]).endswith("Quellen: Zählerausbau Termin")


def test_no_additional_search_when_the_llm_kept_the_terms(monkeypatch):
    _, calls = run(monkeypatch, "Gibt es eine Mail zum Zählerausbau?",
                   [_tool_call_round("search_emails", {"query": "Zählerausbau Mail"}), _text_round("Nein.")],
                   {"search_emails": {"kind": "email", "results": [{"source_id": "m1", "title": "Zählerausbau"}]}})
    assert calls == [("search_emails", {"query": "Zählerausbau Mail"})]


# PROJ-150 live test 2026-12-20: "Ja" to a preview forced an archive search (only archive tools in round 1)
@pytest.mark.parametrize("msg", ["Ja", "ja", "ok, mach das", "Ja, bitte"])
def test_bare_confirmation_needs_no_search(msg):
    assert not aq.needs_search(msg)


def test_yes_with_a_real_question_still_searches():
    assert aq.needs_search("Ja, und wie hoch war die letzte Stromrechnung?")


def test_appointment_from_a_mail_searches_first_then_creates(monkeypatch):
    """Live 2026-12-22: "Termin" forced calendar_create_event in round 1 and the date was invented."""
    from app import calendar_tools
    msg = ("In den Mails ist eine Auftragsbestätigung von Köhler. Trage den darin enthaltenen Termin in "
           "meinen Kalender ein.")
    ct = calendar_tools.CalendarTurn(enabled=True, session_id="s", turn=1, lang="de",
                                     force_tool=calendar_tools.force_decision(msg, None, archive_access=True))
    cal_calls = []

    async def fake_cal(name, args, client, turn):
        cal_calls.append((name, args))
        return {"status": "created", "event": {"title": "Köhler", "date": "2026-12-30", "all_day": False,
                                               "start_time": "09:00", "calendar": "Privat"}}
    monkeypatch.setattr(calendar_tools, "execute", fake_cal)
    out, calls = run(monkeypatch, msg,
                     [_tool_call_round("search_emails", {"query": "Köhler Auftragsbestätigung"}),
                      _tool_call_round("calendar_create_event", {"title": "Köhler", "date": "2026-12-30",
                                                                 "start_time": "09:00"})],
                     {"search_emails": {"kind": "email", "results": [
                         {"source_id": "m1", "title": "Auftragsbestätigung Köhler 30.12.2026 09:00"}]}},
                     calendar=ct)
    first, second = _FakeLLMClient.payloads
    assert first["messages"][-1]["content"] == streaming.SEARCH_ROUND_HINT
    assert all(m.get("content") != streaming.SEARCH_ROUND_HINT for m in second["messages"])
    assert first["tool_choice"] == "required" and "search_emails" in names(first)
    assert not any(n.startswith("calendar_") for n in names(first))
    assert "calendar_create_event" in names(second) and second.get("tool_choice") != "required"
    assert calls[0][0] == "search_emails"
    assert cal_calls == [("calendar_create_event", {"title": "Köhler", "date": "2026-12-30", "start_time": "09:00"})]
