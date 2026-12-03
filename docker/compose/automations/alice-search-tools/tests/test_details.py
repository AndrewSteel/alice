"""AK-24..31, AK-45, AK-47, EC-2, EC-4, EC-5, EC-12: get_source_details."""
from datetime import date

import pytest


def pages(n, size=100):
    return "\n\n".join(f"## Seite {i}\n\n" + (f"Inhalt von Seite {i}. " * size).strip() for i in range(1, n + 1))


def put(registry, sid, kind, fm, content, **entry):
    registry.entries[sid] = {"id": sid, "kind": kind, "deleted": False, "title": fm.get("title"), **entry}
    registry.docs[sid] = {"id": sid, "frontmatter": fm, "content": content}


async def test_invoice_details_with_items_pages_and_text(app, data, registry, user):
    """AK-24"""
    await data.invoice("inv000000001", "R-77", date(2024, 3, 1), 119, [("Druckerpatronen", 80), ("Papier", 39)])
    put(registry, "inv000000001", "document", {"title": "Rechnung R-77", "summary": "Bürobedarf", "type": "Invoice",
                                                 "locations": [{"path": "/nas/r77.pdf"}], "fields": {"sender": "Büro AG"}},
        "## Seite 1\n\nRechnung für Druckerpatronen\n\n## Seite 2\n\nSumme 119 EUR")
    r = await app.call("get_source_details", user, {"source_id": "inv000000001"})
    assert (r["kind"], r["title"], r["summary"]) == ("document", "Rechnung R-77", "Bürobedarf")
    assert r["locations"] == [{"path": "/nas/r77.pdf"}] and r["pages"] == ["1", "2"]
    inv = r["structured"]["invoice"]
    assert inv["amount_gross"] == "119" and [i["description"] for i in inv["line_items"]] == ["Druckerpatronen", "Papier"]
    assert "Druckerpatronen" in r["text"] and "text_truncated" not in r


async def test_long_document_is_cut_at_a_boundary_and_reports_pages(app, data, registry, user):
    """AK-25"""
    await data.doc("doc000000001")
    put(registry, "doc000000001", "document", {"title": "Dick"}, pages(40, 120))
    r = await app.call("get_source_details", user, {"source_id": "doc000000001"})
    assert len(r["text"]) <= 8000 and r["text_truncated"] is True and r["max_chars"] == 8000
    assert r["text"].endswith(".")  # ends at a paragraph/line boundary, not in the middle of a sentence
    assert r["pages"][-1] == "40" and "40" in r["pages_not_delivered"] and "1" not in r["pages_not_delivered"]
    assert "gekürzt" in r["note"]


async def test_continue_reading_with_offset(app, data, registry, user):
    """PROJ-131: a truncated text is read on with `offset`; the parts add up to the whole text."""
    await data.doc("doc000000001")
    put(registry, "doc000000001", "document", {"title": "Dick"}, pages(40, 120))
    first = await app.call("get_source_details", user, {"source_id": "doc000000001"})
    assert first["next_offset"] > 0 and first["text_total"] > first["next_offset"] and "text_offset" not in first
    text, r = first["text"], first
    for _ in range(20):
        if not r.get("text_truncated"):
            break
        r = await app.call("get_source_details", user, {"source_id": "doc000000001", "offset": r["next_offset"]})
        assert r["text_offset"] >= 0 and len(r["text"]) <= 8000
        text += "\n\n" + r["text"]
    assert not r.get("text_truncated") and "## Seite 40" in text and text.count("## Seite 1\n") == 1
    bad = await app.call("get_source_details", user, {"source_id": "doc000000001", "offset": "-3"})
    assert bad["error"] == "invalid_parameter"
    bad = await app.call("get_source_details", user, {"source_id": "doc000000001", "offset": "99999999"})
    assert bad["error"] == "invalid_parameter"


