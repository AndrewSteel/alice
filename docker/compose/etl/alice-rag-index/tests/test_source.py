"""Content part, head chunk and metadata per kind (AK-15–25, EC-8, EC-11)."""
from app.source import HEAD, TEXT, Settings, build

S = Settings()


def texts(b, kind=TEXT):
    return [c.text for c in b.chunks if c.kind == kind]


def test_document_head_and_metadata():  # AK-16, AK-19
    fm = {"title": "Stromrechnung Oktober", "summary": "Rechnung der Stadtwerke.", "type": "Invoice", "language": "de",
          "parents": ["abcdefabcdef"], "classification": {"uncertain": True},
          "fields": {"document_date": "2026-10-14", "sender": "Stadtwerke", "recipient": "Familie Muster",
                     "tags": ["strom", "rechnung"], "amount_gross": 119.0}}
    b = build("document", fm, "## Seite 1\n\nArbeitspreis 250 kWh\n", S)
    head = texts(b, HEAD)
    assert head == ["Stromrechnung Oktober\nRechnung der Stadtwerke.\nTyp: Rechnung (Invoice)\nAbsender: Stadtwerke\n"
                    "Empfänger: Familie Muster"]
    assert b.metadata == {"title": "Stromrechnung Oktober", "language": "de", "parents": ["abcdefabcdef"],
                          "doc_type": "Invoice", "document_date": "2026-10-14T00:00:00Z", "sender": "Stadtwerke",
                          "recipient": "Familie Muster", "tags": ["strom", "rechnung"],
                          "classification_uncertain": True}
    assert texts(b) == ["Arbeitspreis 250 kWh"]
    assert [c.index for c in b.chunks] == [0, 1] and b.chunks[1].page == "1"
    assert not b.problems
    # no amounts, no access information in the metadata (AK-25, out of scope)
    assert not {"amount_gross", "role", "roles", "users", "permissions"} & set(b.metadata)


def test_document_failed_classification_and_empty():  # AK-4, AK-15
    b = build("document", {"title": "scan_0042.pdf"}, "Volltext ohne Klassifizierung.\n", S)
    assert texts(b, HEAD) == ["scan_0042.pdf"] and texts(b) == ["Volltext ohne Klassifizierung."]
    assert b.metadata["doc_type"] is None and b.metadata["document_date"] is None
    empty = build("document", {"title": "leer.pdf", "extraction": {"empty": True}},
                  "Kein Text extrahiert.\n\n- Original: [leer.pdf](</mnt/nas/leer.pdf>)\n", S)
    assert [c.kind for c in empty.chunks] == [HEAD]


def test_original_links_removed():  # AK-11
    b = build("document", {"title": "t"}, "Text\n\n- Original: [a.pdf](</mnt/nas/a.pdf>)\n", S)
    assert texts(b) == ["Text"]


def test_invalid_metadata_left_empty():  # AK-24, EC-8
    fm = {"title": "x" * 5000, "type": "Contract",
          "fields": {"document_date": "14.10.2026", "sender": {"bad": 1}, "tags": "kein-array"}}
    b = build("document", fm, "Text", S)
    assert b.metadata["document_date"] is None and b.metadata["sender"] is None and b.metadata["tags"] is None
    assert any("fields.document_date = '14.10.2026'" in p for p in b.problems)
    assert len(b.metadata["title"]) == 2000
    assert b.chunks[0].text.startswith("x" * 5000)  # head chunk not shortened


def test_mail_quotes_without_attachment_list():  # AK-17, AK-20
    content = ("**Von:** Erika <erika@example.invalid>  \n**Datum:** 03.10.2026 09:15\n\nHallo Max,\n\nanbei.\n\n"
               "> Am 01.10. schrieb Max:\n> Wie teuer wird das Dach?\n\n## Anhänge\n\n"
               "- [angebot.pdf](</mnt/nas/mail/a.pdf>) (application/pdf, 1,0 KB)\n")
    fm = {"title": "Angebot Dach", "summary": "Angebot.", "category": "Wichtig", "date": "2026-10-03T09:15:00+02:00",
          "from": {"name": "Erika", "address": "erika@example.invalid"},
          "to": [{"name": "Max", "address": "max@example.invalid"}], "cc": [], "message_id": "<a@b>",
          "attachments": [{"filename": "angebot.pdf"}]}
    b = build("email", fm, content, S)
    full = "\n".join(texts(b))
    assert "> Wie teuer wird das Dach?" in full and "angebot.pdf" not in full and "Anhänge" not in full
    assert texts(b, HEAD) == ["Angebot Dach\nAngebot.\nVon: Erika\nKategorie: Wichtig"]
    assert b.metadata["has_attachments"] is True and b.metadata["to_addresses"] == ["max@example.invalid"]
    assert b.metadata["date"] == "2026-10-03T09:15:00+02:00" and b.metadata["cc_names"] == []


def test_image_sections_and_place():  # AK-18, AK-21, AK-22
    content = ("Ein Strand mit Sonnenschirmen.\n\n## Text im Bild\n\n```text\nBAGNO 42\n```\n\n"
               "- Original: [IMG.jpg](</mnt/nas/IMG.jpg>)\n")
    fm = {"title": "Strand – Rimini", "taken": "2024-07-15T14:22:00",
          "location": {"city": "Rimini", "district": "Marina Centro", "country": "Italien", "country_code": "IT"},
          "camera": {"make": "Apple", "model": "iPhone 12"}, "gps": {"latitude": 44.06, "longitude": 12.57}}
    b = build("image", fm, content, S)
    assert [(c.kind, c.section, c.text) for c in b.chunks] == [
        (HEAD, None, "Strand – Rimini\nOrt: Rimini, Italien"), (TEXT, "Beschreibung", "Ein Strand mit Sonnenschirmen."),
        (TEXT, "Text im Bild", "BAGNO 42")]
    assert b.metadata["taken"] == "2024-07-15T14:22:00+00:00" and b.metadata["camera_make"] == "Apple"
    assert b.metadata["latitude"] == 44.06 and b.metadata["district"] == "Marina Centro"
    plain = build("image", {"title": "Bild"}, "Nur Beschreibung.\n", S)
    assert [c.section for c in plain.chunks if c.kind == TEXT] == ["Beschreibung"]
    assert all(plain.metadata[k] is None for k in ("taken", "city", "country", "latitude", "camera_make"))


def test_long_text_in_image():  # EC-7
    b = build("image", {"title": "Plakat"}, "Plakat.\n\n## Text im Bild\n\n```text\n" + ("Wort " * 600) + "\n```\n", S)
    assert len([c for c in b.chunks if c.section == "Text im Bild"]) >= 6


def test_head_without_title():  # EC-11
    assert build("email", {}, "", S, fallback_title="Mail ohne Betreff").chunks[0].text == "Mail ohne Betreff"
    assert build("email", {"title": "  "}, "", S).chunks[0].text == "(ohne Titel)"


def test_generation_stable_and_sensitive():  # AK-30, AK-31
    fm = {"title": "t", "type": "Invoice"}
    assert build("document", fm, "Text", S).generation == build("document", dict(fm), "Text", S).generation
    assert build("document", fm, "Text", S).generation != build("document", {**fm, "type": "Contract"}, "Text", S).generation
