"""PROJ-159: sentence splitting, markdown/emoji cleanup and symbol replacement."""
import pytest

from app.sentence_accumulator import SentenceAccumulator
from app.speech_text import prepare_speech


def split(text, chunk=None, **kw):
    acc = SentenceAccumulator(**kw)
    out = []
    if chunk:
        for i in range(0, len(text), chunk):
            out += acc.feed(text[i:i + chunk])
    else:
        out += acc.feed(text)
    rest = acc.flush()
    if rest:
        out.append(rest)
    return out


@pytest.mark.parametrize("chunk", [None, 1, 2, 3, 5])
@pytest.mark.parametrize("text,expected", [
    ("Die Mahnung vom 15.01.2015 war offen.", ["Die Mahnung vom 15.01.2015 war offen."]),  # AK-1
    ("Die 3. Mahnung kam am 1. März.", ["Die 3. Mahnung kam am 1. März."]),  # AK-2
    ("Das kostet 1.234,56 Euro bei 3.5 km und v2.1.", ["Das kostet 1.234,56 Euro bei 3.5 km und v2.1."]),  # AK-3
    ("Das waren 15 Euro. Danach kam die Miete.", ["Das waren 15 Euro.", "Danach kam die Miete."]),  # AK-4
    ("Das macht 2015. Dann geht es weiter.", ["Das macht 2015.", "Dann geht es weiter."]),  # AK-5
    ("Es war am 15.01.2015. Danach nichts.", ["Es war am 15.01.2015.", "Danach nichts."]),
    ("Siehe z. B. die Rechnung, d. h. die alte, ca. 5 Stück.", ["Siehe z. B. die Rechnung, d. h. die alte, ca. 5 Stück."]),
    ("Dr. Müller und Prof. Meier, Nr. 5, e.g. Mr. Smith.", ["Dr. Müller und Prof. Meier, Nr. 5, e.g. Mr. Smith."]),
    ("Das stimmt, usw. Dann weiter.", ["Das stimmt, usw.", "Dann weiter."]),  # AK-7
    ("Ja, bzw. nein. Gut!", ["Ja, bzw. nein.", "Gut!"]),
    ("Wirklich? Toll!\nZeile", ["Wirklich?", "Toll!", "Zeile"]),  # AK-9
    ("Datei rechnung_2024.pdf liegt bei. Ende.", ["Datei rechnung_2024.pdf liegt bei.", "Ende."]),
    ("IP 192.168.0.1 und 12.345.678 sind es.", ["IP 192.168.0.1 und 12.345.678 sind es."]),  # EC-9
])
def test_split(text, expected, chunk):
    assert split(text, chunk) == expected


def test_final_period_is_returned_by_flush():
    acc = SentenceAccumulator()
    assert acc.feed("Das ist ein Satz.") == []
    assert acc.flush() == "Das ist ein Satz."


def test_length_limit_splits_at_word_end():
    text = "wort " * 30
    out = split(text, max_chars=40)
    assert len(out) > 1
    assert all(len(s) <= 45 for s in out)
    assert " ".join(out).split() == text.split()


def test_code_fence_is_dropped_even_across_tokens():
    out = split("Vorher.\n```python\nx = 1.5\n```\nNachher.", chunk=3)
    assert out == ["Vorher.", "Nachher."]


def test_unclosed_code_fence_is_dropped():
    assert split("Hallo.\n```\ncode ohne ende") == ["Hallo."]


@pytest.mark.parametrize("text,expected", [
    ("**123,45 EUR**", "123 Euro 45"),
    ("*kursiv* und __fett__ und `code`", "kursiv und fett und code"),
    ("# Überschrift", "Überschrift"),
    ("- Miete bezahlt", "Miete bezahlt"),
    ("1. Miete bezahlt", "Miete bezahlt"),
    ("> Zitat hier", "Zitat hier"),
    ("[Rechnung](https://beispiel.invalid/x) liegt bei", "Rechnung liegt bei"),
    ("Siehe https://beispiel.invalid/a.pdf.", "Siehe ."),
    ("| Name | Betrag |", "Name, Betrag"),
    ("|---|---|", None),
    ("**Summe", "Summe"),
    ("3 * 4 ergibt 12", "3 * 4 ergibt 12"),
    ("Datei rechnung_2024.pdf", "Datei rechnung_2024.pdf"),
    ("Gern geschehen 😊", "Gern geschehen"),
    ("😊", None),
    ("👍🏽 🇩🇪 👨‍👩‍👧", None),
    ("***", None),
    ("Äpfel, Straße, café", "Äpfel, Straße, café"),
])
def test_cleanup(text, expected):
    assert prepare_speech(text, "de") == expected


@pytest.mark.parametrize("text,expected", [
    ("123,45 €", "123 Euro 45"), ("123,45€", "123 Euro 45"), ("€ 5", "5 Euro"),
    ("5 %", "5 Prozent"), ("21°C", "21 Grad Celsius"), ("50 km/h", "50 Kilometer pro Stunde"),
    ("3 km und 2 kg, 20 m², 5 kWh", "3 Kilometer und 2 Kilogramm, 20 Quadratmeter, 5 Kilowattstunden"),
    ("z. B. Dr. Müller", "zum Beispiel Doktor Müller"), ("z.B. so", "zum Beispiel so"),
    ("d. h. ja, u. a. Prof. X, usw. ca. 5 bzw. 6 ggf. Nr. 7", "das heißt ja, unter anderem Professor X, und so weiter circa 5 beziehungsweise 6 gegebenenfalls Nummer 7"),
    ("Km-Stand und km_h und %d", "Km-Stand und km_h und %d"),
    ("12 $", "12 Dollar"), ("Preis EUR", "Preis Euro"),
])
def test_german_table(text, expected):
    assert prepare_speech(text, "de") == expected


