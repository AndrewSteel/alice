"""PROJ-167: verbatim orders (AK-1..4), repeat orders (AK-5..9), speech orders without search duty (AK-15..17)."""
import pytest

from app import answer_quality as aq
from app import fixed_reply as fr


@pytest.mark.parametrize("message,expected", [
    ("Sage bitte wörtlich, ich gehe zu Dr. Müller.", "ich gehe zu Dr. Müller."),
    ("Sag wörtlich: „Das Essen ist fertig!“", "Das Essen ist fertig!"),
    ("Bitte sag wörtlich das Essen ist fertig", "das Essen ist fertig"),
    ("Alice, sprich mir nach: Guten Morgen", "Guten Morgen"),
    ("Sprich mir bitte nach - Hallo Welt.", "Hallo Welt."),
    ("Sprich nach \"Hallo\"", "Hallo"),
    ("Sag genau: Die Rechnung ist bezahlt.", "Die Rechnung ist bezahlt."),
    ("Repeat after me: good night", "good night"),
    ("Say exactly: Dinner is ready.", "Dinner is ready."),
    ("Say word for word, hello there", "hello there"),
    ("SAG WORTLICH Mach das Licht aus.", "Mach das Licht aus."),
])
def test_verbatim(message, expected):
    out = fr.classify(message, "alt", "de")
    assert out == fr.Fixed(fr.VERBATIM, expected)


@pytest.mark.parametrize("message", ["Sag wörtlich.", "Sprich mir nach", "Say exactly"])
def test_verbatim_without_text_is_free(message):
    assert fr.classify(message, "alt", "de") is None
    assert aq.needs_search(message) is False


@pytest.mark.parametrize("message", [
    "Wiederhole das", "Wiederhole bitte", "Wiederholen", "Kannst du das wiederholen?", "Noch mal bitte",
    "Nochmal", "Sag das noch mal", "Was hast du gesagt?", "Wie bitte?", "Repeat that", "Say that again",
    "Could you repeat that?", "What did you say?", "Pardon?", "Danke, wiederhole das bitte",
    "Entschuldigung, noch mal bitte!",
])
def test_repeat(message):
    assert fr.classify(message, "Es ist 20 Uhr.", "de") == fr.Fixed(fr.REPEAT, "Es ist 20 Uhr.")


@pytest.mark.parametrize("message", [
    "Was hast du vorhin über die Rechnung gesagt?", "Wiederhole die Einkaufsliste", "Versuch es noch mal",
    "Wie spät ist es?", "Danke",
])
def test_not_repeat(message):
    assert fr.classify(message, "Es ist 20 Uhr.", "de") is None


def test_repeat_empty_session():
    assert fr.classify("Wiederhole das", None, "de").kind == fr.REPEAT_EMPTY
    assert fr.classify("Repeat that", "  ", "en").text == fr.NOTHING_TO_REPEAT["en"]


def test_repeat_voice_drops_sources_and_links():
    said = "Die Rechnung kostete 20 Euro.\n\nQuellen: [Wiki](/wiki/a1), Rechnung"
    assert fr.classify("Noch mal", said, "de", voice=False).text == said
    assert fr.classify("Noch mal", said, "de", voice=True).text == "Die Rechnung kostete 20 Euro."


@pytest.mark.parametrize("message", [
    "Sag bitte Hallo zu Oma", "Sag mal was Nettes", "Sag Gute Nacht zu den Kindern", "Say hello to grandma",
])
def test_speech_order_no_search(message):
    assert aq.needs_search(message) is False


@pytest.mark.parametrize("message", [
    "Sag mir, was die Rechnung vom Fahrradhändler gekostet hat", "Sag mir, wann die Mail vom Verein kam",
    "Tell me what the insurance cost",
])
def test_question_in_order_form_keeps_search_duty(message):
    assert aq.needs_search(message) is True


def test_fixed_output_log_line_carries_kind_and_length():
    """AK-19: the formatted log line (not only the record) shows kind and length, never the text."""
    import json
    import logging
    from app import main
    rec = logging.LogRecord("alice-agent", logging.INFO, __file__, 1, "fixed output", None, None)
    rec.kind, rec.length = fr.VERBATIM, 23
    line = json.loads(main._JsonFormatter().format(rec))
    assert line["kind"] == fr.VERBATIM and line["length"] == 23
