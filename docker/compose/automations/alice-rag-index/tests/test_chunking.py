"""Chunking (AK-10–14, EC-3, EC-5): sizes, page boundaries, overlap, lossless, hard split, rests."""
import random
import re

from app.chunking import chunk_text, spans, split_pages

SIZE, OVERLAP, MIN = 500, 50, 80


def sentences(n, seed=1, prefix="Satz"):
    rnd = random.Random(seed)
    words = "Vertrag Kündigung Frist Zahlung Rechnung Monat Betrag Konto Laufzeit Vereinbarung".split()
    return " ".join(f"{prefix} {i}: " + " ".join(rnd.choice(words) for _ in range(rnd.randint(4, 14))) + "."
                    for i in range(n))


def doc(pages):
    return "\n\n".join(f"## Seite {i + 1}\n\n{p}" for i, p in enumerate(pages)) + "\n"


def covered(text, sp):
    """Every non-space character of `text` lies in at least one span and spans follow each other."""
    mask = [False] * len(text)
    for a, b in sp:
        for i in range(a, b):
            mask[i] = True
    return all(m or c.isspace() for c, m in zip(text, mask))


def test_twelve_pages_size_page_and_boundaries():  # AK-10
    pages = [sentences(25, seed=i, prefix=f"S{i + 1}") for i in range(12)]
    pieces = chunk_text(doc(pages), SIZE, OVERLAP, MIN)
    assert {p.page.value for p in pieces} == {str(i) for i in range(1, 13)}
    for p in pieces:
        assert len(p.text) <= SIZE + MIN, len(p.text)
        assert p.page.type == "Seite" and p.page.number == int(p.page.value)
        # never crosses a page: every sentence label in the chunk belongs to its page
        labels = set(re.findall(r"S(\d+) \d+:", p.text))
        assert labels <= {p.page.value}, (labels, p.page.value)
        assert "## Seite" not in p.text


def test_lossless_and_overlap():  # AK-11, AK-13
    text = sentences(60)
    sp = spans(text, SIZE, OVERLAP, MIN)
    assert covered(text, sp)
    for (a1, b1), (a2, b2) in zip(sp, sp[1:]):
        assert a2 < b1, "consecutive chunks of a page overlap"
        assert 0 < b1 - a2 <= OVERLAP
        assert a2 > a1
    # reassembled without overlaps = the whole text (up to white space at the edges)
    rebuilt = text[sp[0][0]:sp[0][1]] + "".join(text[b_prev:b] for (_, b_prev), (_, b) in zip(sp, sp[1:]))
    assert rebuilt.split() == text.split()


def test_pages_do_not_overlap():  # AK-13
    pieces = chunk_text(doc([sentences(3, 1, "A"), sentences(3, 2, "B")]), SIZE, OVERLAP, MIN)
    assert [p.page.value for p in pieces] == ["1", "2"]
    assert "B" not in re.findall(r"([AB]) \d+:", pieces[0].text)


def test_hard_split_no_endless_loop():  # AK-12
    text = "x" * 1200
    pieces = chunk_text(text, SIZE, OVERLAP, MIN)
    assert [len(p.text) for p in pieces] == [500, 500, 300]
    assert covered(text, spans(text, SIZE, OVERLAP, MIN))
    assert all(p.page.type is None for p in pieces)
    assert len(chunk_text("y" * 100000, 50, 25, 0)) < 100000  # always moves forward


def test_without_page_markers():  # AK-14
    pieces = chunk_text(sentences(30), SIZE, OVERLAP, MIN)
    assert len(pieces) > 2 and all(p.page.type is None and p.page.value is None for p in pieces)


def test_natural_boundaries():
    para = "Erster Absatz mit Text. " * 12
    text = para.strip() + "\n\n" + para.strip()
    first = chunk_text(text, SIZE, OVERLAP, MIN)[0].text
    assert first == para.strip()  # cut at the paragraph, not inside it
    lines = "\n".join(f"Zeile {i} ohne Punkt" for i in range(60))
    assert all(p.text.startswith("Zeile") or p.text[0].isdigit() or p.text.startswith("ohne")
               or p.text.startswith("Punkt") for p in chunk_text(lines, SIZE, OVERLAP, MIN))
    assert chunk_text(lines, SIZE, 0, MIN)[0].text.endswith("Punkt")


def test_short_rest_goes_to_previous_chunk():
    text = sentences(1) * 0 + ("Wort " * 99).strip() + " Ende."  # ~500 chars
    text = ("a" * 9 + " ") * 49 + "b" * 9 + " Rest."  # 500 + 6
    pieces = chunk_text(text, SIZE, OVERLAP, MIN)
    assert len(pieces) == 1 and pieces[0].text.endswith("Rest.")


def test_control_characters_and_empty():  # EC-3
    assert chunk_text(" \n\t \x00\x07 \n", SIZE, OVERLAP, MIN) == []
    pieces = chunk_text("Te\x00xt\x1b mit \ud800Steuerzeichen", SIZE, OVERLAP, MIN)
    assert [p.text for p in pieces] == ["Text mit Steuerzeichen"]


def test_marker_only_at_line_start():  # EC-5
    text = 'Wie im Text "## Seite 3" zitiert.\n\n## Folie 2\n\nFolientext\n\n## Blatt Tabelle 1\n\n| a | b |\n'
    pages = split_pages(text)
    assert [(p.type, p.value) for p in pages] == [(None, None), ("Folie", "2"), ("Blatt", "Tabelle 1")]
    assert pages[0].text.strip() == 'Wie im Text "## Seite 3" zitiert.'
    assert pages[1].number == 2 and pages[2].number is None
