import json

import pytest

from app.catalog import (Answer, CatalogError, REASON_CORE_MISSING, REASON_SOURCE_MISSING, load_catalog, normalize,
                         parse_catalog, score)


def q(**over):
    base = {"id": "x1", "category": "dokument", "question": "Frage?", "core": ["123,45"], "sources": ["Rechnung A"]}
    base.update(over)
    return base


def parse_one(**over):
    return parse_catalog({"questions": [q(**over)]})[0]


def test_example_catalog_loads_with_all_categories(example_catalog_path):
    questions = load_catalog(example_catalog_path)
    assert {x.category for x in questions} == {"dokument", "mehrschrittig", "mail", "wiki"}


@pytest.mark.parametrize("over,fragment", [
    ({"core": None}, "'core"),
    ({"core": []}, "'core"),
    ({"sources": None}, "'sources"),
    ({"sources": []}, "'sources"),
    ({"category": "bilder"}, "unbekannte Kategorie"),
    ({"category": None}, "unbekannte Kategorie"),
    ({"question": ""}, "'question'"),
    ({"core": [123]}, "ungültigen Eintrag"),
])
def test_invalid_question_names_the_question(over, fragment):
    with pytest.raises(CatalogError) as e:
        parse_one(**over)
    assert "'x1'" in str(e.value) and fragment in str(e.value)


def test_duplicate_id_and_missing_id():
    with pytest.raises(CatalogError, match="mehrfach"):
        parse_catalog({"questions": [q(), q()]})
    bad = q()
    del bad["id"]
    with pytest.raises(CatalogError, match="Nr. 1"):
        parse_catalog({"questions": [bad]})


def test_unreadable_files(tmp_path):
    with pytest.raises(CatalogError, match="nicht gefunden"):
        load_catalog(str(tmp_path / "nope.json"))
    f = tmp_path / "bad.json"
    f.write_text("{not json")
    with pytest.raises(CatalogError, match="nicht lesbar"):
        load_catalog(str(f))


def test_core_and_source_correct():
    v = score(parse_one(), Answer("Die Rechnung A betraegt 123,45 EUR."))
    assert v.correct


def test_source_missing_when_only_core_present():  # AK-5
    v = score(parse_one(), Answer("Der Betrag ist 123,45 EUR."))
    assert (v.correct, v.reason) == (False, REASON_SOURCE_MISSING)


def test_core_missing_when_only_source_present():  # AK-5
    v = score(parse_one(), Answer("Laut Rechnung A ist es guenstig."))
    assert (v.correct, v.reason) == (False, REASON_CORE_MISSING)


def test_source_may_come_from_the_delivered_source_list():
    v = score(parse_one(), Answer("123,45 EUR", sources=["doc1", "Rechnung A"]))
    assert v.correct


def test_alternatives_and_all_items_required():
    one = parse_one(core=[["drei Monate", "3 Monate"], "Monatsende"])
    assert score(one, Answer("3 Monate zum Monatsende, Rechnung A")).correct
    assert not score(one, Answer("3 Monate, Rechnung A")).correct


def test_number_formats_match():
    assert normalize("1.234,50 EUR") == normalize("1234.50 eur")
    one = parse_one(core=["1.250,00"])
    assert score(one, Answer("Betrag: 1250.00 EUR (Rechnung A)")).correct
