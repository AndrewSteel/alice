"""Rules of the page model (AK-12, AK-17, AK-18, AK-58, AK-59, AK-60, AK-61)."""
import pytest

from app import pages as P

A, B, C = "a" * 12, "b" * 12, "c" * 12


def page():
    return P.Page("p-0123456789", "organization", "Stadtwerke Musterstadt GmbH", ["Stadtwerke Musterstadt"], [], "")


def add(text="Tarif 30 EUR", sources=(A,), **kw):
    return {"op": "add", "section": "Chronik", "text": text, "sources": list(sources), **kw}


def apply(pg, ops, source=A, parents=(), strict=True, known=()):
    return P.apply_page_ops(pg, ops, P.Context(source, list(parents), strict), set(known), {})


def test_render_parse_roundtrip_all_states():
    pg = page()
    apply(pg, [add(f"Aussage {s}", state=s) for s in P.STATES])
    text = pg.render()
    assert text.startswith("---\ntype: organization\nid: p-0123456789\n")
    assert f"sources:\n- {A}" in text
    back = P.parse(text, "wiki/organizations/x.md")
    assert [(s.text, s.state, s.sources) for s in back.statements()] == [(s.text, s.state, s.sources) for s in pg.statements()]
    assert back.render() == text
    assert "**Veraltet:** Aussage outdated" in text and "<!-- s=" in text and "[Quelle](src:" + A + ")" in text


def test_statement_without_source_rejected():  # AK-17
    with pytest.raises(P.Rejected, match="ohne Quellenlink"):
        apply(page(), [{"op": "add", "section": "x", "text": "t", "sources": []}])


def test_foreign_source_rejected_but_page_source_allowed():  # AK-17, AK-60
    pg = page()
    apply(pg, [add(sources=[B])], source=B)
    with pytest.raises(P.Rejected, match="nicht erlaubte Quelle"):
        apply(pg, [add(sources=[C])], source=A)
    apply(pg, [add("Synthese", sources=[A, B], state="synthesis")], source=A)  # B is on the page already
    apply(pg, [add("Elternmail", sources=[C])], source=A, parents=[C])


def test_cannot_remove_foreign_statement():  # AK-61
    pg = page()
    apply(pg, [add(sources=[A])], source=A)
    sid = next(pg.statements()).id
    with pytest.raises(P.Rejected, match="nicht aus der verarbeiteten Quelle"):
        apply(pg, [{"op": "remove", "statement": sid}], source=B)
    with pytest.raises(P.Rejected, match="nur die Markierung"):
        apply(pg, [{"op": "mark", "statement": sid, "state": "hypothesis"}], source=B)
    apply(pg, [{"op": "mark", "statement": sid, "state": "outdated"}], source=B)
    assert next(pg.statements()).state == "outdated"


def test_remove_keeps_statement_with_other_sources():  # AK-28
    pg = page()
    apply(pg, [add(sources=[A, B])], source=A, parents=[B])
    sid = next(pg.statements()).id
    apply(pg, [{"op": "remove", "statement": sid}], source=A)
    assert [s.sources for s in pg.statements()] == [[B]]
    apply(pg, [{"op": "remove", "statement": sid}], source=B)
    assert list(pg.statements()) == []


def test_page_links_only_to_known_pages():  # AK-18
    pg = page()
    apply(pg, [add("Siehe [Konto](page:p-aaaaaaaaaa) und [Fremd](page:p-bbbbbbbbbb) und [x](src:" + A + ")")],
          known={"p-aaaaaaaaaa"})
    text = next(pg.statements()).text
    assert "[Konto](page:p-aaaaaaaaaa)" in text and "page:p-bbbbbbbbbb" not in text and "src:" not in text
    assert "Fremd" in text


def test_strip_source():  # AK-29
    pg = page()
    apply(pg, [add("nur A", sources=[A]), add("A und B", sources=[A, B])], source=A, parents=[B])
    changed = P.strip_source({pg.id: pg}, A)
    assert changed == [pg.id] and [s.text for s in pg.statements()] == ["A und B"]
    assert pg.sources == [B]


def test_invalid_frontmatter():  # AK-44
    for text in ["kein frontmatter", "---\n: : :\n---\n", "---\ntype: person\n---\n",
                 "---\ntype: person\nid: p-0123456789\ntitle: x\nsources: [kaputt]\n---\n"]:
        with pytest.raises(P.PageInvalid):
            P.parse(text)


def test_index_pages():
    pg = page()
    path, text = P.render_index("organization", [pg], "de")
    assert path == "wiki/organizations/index.md" and f"[{pg.title}](page:{pg.id})" in text
    path, text = P.render_index("start", [], "de")
    assert path == "wiki/index.md" and "page:idx-security" in text
