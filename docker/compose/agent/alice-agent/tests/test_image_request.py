"""PROJ-190: picture requests go straight to the image search."""
import asyncio
import json
import time

import pytest

from app import answer_quality as aq
from app import streaming
from tests.test_answer_quality import hits, names, run
from tests.test_streaming_calendar import _FakeLLMClient, _text_round, _tool_call_round

CLEAR = [
    "Zeige mir 3 Bilder aus Shanghai", "Fotos vom Leuchtturm", "Bilder vom letzten Termin",
    "Fotos von der alten Heizung", "Zeig mir Fotos vom Urlaub in Italien", "Hast du Bilder von Oma?",
    "Wie viele Bilder haben wir aus Shanghai?", "Zeig mir die Urlaubsfotos von 2023", "Gibt es Aufnahmen vom Garten?",
    "Schnappschüsse vom Geburtstag bitte", "Show me photos from Paris", "Do we have pictures of the lighthouse?",
    "Show me 5 images from Tokyo", "Bilder aus Mogán", "Fotos von der Lampe im Flur", "Zeig mir das Foto vom Zaun",
    "Find pictures from last summer", "Bilder vom Hund", "Fotos vom Termin beim Zahnarzt", "Mehr Bilder aus Rom",
    "Show me all photos of the kids",
]
MIXED = [
    "Gibt es eine Mail mit Fotos vom Zaun?", "Zeig mir das Foto in der Rechnung", "Bilder im Dokument zur Heizung",
    "Fotos aus dem Vertrag", "Mail mit Bildern vom Hotel", "Is there an email with photos of the fence?",
    "Photos in the invoice from the plumber", "Wiki-Seite mit Bildern vom Garten", "Fotos im Anhang der Mail",
    "Welche Bilder gehören zur Versicherung?", "Document with pictures of the roof",
]
OTHER = [
    "Was hat die Rechnung vom Fahrradhändler gekostet?", "Mein Bildschirm flackert", "Wo ist der Bilderrahmen?",
    "Bildung in Deutschland", "Lohnt sich Fotovoltaik?", "Wer ist der Fotograf?", "Hallo", "Danke",
    "Mach das Licht im Büro an", "Setz Fotos ausdrucken auf die Einkaufsliste", "Schalte das Licht über dem Bild aus",
    "Wann ist mein nächster Termin?", "Stell einen Timer auf 10 Minuten", "Male mir ein Bild von einem Hund",
    "Erinner mich in 10 Minuten an die Fotos", "Trag Fotos abholen in den Kalender ein", "Rechne 12 * 7",
    "Turn off the lights", "Add photos to my shopping list", "What is the capital of France?", "Wie warm ist es im Bad?",
    "Was steht in meinem Wiki über Pilze?",
]


@pytest.mark.parametrize("text", CLEAR)
def test_clear_image_requests(text):
    assert aq.image_request(text) == "image", text


@pytest.mark.parametrize("text", MIXED)
def test_mixed_requests(text):
    assert aq.image_request(text) == "mixed", text


@pytest.mark.parametrize("text", OTHER)
def test_other_requests(text):
    assert aq.image_request(text) is None, text


def test_detection_is_fast():
    start = time.perf_counter()
    for text in CLEAR + MIXED + OTHER:
        aq.image_request(text)
    assert (time.perf_counter() - start) / len(CLEAR + MIXED + OTHER) < 0.3


def u(text):
    return {"role": "user", "content": text}


def a(text):
    return {"role": "assistant", "content": text}


def test_followups_chain():
    h = [u("Zeige mir 3 Bilder aus Shanghai"), a("...")]
    assert aq.image_request("Und aus Peking?", h) == "followup"
    assert aq.image_request("Mehr davon", h) == "followup"
    h += [u("Und aus Peking?"), a("..."), u("Mehr davon"), a("...")]
    assert aq.image_request("Und aus Rom?", h) == "followup"


@pytest.mark.parametrize("text", ["Und die Rechnung vom Hotel?", "Danke", "Mach das Licht an",
                                  "Und wie war das mit dem Wetter im Sommer in Peking damals so genau?"])
def test_followup_rules_do_not_apply_to_other_topics(text):
    assert aq.image_request(text, [u("Zeige mir 3 Bilder aus Shanghai"), a("...")]) is None


