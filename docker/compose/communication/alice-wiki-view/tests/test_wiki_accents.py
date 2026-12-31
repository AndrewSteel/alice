"""PROJ-185 AK-10..13: the wiki search follows the spelling rule; snippets show the original spelling."""
import json
from pathlib import Path

import pytest

from app import wiki as W
from tests.conftest import page

CASES = json.loads((Path(__file__).resolve().parents[5] / "tests" / "fold_cases.json").read_text())


def snap(*pages):
    s = W.Snapshot.__new__(W.Snapshot)
    s.entries = {}
    for i, (title, body, aliases) in enumerate(pages):
        pid = f"p-{i:010d}"
        e = W.parse_entry(f"wiki/topics/t-{pid[2:]}.md", f"b{i}", page("topic", pid, title, body, aliases))
        s.entries[e.path] = e
    return s


def ids(s, q):
    return [e.title for e, _, _ in s.ranked(q)[0]]


def test_title_alias_and_text_in_both_spellings():
    s = snap(("Urlaub in Mogán", "Schöner Strand.", []), ("Reise", "x", ["Mogán-Trip"]), ("Notiz", "Wir waren in Mogán.", []),
             ("Andere", "Nichts.", []))
    assert sorted(ids(s, "Mogan")) == sorted(ids(s, "Mogán")) == ["Notiz", "Reise", "Urlaub in Mogán"]


def test_multi_word_search_any_spelling():
    s = snap(("Notiz", "Wir waren in Mogán am Strand.", []))
    assert ids(s, "strand mogan") == ["Notiz"] and ids(s, "Strand Mogán") == ["Notiz"]


@pytest.mark.parametrize("typed,stored", CASES["match"])
def test_shared_cases(typed, stored):
    s = snap((f"Seite {stored}", "Inhalt", []))
    assert ids(s, typed) == [f"Seite {stored}"]


@pytest.mark.parametrize("typed,stored", CASES["no_match"])
def test_shared_cases_no_match(typed, stored):
    s = snap((f"Seite {stored}", "Inhalt", []))
    assert ids(s, typed) == []


def test_typed_spelling_first_on_same_rank():
    s = snap(("Eine Seite", "Das war schon toll.", []), ("Zweite Seite", "Das war schön toll.", []))
    assert ids(s, "schön") == ["Zweite Seite", "Eine Seite"]
    assert ids(s, "schon") == ["Eine Seite", "Zweite Seite"]


def test_snippet_highlights_original_spelling():
    plain = "Wir waren in Mogán am Strand."
    sn = W.snippet(plain, "mogan")
    assert sn["text"][sn["start"]:sn["end"]] == "Mogán"
    sn = W.snippet("Herr Müller kam.", "mueller")
    assert sn["text"][sn["start"]:sn["end"]] == "Müller"
    sn = W.snippet("Die Straße ist lang.", "strasse")
    assert sn["text"][sn["start"]:sn["end"]] == "Straße"
    sn = W.snippet("Cafe\u0301 Central", "cafe")           # decomposed accent
    assert sn["text"][sn["start"]:sn["end"]] == "Cafe\u0301"


def test_hit_term_and_search_result_carry_original_text():
    s = snap(("Notiz", "Wir waren in Mogán.", []))
    r = W.Snapshot.search(s, "Mogan", 5)
    assert r["results"][0]["title"] == "Notiz"
    sn = r["results"][0]["snippet"]
    assert sn["text"][sn["start"]:sn["end"]] == "Mogán"