async def test_page_range(app, data, registry, user):
    """AK-26, EC-5, EC-4"""
    await data.doc("doc000000001")
    put(registry, "doc000000001", "document", {"title": "Dick"}, pages(40, 3))
    r = await app.call("get_source_details", user, {"source_id": "doc000000001", "pages": "7-9"})
    assert r["pages_delivered"] == ["7", "8", "9"] and "Seite 7" in r["text"] and "Seite 9" in r["text"]
    assert "Seite 6." not in r["text"] and "Seite 10." not in r["text"] and r["title"] == "Dick"
    r = await app.call("get_source_details", user, {"source_id": "doc000000001", "pages": 12})
    assert r["pages_delivered"] == ["12"]
    r = await app.call("get_source_details", user, {"source_id": "doc000000001", "pages": "50"})
    assert r["error"] == "invalid_parameter" and "Vorhandene Seiten" in r["message"] and "40" in r["message"]
    put(registry, "doc000000002", "document", {"title": "Flach"}, "Nur Text")
    r = await app.call("get_source_details", user, {"source_id": "doc000000002", "pages": "1"})
    assert r["error"] == "invalid_parameter" and "keine Seiten" in r["message"]
    r = await app.call("get_source_details", user, {"source_id": "doc000000002"})
    assert "pages" not in r and r["text"] == "Nur Text"


async def test_page_selection_is_also_limited(app, data, registry, user):
    await data.doc("doc000000001")
    put(registry, "doc000000001", "document", {"title": "Dick"}, pages(10, 200))
    r = await app.call("get_source_details", user, {"source_id": "doc000000001", "pages": "1-10"})
    assert len(r["text"]) <= 8000 and r["text_truncated"] is True


async def test_mail_details_without_imap(app, data, registry, user):
    """AK-27"""
    await data.source("mail00000001", "email", "Fotos")
    fm = {"title": "Fotos", "from": {"name": "Anna", "address": "anna@example.org"},
          "to": [{"name": "Bernd", "address": "bernd@example.org"}], "cc": [{"address": "cc@example.org"}],
          "date": "2024-05-03T10:00:00+00:00", "category": "important",
          "attachments": [{"filename": "a.pdf", "mime_type": "application/pdf", "id": "att000000001", "path": "x"},
                          {"filename": "b.jpg", "mime_type": "image/jpeg", "path": "y"}]}
    body = "Hallo Bernd,\n\nanbei die Fotos.\n\n> Am 1. Mai schrieb Bernd:\n> Schick mal.\n\n## Anhänge\n\n- [a.pdf](x)\n"
    put(registry, "mail00000001", "email", fm, body)
    r = await app.call("get_source_details", user, {"source_id": "mail00000001"})
    assert r["mail"]["from"] == {"name": "Anna", "address": "anna@example.org"} and r["mail"]["category"] == "important"
    assert r["mail"]["cc"] == [{"address": "cc@example.org"}] and r["mail"]["date"].startswith("2024-05-03")
    assert r["attachments"] == [{"filename": "a.pdf", "type": "application/pdf", "source_id": "att000000001"},
                                {"filename": "b.jpg", "type": "image/jpeg", "source_id": None}]
    assert "anbei die Fotos" in r["text"] and "> Schick mal." in r["text"] and "## Anhänge" not in r["text"]


async def test_attachment_details_name_parent_mail(app, data, registry, user):
    """AK-28"""
    await data.source("mail00000001", "email", "Betreff der Mail")
    await data.doc("att000000001", parents=["mail00000001"])
    put(registry, "att000000001", "document", {"title": "a.pdf"}, "Inhalt", parents=["mail00000001"])
    r = await app.call("get_source_details", user, {"source_id": "att000000001"})
    assert r["parent_mails"] == [{"source_id": "mail00000001", "title": "Betreff der Mail"}]


async def test_image_details(app, data, registry, user):
    """AK-29"""
    await data.source("img000000001", "image", "Strand")
    fm = {"title": "Strand", "taken": "2024-07-01T18:00:00", "location": {"city": "Rimini", "country": "Italien"},
          "camera": {"make": "Canon", "model": "R6"}, "gps": {"latitude": 44.06, "longitude": 12.57}}
    put(registry, "img000000001", "image", fm,
        "Ein Strand bei Sonnenuntergang.\n\n## Text im Bild\n\n```\nBar Bella\n```\n")
    r = await app.call("get_source_details", user, {"source_id": "img000000001"})
    assert r["metadata"]["location"] == {"city": "Rimini", "country": "Italien"} and r["metadata"]["gps"]["latitude"] == 44.06
    assert r["metadata"]["camera"] == {"make": "Canon", "model": "R6"} and r["metadata"]["taken"].startswith("2024-07-01")
    assert "Sonnenuntergang" in r["text"] and "Bar Bella" in r["text"]


async def test_hand_correction_is_delivered_as_is(app, data, registry, user):
    """AK-30: the content part comes verbatim from the markdown."""
    await data.doc("doc000000001")
    put(registry, "doc000000001", "document", {"title": "T"}, "Korrigierter Text von Hand.")
    assert (await app.call("get_source_details", user, {"source_id": "doc000000001"}))["text"] == "Korrigierter Text von Hand."