@pytest.mark.parametrize("text", ["Und 3 aus Peking.", "Und drei aus Peking", "3 aus Peking", "Und noch 3 aus Peking",
                                  "Noch fünf aus Peking", "Und 3 weitere aus Peking", "And 3 from Beijing",
                                  "And three more from Beijing"])
def test_followup_with_a_count(text):
    assert aq.image_request(text, [u("Zeige mir 3 Bilder aus Hongkong."), a("...")]) == "followup"
    assert aq.image_request(text, []) is None


@pytest.mark.parametrize("text", ["Und 3 Eier auf die Einkaufsliste", "Und 3 Rechnungen aus Peking",
                                  "Und 3 Grad mehr", "3 Eier", "Was sind 3 aus 49?"])
def test_count_without_followup_shape_is_no_followup(text):
    assert aq.image_request(text, [u("Zeige mir 3 Bilder aus Hongkong."), a("...")]) is None


@pytest.mark.parametrize("text", ["Wie wird das Wetter?", "Wie spaet ist es?", "Wer ist der Bundeskanzler?"])
def test_other_topic_question_is_no_followup(text):
    assert aq.image_request(text, [u("Zeige mir 3 Bilder aus Shanghai"), a("...")]) is None


def test_weather_in_between_breaks_chain():
    h = [u("Zeige mir 3 Bilder aus Shanghai"), a("x"), u("Wie wird das Wetter?"), a("y")]
    assert aq.image_request("Und aus Peking?", h) is None


def test_more_english_followups():
    h = [u("Show me pictures from Shanghai"), a("x")]
    assert aq.image_request("And from Beijing?", h) == "followup"
    assert aq.image_request("More", h) == "followup"
    assert aq.image_request("Noch mehr", h) == "followup"


def test_topic_change_or_new_conversation_breaks_followup():
    assert aq.image_request("Und aus Peking?", []) is None
    assert aq.image_request("Und aus Peking?", [u("Zeige mir Bilder aus Shanghai"), a("x"),
                                                u("Was kostet die Rechnung?"), a("y")]) is None
    assert aq.image_request("Und aus Peking?", [u("Gibt es eine Mail mit Fotos?"), a("x")]) is None
    assert aq.image_request("Und aus Peking?", [{"role": "user", "content": None}]) is None


# ---------------------------------------------------------------------------
# streaming
# ---------------------------------------------------------------------------
def img(n=2, **extra):
    return {"kind": "image", "results": [{"source_id": f"img{i:09d}", "title": f"B{i}"} for i in range(n)],
            "count": n, **extra}


def call_image(**args):
    return _tool_call_round("search_images", args)


def test_clear_request_offers_only_image_search_and_stops_after_hits(monkeypatch):
    out, calls = run(monkeypatch, "Zeige mir 3 Bilder aus Shanghai",
                     [call_image(location="Shanghai", limit=3), _text_round("Hier sind sie.")],
                     {"search_images": img()})
    first = _FakeLLMClient.payloads[0]
    assert names(first) == ["search_images"] and first["tool_choice"] == "required"
    assert [c[0] for c in calls] == ["search_images"]
    assert "tool_choice" not in _FakeLLMClient.payloads[1] or _FakeLLMClient.payloads[1]["tool_choice"] != "required"


def test_leuchtturm_is_forced_to_image_search(monkeypatch):
    run(monkeypatch, "Fotos vom Leuchtturm", [call_image(query="Leuchtturm"), _text_round("ok")],
        {"search_images": img()})
    assert names(_FakeLLMClient.payloads[0]) == ["search_images"]


def test_mixed_offers_all_searches_and_continues_after_image_only_hits(monkeypatch):
    out, calls = run(monkeypatch, "Gibt es eine Mail mit Fotos vom Zaun?",
                     [call_image(query="Zaun"), _tool_call_round("search_emails", {"query": "Zaun"}),
                      _text_round("ok")],
                     {"search_images": img(), "search_emails": hits("Mail", kind="email")})
    first = _FakeLLMClient.payloads[0]
    assert {"search_images", "search_emails", "search_documents", "wiki_search"} <= set(names(first))
    assert first["tool_choice"] == "required"
    second = _FakeLLMClient.payloads[1]
    assert second["tool_choice"] == "required" and "search_images" not in names(second)
    assert "search_emails" in names(second)


