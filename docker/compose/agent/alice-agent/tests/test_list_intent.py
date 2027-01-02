"""PROJ-188: list or archive? Rule-based, no LLM (AK-1 ... AK-11, AK-16)."""
import os
import time

import pytest

os.environ.setdefault("LISTS_URL", "http://alice-lists")

from app import answer_quality, list_intent, lists_tools  # noqa: E402

@pytest.fixture(autouse=True)
def _lists_url(monkeypatch):
    monkeypatch.setattr(lists_tools, "LISTS_URL", "http://alice-lists")


NAMES = ["Einkaufsliste", "Aufgaben", "Baumarktliste", "Packliste"]


def target(message, names=NAMES, **kw):
    kind = lists_tools.classify(message)
    return list_intent.decide(message, names, old_kind=kind, **kw).target


LISTS = [
    "Liste meine Aufgaben auf", "List my tasks", "Was steht auf der Einkaufsliste?", "Welche Listen habe ich?",
    "Was ist diese Woche fällig?", "Ist die Aufgabe Rechnung bezahlen erledigt?",
    "Steht die Steuererklärung auf meiner Liste?", "Setz Rechnung bezahlen auf die Aufgabenliste",
    "Hak Versicherung kündigen ab", "Rechnung bezahlen, spätestens Freitag", "Setz Milch auf die Einkaufsliste",
    "Setz Zelt auf die Campingliste", "Was steht auf der Baumarktliste?", "Was steht auf der Packliste?",
    "Welche Aufgaben habe ich?", "Zeig mir meine Aufgaben", "Welche Aufgaben sind überfällig?",
    "Was steht auf meiner Einkaufsliste?", "What is on my shopping list?", "What tasks are due today?",
    "Which lists do I have?", "Add milk to the shopping list", "Is the task pay the invoice done?",
    "Welche Aufgaben hat der Vermieter laut Vertrag?", "Liste alle Aufgaben auf", "Streich Milch von der Einkaufsliste",
    "Was ist überfällig?", "Show my shopping list",
]
ARCHIVE = [
    "Liste alle Rechnungen von 2025 auf", "Liste mir alle Kontobuchungen vom Mai auf", "List all invoices from 2025",
    "Wann ist die Stromrechnung fällig?", "Welche Frist steht im Mietvertrag?", "When is the invoice due?",
    "Zeig mir die Preisliste vom Lieferanten", "Gibt es eine Preisliste im Archiv?", "Gibt es eine Teilnehmerliste im Archiv?",
    "Kannst du mir alle Rechnungen auflisten?", "Liste alle Mails von der Versicherung auf", "Wann ist die Steuererklärung fällig?",
    "Welche Kündigungsfrist hat mein Vertrag?", "Bis wann muss die Rechnung bezahlt sein, spätestens?",
    "Hast du im Dokument eine Frist gefunden?", "Was steht im Vertrag zur Frist?", "List all contracts",
    "What is the deadline in the contract?", "Was steht in der Mail zur Lieferfrist?", "Zeig mir die Teilnehmerliste",
    "Show me the price list from the supplier", "Gibt es eine Rechnung mit Frist im Juni?", "Liste meine Versicherungen auf",
    "Liste alle Belege von 2024 auf", "Wann war die letzte Abbuchung fällig?", "Welche Preisliste liegt im Wiki?",
]
OTHER = [
    "Liste alle Lampen im Wohnzimmer auf", "Wie wird das Wetter morgen?", "Mach das Licht an", "Hallo",
    "Wie spät ist es?", "Was ist die Hauptstadt von Frankreich?", "Schalte die Heizung aus", "Tell me a joke",
    "Was hast du heute vor?", "Stell einen Timer auf 5 Minuten", "Liste die Lampen auf",
]


@pytest.mark.parametrize("text", LISTS)
def test_lists(text):
    assert target(text) in ("lists", None) and lists_kind(text) in ("lists", "agenda", "lists_soft")


def lists_kind(text):
    t = target(text)
    return "lists" if t == "lists" else lists_tools.classify(text)


@pytest.mark.parametrize("text", ARCHIVE)
def test_archive(text):
    assert target(text) == "archive"


@pytest.mark.parametrize("text", OTHER)
def test_other(text):
    assert target(text) is None
    assert lists_tools.classify(text) in (None, "calendar")


def test_list_count():
    assert len(LISTS) >= 25 and len(ARCHIVE) >= 25 and len(OTHER) >= 10


def test_verb_is_not_a_trigger():
    assert lists_tools.classify("Liste alle Rechnungen von 2025 auf") is None
    assert lists_tools.classify("List all invoices from 2025") is None
    assert lists_tools.classify("Liste alle Lampen im Wohnzimmer auf") is None    # EC-5: as without "Liste"
    assert lists_tools.classify("Liste meine Aufgaben auf") == "lists"
    assert lists_tools.classify("Was steht auf der Einkaufsliste?") == "lists"


def test_own_list_wins_over_archive_word_but_place_wins_over_own_list():    # AK-5, AK-6
    assert target("Zeig mir die Preisliste vom Lieferanten", names=["Einkaufsliste"]) == "archive"
    assert target("Was steht auf der Preisliste?", names=["Preisliste"]) == "lists"
    assert target("Was steht auf der Preisliste?", names=["Einkaufsliste"]) == "archive"
    assert target("Gibt es eine Preisliste im Archiv?", names=["Preisliste"]) == "archive"


def test_private_list_of_another_user_is_not_visible():    # AK-7: the service hands over only visible names
    assert target("Zeig mir die Preisliste", names=["Einkaufsliste"]) == "archive"


def test_lists_service_down():    # EC-1
    intent = list_intent.decide("Zeig mir die Preisliste", None, old_kind="lists")
    assert intent.target == "archive" and intent.lists_down


def test_weak_trigger_only_with_archive_word():    # AK-12
    assert list_intent.decide("Wann ist die Steuererklärung fällig?", NAMES, old_kind="lists").weak
    assert not list_intent.decide("Zeig mir die Preisliste", NAMES, old_kind="lists").weak
    assert not list_intent.decide("Liste alle Rechnungen von 2025 auf", NAMES, old_kind=None).weak


def test_no_archive_access_keeps_old_behaviour():    # AK-16
    assert list_intent.decide("Wann ist die Rechnung fällig?", NAMES, old_kind="lists", archive_access=False).target is None


def test_open_question_goes_to_lists():
    assert list_intent.decide("Rechnung", NAMES, old_kind="lists", open_question=True).target is None


def test_archive_question_forces_search_and_image_request():    # AK-1, AK-3
    assert answer_quality.needs_search("Liste mir alle Kontobuchungen vom Mai auf")
    assert answer_quality.needs_search("List all invoices from 2025")
    assert answer_quality.image_request("Liste alle Bilder aus Shanghai auf") == "image"


def test_detection_is_fast():
    start = time.perf_counter()
    for _ in range(200):
        target("Wann ist die Stromrechnung fällig?")
    assert time.perf_counter() - start < 1.0