@pytest.mark.parametrize("text,expected", [
    ("5 € and $3 and 7%", "5 euros and 3 dollars and 7 percent"),
    ("e.g. this, i.e. that, etc. Mr. X, Dr. Y", "for example this, that is that, et cetera Mister X, Doctor Y"),
    ("50 km/h and 5 kWh", "50 kilometers per hour and 5 kilowatt hours"),
])
def test_english_table(text, expected):
    assert prepare_speech(text, "en") == expected


def test_other_language_gets_cleanup_but_no_table():
    assert prepare_speech("**5 €** z. B. 😊", "fr") == "5 € z. B."


def test_replacement_is_idempotent():
    once = prepare_speech("5 € und z. B. 3 km/h", "de")
    assert prepare_speech(once, "de") == once


# --- PROJ-166: money amounts in spoken order -------------------------------

@pytest.mark.parametrize("text,lang,expected", [
    ("183,20 €", "de", "183 Euro 20"),  # AK-1
    ("183,20€", "de", "183 Euro 20"),  # AK-2
    ("€ 183,20", "de", "183 Euro 20"),
    ("183,20 EUR", "de", "183 Euro 20"),
    ("183,20 Euro", "de", "183 Euro 20"),
    ("183,00 €", "de", "183 Euro"),  # AK-3
    ("1,00 €", "de", "1 Euro"),
    ("183,05 €", "de", "183 Euro 5"),  # AK-4
    ("0,50 €", "de", "50 Cent"),  # AK-5
    ("0,05 €", "de", "5 Cent"),
    ("0,00 €", "de", "0 Euro"),
    ("3,5 €", "de", "3 Euro 50"),  # AK-6
    ("3,5 Euro", "de", "3 Euro 50"),
    ("0,5 €", "de", "50 Cent"),
    ("3,0 €", "de", "3 Euro"),
    ("1.234,56 €", "de", "1.234 Euro 56"),  # AK-7
    ("1.234.567,89 €", "de", "1.234.567 Euro 89"),  # EC-6
    ("-5,50 €", "de", "-5 Euro 50"),  # AK-8
    ("\u22125,50 €", "de", "\u22125 Euro 50"),
    ("183.20 €", "de", "183 Euro 20"),  # AK-9
    ("3.5 €", "de", "3 Euro 50"),
    ("1.234 €", "de", "1.234 Euro"),
    ("Das macht 183,20 €.", "de", "Das macht 183 Euro 20."),  # AK-10
    ("(183,20 €)", "de", "(183 Euro 20)"),
    ("12,50 $", "de", "12 Dollar 50"),  # AK-11
    ("$12,50", "de", "12 Dollar 50"),
    ("12,50 Dollar", "de", "12 Dollar 50"),
    ("12,00 $", "de", "12 Dollar"),
    ("0,50 $", "de", "50 Cent"),
    ("$12.50", "en", "12 dollars 50"),  # AK-12
    ("€12.50", "en", "12 euros 50"),
    ("12.50 EUR", "en", "12 euros 50"),
    ("12.50 euros", "en", "12 euros 50"),
    ("$12.00", "en", "12 dollars"),  # AK-13
    ("$1.50", "en", "1 dollar 50"),
    ("$0.50", "en", "50 cents"),
    ("$0.01", "en", "1 cent"),
    ("$1,234.56", "en", "1,234 dollars 56"),
    ("$3.5", "en", "3 dollars 50"),
    ("12,50 €", "en", "12 euros 50"),  # AK-14
    ("0,3125 €", "de", "0,3125 Euro"),  # AK-15
    ("3,5 km", "de", "3,5 Kilometer"),
    ("12,50 Uhr", "de", "12,50 Uhr"),
    ("1,20 Mio. €", "de", "1,20 Mio. Euro"),
    ("183 €", "de", "183 Euro"),  # AK-16
    ("15 Euro", "de", "15 Euro"),
    ("183,20 €", "fr", "183,20 €"),  # AK-17
    ("Die Rechnung kostet 183,20 € statt 200,00 €", "de",
     "Die Rechnung kostet 183 Euro 20 statt 200 Euro"),  # AK-18
    ("Rechnung_183,20€.pdf", "de", "Rechnung_183,20 Euro.pdf"),  # AK-20
    ("183,20\u00a0€", "de", "183 Euro 20"),  # EC-2
    ("183,20\u202f€", "de", "183 Euro 20"),
    ("183,20 € brutto", "de", "183 Euro 20 brutto"),  # EC-3
    ("Der Zähler steht auf 183,20", "de", "Der Zähler steht auf 183,20"),  # EC-7
    ("0,32 €/kWh", "de", "0,32 Euro/Kilowattstunden"),  # EC-4: unchanged
])
def test_money_spoken_order(text, lang, expected):
    assert prepare_speech(text, lang) == expected


def test_money_token_boundaries_use_finished_sentence():  # AK-19
    acc = SentenceAccumulator()
    out = acc.feed("Das macht 183,2") + acc.feed("0 €.") + ([acc.flush()] if acc.flush else [])
    sentence = " ".join(s for s in out if s)
    assert prepare_speech(sentence, "de") == "Das macht 183 Euro 20."