def test_followup_offers_all_and_stops_after_image_hits(monkeypatch):
    history = [u("Zeige mir 3 Bilder aus Shanghai"), a("...")]
    out, calls = _run_with_history(monkeypatch, "Und aus Peking?", history,
                                   [call_image(location="Peking"), _text_round("ok")], {"search_images": img()})
    first = _FakeLLMClient.payloads[0]
    assert first["tool_choice"] == "required" and {"search_images", "search_documents"} <= set(names(first))
    assert len(calls) == 1
    assert _FakeLLMClient.payloads[1].get("tool_choice") != "required"


def _run_with_history(monkeypatch, message, history, rounds, results, **kw):
    from app import streaming as st
    import tests.test_answer_quality as tq
    orig = st.stream_chat

    def with_history(**k):
        k["history"] = history
        return orig(**k)
    monkeypatch.setattr(st, "stream_chat", with_history)
    return tq.run(monkeypatch, message, rounds, results, **kw)


def test_followup_with_empty_image_search_forces_nothing_else(monkeypatch):
    out, calls = _run_with_history(monkeypatch, "Und aus Peking?", [u("Bilder aus Shanghai"), a("x")],
                                   [call_image(query="Peking"), _text_round("Keine Bilder.")],
                                   {"search_images": {"kind": "image", "results": [], "count": 0}})
    assert [c[0] for c in calls] == ["search_images"]
    assert _FakeLLMClient.payloads[1].get("tool_choice") != "required"
    tool_msg = [m for m in _FakeLLMClient.payloads[1]["messages"] if m.get("role") == "tool"][0]["content"]
    assert "No matching images" in tool_msg


def test_location_without_hits_retries_once_with_location_as_text(monkeypatch):
    results = {"search_images": [{"kind": "image", "results": [], "count": 0}, img(1)]}
    out, calls = run(monkeypatch, "Zeige mir Bilder vom Eiffelturm",
                     [call_image(location="Eiffelturm", query="Strand", date_from="2020-01-01", sort_mode="newest",
                                 limit=4), _text_round("ok")], results)
    assert len(calls) == 2
    assert calls[1][1] == {"date_from": "2020-01-01", "sort_mode": "newest", "limit": 4, "query": "Eiffelturm Strand"}
    tool_msg = [m for m in _FakeLLMClient.payloads[1]["messages"] if m.get("role") == "tool"][0]["content"]
    assert "image_description_not_location" in tool_msg
    assert len([e for e, _ in out if '"tool_start"' in e]) == 1


def test_second_try_also_empty_gives_plain_note_and_no_further_search(monkeypatch):
    empty = {"kind": "image", "results": [], "count": 0}
    out, calls = run(monkeypatch, "Zeige mir Bilder vom Eiffelturm",
                     [call_image(location="Eiffelturm"), _text_round("Keine.")], {"search_images": [empty, empty]})
    assert [c[0] for c in calls] == ["search_images", "search_images"]
    assert _FakeLLMClient.payloads[1].get("tool_choice") != "required"


def test_image_search_error_is_unavailable_not_nothing_found(monkeypatch):
    out, calls = run(monkeypatch, "Zeige mir Bilder aus Rom", [call_image(location="Rom"), _text_round("x")],
                     {"search_images": {"error": "timeout"}})
    assert len(calls) == 1
    tool_msg = [m for m in _FakeLLMClient.payloads[1]["messages"] if m.get("role") == "tool"][0]["content"]
    assert "not available" in tool_msg and _FakeLLMClient.payloads[1].get("tool_choice") != "required"


def test_count_question_passes_total(monkeypatch):
    run(monkeypatch, "Wie viele Bilder haben wir aus Shanghai?",
        [call_image(location="Shanghai", limit=1), _text_round("42")], {"search_images": img(1, total=42)})
    tool_msg = [m for m in _FakeLLMClient.payloads[1]["messages"] if m.get("role") == "tool"][0]["content"]
    assert '"total": 42' in tool_msg


def test_guest_and_order_are_unchanged(monkeypatch):
    run(monkeypatch, "Zeige mir Bilder aus Rom", [_text_round("Kein Zugriff.")], {}, archive_access=False)
    assert "tool_choice" not in _FakeLLMClient.payloads[0]
    run(monkeypatch, "Schalte das Licht über dem Bild aus", [_text_round("ok")], {})
    assert "tool_choice" not in _FakeLLMClient.payloads[0]