async def test_unknown_and_deleted_sources(app, data, registry, user):
    """AK-31"""
    r = await app.call("get_source_details", user, {"source_id": "3f2b8c1e-5d4a-4f6b-9a1c-0d2e7b8c9a10"})
    assert r["error"] == "not_found" and "text" not in r
    r = await app.call("get_source_details", user, {"source_id": "zzzzzzzzzzzz"})
    assert r["error"] == "not_found"
    registry.entries["gone00000001"] = {"kind": "document", "deleted": True, "title": "weg"}
    registry.docs["gone00000001"] = {"frontmatter": {}, "content": "Geheimer Inhalt"}
    r = await app.call("get_source_details", user, {"source_id": "gone00000001"})
    assert r["error"] == "deleted" and "Geheim" not in str(r)
    assert (await app.call("get_source_details", user, {}))["error"] == "invalid_parameter"


async def test_database_down_still_gives_head_and_text(app, data, registry, user, monkeypatch):
    """AK-45"""
    await data.invoice("inv000000001", "R1", date(2024, 1, 1), 10)
    put(registry, "inv000000001", "document", {"title": "R1", "summary": "S"}, "Text der Rechnung")
    from app.store import DbDown

    async def boom(*a, **k):
        raise DbDown("down")
    monkeypatch.setattr(app.store, "fetchrow", boom)
    monkeypatch.setattr(app.store, "fetch", boom)
    r = await app.call("get_source_details", user, {"source_id": "inv000000001"})
    assert r["text"] == "Text der Rechnung" and r["summary"] == "S" and "structured" not in r
    assert any("strukturierten Daten" in n for n in r["notes"])


async def test_locked_markdown_gives_register_and_index_state(app, data, weaviate, registry, user):
    """AK-47"""
    await data.doc("doc000000001", "Contract", "Gesperrt")
    registry.entries["doc000000001"] = {"kind": "document", "deleted": False, "title": "Gesperrt",
                                        "locations": [{"path": "/nas/g.pdf", "present": True}]}
    registry.locked.add("doc000000001")
    weaviate.add("document", "doc000000001", "Gesperrt\nZusammenfassung aus dem Index\nTyp: Contract", [],
                 title="Gesperrt", doc_type="Contract", sender="Alpha")
    r = await app.call("get_source_details", user, {"source_id": "doc000000001"})
    assert "error" not in r and r["title"] == "Gesperrt" and "text" not in r
    assert r["summary"] == "Zusammenfassung aus dem Index" and r["metadata"]["doc_type"] == "Contract"
    assert any("gesperrt" in n for n in r["notes"]) and r["locations"] == [{"path": "/nas/g.pdf"}]


async def test_register_down_falls_back_to_index_and_database(app, data, weaviate, registry, user):
    """EC-12"""
    await data.doc("doc000000001", "Document", "Vorhanden")
    registry.down = True
    weaviate.add("document", "doc000000001", "Vorhanden\nKurz", [], title="Vorhanden")
    r = await app.call("get_source_details", user, {"source_id": "doc000000001"})
    assert r["title"] == "Vorhanden" and "text" not in r and r["notes"] and r["structured"]["type"] == "Document"
    await data.source("doc000000009", "document", deleted=True)
    assert (await app.call("get_source_details", user, {"source_id": "doc000000009"}))["error"] == "deleted"
    assert (await app.call("get_source_details", user, {"source_id": "nnnnnnnnnnnn"}))["error"] == "not_found"


async def test_source_without_text(app, data, registry, user):
    """EC-2"""
    await data.doc("doc000000001")
    put(registry, "doc000000001", "document", {"title": "Leer"}, "")
    r = await app.call("get_source_details", user, {"source_id": "doc000000001"})
    assert r["text"] == "" and "pages" not in r


async def test_bank_statement_head(app, data, registry, user):
    await data.statement("sta000000001", "DE001", date(2024, 1, 1), date(2024, 1, 31), 100, 150,
                         txs=[(date(2024, 1, 2), "A", "x", 10), (date(2024, 1, 3), "B", "y", 40)])
    put(registry, "sta000000001", "document", {"title": "Auszug"}, "Text")
    r = await app.call("get_source_details", user, {"source_id": "sta000000001"})
    s = r["structured"]["bank_statement"]
    assert (s["iban"], s["opening_balance"], s["closing_balance"], s["transaction_count"]) == ("DE001", "100", "150", 2)
