"""AK-6..23, 42, 44: document, mail and image search."""
import json
from datetime import date

from tests.conftest import dt


async def add_doc(data, weaviate, sid, title, text_chunks, *, type_="Document", dated=None, sender=None,
                  recipient=None, tags=None, parents=(), summary="Eine Zusammenfassung.", deleted_in_register=False):
    await data.doc(sid, type_, title, sender, recipient, dated, tags, summary, parents)
    head = "\n".join(x for x in [title, summary, f"Typ: {type_}", f"Absender: {sender}" if sender else None] if x)
    weaviate.add("document", sid, head, text_chunks, title=title, doc_type=type_, parents=list(parents), tags=tags or [],
                 **({"document_date": dt(dated.year, dated.month, dated.day)} if dated else {}),
                 **({"sender": sender} if sender else {}), **({"recipient": recipient} if recipient else {}))


async def add_mail(data, weaviate, sid, subject, body, *, category=None, date_=None, sender=("Anna", "anna@example.org"),
                   to=(("Bernd", "bernd@example.org"),), cc=(), attachments=False):
    await data.source(sid, "email", subject)
    meta = {"title": subject, "from_name": sender[0], "from_address": sender[1],
            "to_names": [n for n, _ in to], "to_addresses": [a for _, a in to],
            "cc_names": [n for n, _ in cc], "cc_addresses": [a for _, a in cc], "has_attachments": attachments}
    if category:
        meta["category"] = category
    if date_:
        meta["date"] = dt(date_.year, date_.month, date_.day)
    weaviate.add("email", sid, f"{subject}\nEine Mail.\nVon: {sender[0]}", body, **meta)


async def test_document_hit_with_page_and_fields(app, data, weaviate, user):
    """AK-6"""
    await add_doc(data, weaviate, "doc000000001", "Mietvertrag", [("Allgemeine Bedingungen", "1"),
                  ("Die Kündigungsfrist beträgt drei Monate.", "7")], type_="Contract", dated=date(2023, 5, 1),
                  sender="Vermieter GmbH")
    r = await app.call("search_documents", user, {"query": "Kündigungsfrist"})
    assert r["count"] == 1 and r["more_available"] is False
    hit = r["results"][0]
    assert (hit["source_id"], hit["title"], hit["doc_type"], hit["document_date"]) == (
        "doc000000001", "Mietvertrag", "Contract", "2023-05-01")
    assert hit["summary"] == "Eine Zusammenfassung." and hit["sender"] == "Vermieter GmbH"
    assert hit["passages"] == [{"text": "Die Kündigungsfrist beträgt drei Monate.", "page": "7", "page_type": "Seite"}]
    assert hit["page"] == "7" and "weaviate_id" not in hit and "id" not in hit


async def test_one_hit_per_source_with_at_most_three_passages(app, data, weaviate, user):
    """AK-7, EC-13"""
    await add_doc(data, weaviate, "doc000000001", "Strom", [f"Strom Abschlag {i}" for i in range(10)])
    r = await app.call("search_documents", user, {"query": "Strom"})
    assert r["count"] == 1 and len(r["results"][0]["passages"]) == 3
    r = await app.call("search_documents", user, {"query": "Strom", "limit": 100})
    assert r["count"] == 1


async def test_limit_counts_sources_and_more_available(app, data, weaviate, user):
    """AK-8"""
    for i in range(12):
        await add_doc(data, weaviate, f"doc00000000{i:x}", f"Garten {i}", ["Garten " * (i + 1), "Garten Zaun"])
    r = await app.call("search_documents", user, {"query": "Garten", "limit": 5})
    assert r["count"] == 5 and r["more_available"] is True
    assert len({h["source_id"] for h in r["results"]}) == 5
    r = await app.call("search_documents", user, {"query": "Garten", "limit": 12})
    assert r["count"] == 12 and r["more_available"] is False


async def test_filter_only_list_is_sorted_with_exact_total(app, data, weaviate, user):
    """AK-9, EC-1"""
    for i in range(7):
        await add_doc(data, weaviate, f"inv00000000{i}", f"R{i}", [], type_="Invoice", dated=date(2024, 1 + i, 5),
                      sender="Stadtwerke Nord")
    await add_doc(data, weaviate, "inv000000099", "Alt", [], type_="Invoice", dated=date(2023, 12, 1), sender="Stadtwerke Nord")
    await add_doc(data, weaviate, "inv000000098", "Andere", [], type_="Invoice", dated=date(2024, 2, 1), sender="Telekom")
    await add_doc(data, weaviate, "doc000000097", "Brief", [], dated=date(2024, 2, 1), sender="Stadtwerke Nord")
    r = await app.call("search_documents", user, {"doc_type": "Invoice", "sender": "stadtwerke",
                                                  "date_from": "2024-01-01", "date_to": "2024-12-31", "limit": 5})
    assert r["total"] == 7 and r["count"] == 5 and r["more_available"] is True
    dates = [h["document_date"] for h in r["results"]]
    assert dates == sorted(dates, reverse=True) and dates[0] == "2024-07-05"
    assert all(h["doc_type"] == "Invoice" and "Stadtwerke" in h["sender"] for h in r["results"])
    r = await app.call("search_documents", user, {})
    assert r["total"] == 10


async def test_document_filters(app, data, weaviate, user):
    """AK-10"""
    await add_doc(data, weaviate, "doc000000001", "A", ["Vertrag Text"], type_="Contract", sender="Alpha AG",
                  recipient="Familie Meier", tags=["Wohnen", "Miete"], dated=date(2022, 1, 1))
    await add_doc(data, weaviate, "doc000000002", "B", ["Vertrag Text"], type_="Invoice", sender="Beta GmbH",
                  recipient="Herr Schmidt", tags=["Auto"], dated=date(2024, 6, 1))
    base = {"query": "Vertrag"}
    for extra, expected in [({"doc_type": "Contract"}, "doc000000001"), ({"doc_type": "Rechnung"}, "doc000000002"),
                            ({"sender": "beta"}, "doc000000002"), ({"recipient": "meier"}, "doc000000001"),
                            ({"tags": "auto"}, "doc000000002"), ({"tags": ["Miete"]}, "doc000000001"),
                            ({"date_from": "2023-01-01"}, "doc000000002"), ({"date_to": "2022-12-31"}, "doc000000001")]:
        r = await app.call("search_documents", user, {**base, **extra})
        assert [h["source_id"] for h in r["results"]] == [expected], extra
        # the same filters without a search term (PostgreSQL)
        r = await app.call("search_documents", user, extra)
        assert [h["source_id"] for h in r["results"]] == [expected], extra


async def test_sort_by_date_undated_last(app, data, weaviate, user):
    """AK-11"""
    await add_doc(data, weaviate, "doc000000001", "alt", ["Strom"], dated=date(2020, 1, 1))
    await add_doc(data, weaviate, "doc000000002", "ohne", ["Strom Strom Strom"])
    await add_doc(data, weaviate, "doc000000003", "neu", ["Strom"], dated=date(2024, 1, 1))
    r = await app.call("search_documents", user, {"query": "Strom", "sort_mode": "recency"})
    assert [h["source_id"] for h in r["results"]] == ["doc000000003", "doc000000001", "doc000000002"]
    r = await app.call("search_documents", user, {"query": "Strom"})
    assert r["results"][0]["source_id"] == "doc000000002"  # relevance


async def test_attachment_carries_mail_id_and_spam_attachments_are_hidden(app, data, weaviate, user):
    """AK-12, AK-16, EC-8"""
    await add_mail(data, weaviate, "mail00000001", "Rechnung anbei", ["Siehe Anhang"], category="important")
    await add_mail(data, weaviate, "mail00000002", "Gewinnspiel", ["Siehe Anhang"], category="spam")
    await add_doc(data, weaviate, "att000000001", "Anhang gut", ["Pizza Rechnung"], parents=["mail00000001"])
    await add_doc(data, weaviate, "att000000002", "Anhang spam", ["Pizza Gewinn"], parents=["mail00000002"])
    await add_doc(data, weaviate, "att000000003", "Anhang beide", ["Pizza Beides"], parents=["mail00000002", "mail00000001"])
    r = await app.call("search_documents", user, {"query": "Pizza"})
    ids = {h["source_id"]: h for h in r["results"]}
    assert set(ids) == {"att000000001", "att000000003"}
    assert ids["att000000001"]["mail_ids"] == ["mail00000001"]
    r = await app.call("search_documents", user, {})  # list without term
    assert {h["source_id"] for h in r["results"]} == {"att000000001", "att000000003"} and r["total"] == 2


async def test_deleted_source_never_in_hits(app, data, weaviate, user):
    """AK-13, EC-7"""
    await add_doc(data, weaviate, "doc000000001", "Weg", ["Katze"], deleted_in_register=True)
    await data.pool.execute("UPDATE alice.sources SET deleted = TRUE WHERE id = 'doc000000001'")
    await add_doc(data, weaviate, "doc000000002", "Da", ["Katze"])
    r = await app.call("search_documents", user, {"query": "Katze"})
    assert [h["source_id"] for h in r["results"]] == ["doc000000002"]
    weaviate.add("document", "unknown00000", "x", ["Katze"])  # index chunks of a source the register does not know
    r = await app.call("search_documents", user, {"query": "Katze"})
    assert [h["source_id"] for h in r["results"]] == ["doc000000002"]


async def test_head_only_hit_uses_summary_as_passage(app, data, weaviate, user):
    """EC-3, EC-2"""
    await add_doc(data, weaviate, "doc000000001", "Zeugnis", [], summary="Abschlusszeugnis der Grundschule")
    r = await app.call("search_documents", user, {"query": "Grundschule"})
    hit = r["results"][0]
    assert hit["passages"] == [{"text": "Abschlusszeugnis der Grundschule"}] and hit["page"] is None


# ---------------------------------------------------------------- mails
async def test_mail_hit_fields(app, data, weaviate, user):
    """AK-14"""
    await add_mail(data, weaviate, "mail00000001", "Termin Zahnarzt", ["Ihr Termin ist am Montag", "Bitte Karte mitbringen",
                   "Termin Termin"], category="important", date_=date(2024, 5, 3), attachments=True)
    r = await app.call("search_emails", user, {"query": "Termin"})
    assert r["count"] == 1
    h = r["results"][0]
    assert h["source_id"] == "mail00000001" and h["title"] == "Termin Zahnarzt" and h["category"] == "important"
    assert (h["from_name"], h["from_address"]) == ("Anna", "anna@example.org")
    assert h["to_count"] == 1 and h["to_preview"] == [{"name": "Bernd", "address": "bernd@example.org"}]
    assert "to" not in h and "to_matched" not in h and h["has_attachments"] is True
    assert h["date"].startswith("2024-05-03") and h["summary"] == "Eine Mail." and 1 <= len(h["passages"]) <= 3


async def test_spam_excluded_unless_asked(app, data, weaviate, user):
    """AK-15, AK-18"""
    await add_mail(data, weaviate, "mail00000001", "Gewinn", ["Rabatt Aktion"], category="spam")
    await add_mail(data, weaviate, "mail00000002", "Angebot", ["Rabatt Aktion"], category="promotion")
    await add_mail(data, weaviate, "mail00000003", "Neu", ["Rabatt Aktion"])  # no category yet
    r = await app.call("search_emails", user, {"query": "Rabatt"})
    assert {h["source_id"] for h in r["results"]} == {"mail00000002", "mail00000003"}
    r = await app.call("search_emails", user, {"query": "Rabatt", "category": "spam"})
    assert [h["source_id"] for h in r["results"]] == ["mail00000001"]
    r = await app.call("search_emails", user, {})  # list without term: spam excluded, exact total
    assert r["total"] == 2


async def test_mail_filters(app, data, weaviate, user):
    """AK-17"""
    await add_mail(data, weaviate, "mail00000001", "Eins", ["Hallo Welt"], category="important", date_=date(2024, 1, 10),
                   sender=("Claudia Fischer", "claudia@firma.de"), to=(("Dieter", "dieter@home.org"),), attachments=True)
    await add_mail(data, weaviate, "mail00000002", "Zwei", ["Hallo Welt"], category="social", date_=date(2024, 8, 10),
                   sender=("Erik", "erik@web.de"), to=(("Frieda", "frieda@home.org"),))
    for extra, expected in [({"sender": "fischer"}, "mail00000001"), ({"sender": "web.de"}, "mail00000002"),
                            ({"recipient": "frieda"}, "mail00000002"), ({"recipient": "dieter@home"}, "mail00000001"),
                            ({"category": "social"}, "mail00000002"), ({"has_attachments": True}, "mail00000001"),
                            ({"has_attachments": False}, "mail00000002"), ({"date_from": "2024-06-01"}, "mail00000002"),
                            ({"date_to": "2024-06-01"}, "mail00000001")]:
        for q in ({"query": "Hallo"}, {}):
            r = await app.call("search_emails", user, {**q, **extra})
            assert [h["source_id"] for h in r["results"]] == [expected], (extra, q)


async def test_mail_list_sorted_by_date(app, data, weaviate, user):
    for i, d in enumerate([date(2024, 1, 1), date(2024, 3, 1), date(2024, 2, 1)]):
        await add_mail(data, weaviate, f"mail0000000{i}", f"M{i}", [], date_=d)
    r = await app.call("search_emails", user, {"limit": 2})
    assert [h["source_id"] for h in r["results"]] == ["mail00000001", "mail00000002"]
    assert r["total"] == 3 and r["more_available"] is True


# ---------------------------------------------------------------- images
async def add_image(data, weaviate, sid, title, description, *, city=None, district=None, country=None, taken=None,
                    make=None, model=None):
    await data.source(sid, "image", title)
    meta = {k: v for k, v in dict(title=title, city=city, district=district, country=country, camera_make=make,
                                  camera_model=model).items() if v}
    if taken:
        meta["taken"] = dt(taken.year, taken.month, taken.day)
    weaviate.add("image", sid, f"{title}\nOrt: {city}", [description], **meta)


async def test_image_location_substring(app, data, weaviate, user):
    """AK-19, EC-9"""
    await add_image(data, weaviate, "img000000001", "A", "Strand", city="Rimini", taken=date(2024, 7, 1))
    await add_image(data, weaviate, "img000000002", "B", "Hotel", district="Rimini Marina", city="Santarcangelo")
    await add_image(data, weaviate, "img000000003", "C", "Dom", city="Köln", country="Deutschland")
    await add_image(data, weaviate, "img000000004", "D", "Park", country="Rimini Land")
    r = await app.call("search_images", user, {"location": "Rimini"})
    assert {h["source_id"] for h in r["results"]} == {"img000000001", "img000000002", "img000000004"} and r["total"] == 3
    r = await app.call("search_images", user, {"location": "rom"})
    assert r["results"] == [] and r["total"] == 0  # no translation, no match: honest empty (no outage)


async def test_image_content_search_without_place_or_time(app, data, weaviate, user):
    """AK-20, AK-23"""
    await add_image(data, weaviate, "img000000001", "Abend", "Sonnenuntergang am Strand")
    await add_image(data, weaviate, "img000000002", "Zeit", "Sonnenuntergang", city="Wien", taken=date(2024, 1, 1))
    r = await app.call("search_images", user, {"query": "Sonnenuntergang"})
    assert {h["source_id"] for h in r["results"]} == {"img000000001", "img000000002"}
    h = next(h for h in r["results"] if h["source_id"] == "img000000002")
    assert h["description"] == "Sonnenuntergang" and h["city"] == "Wien" and h["taken"].startswith("2024-01-01")
    # text in the image: chunk with that section is found
    weaviate.data["ImageChunk"].append({"source_id": "img000000001", "chunk_kind": "text", "chunk_index": 2,
                                        "text": "Eis 2,50 EUR", "section": "Text im Bild", "title": "Abend"})
    r = await app.call("search_images", user, {"query": "Eis"})
    assert [h["source_id"] for h in r["results"]] == ["img000000001"]


async def test_image_place_and_time_sorted_descending_with_exact_total(app, data, weaviate, user):
    """AK-21, AK-23 (undated last)"""
    for i, m in enumerate([6, 7, 8, 9]):
        await add_image(data, weaviate, f"img00000000{i}", f"B{i}", "Urlaub", city="Rimini", taken=date(2024, m, 15))
    await add_image(data, weaviate, "img000000009", "ohne", "Urlaub", city="Rimini")
    r = await app.call("search_images", user, {"location": "Rimini", "date_from": "2024-06-01", "date_to": "2024-08-31",
                                               "limit": 2})
    assert r["total"] == 3 and r["count"] == 2 and r["more_available"] is True
    assert [h["source_id"] for h in r["results"]] == ["img000000002", "img000000001"]
    r = await app.call("search_images", user, {"location": "Rimini", "limit": 10})
    assert r["results"][-1]["source_id"] == "img000000009"  # without taken: at the end


async def test_image_default_limit_from_user_settings(app, data, weaviate, user):
    """AK-22"""
    for i in range(12):
        await add_image(data, weaviate, f"img0000000{i:02d}", f"B{i}", "Wiese", taken=date(2024, 1, 1 + i))
    assert (await app.call("search_images", user, {}))["count"] == 5
    uid = f"{user}"
    await data.pool.execute("INSERT INTO alice.user_profiles (user_id, preferences) VALUES ($1, '{\"bilder_standardanzahl\": 8}')", uid)
    r = await app.call("search_images", user, {})
    assert r["count"] == 8 and r["more_available"] is True
    assert (await app.call("search_images", user, {"limit": 3}))["count"] == 3
    await data.pool.execute("DELETE FROM alice.user_profiles WHERE user_id = $1", uid)


# ---------------------------------------------------------------- backlog / outage
async def test_backlog_note_per_kind(app, data, weaviate, user):
    """AK-42"""
    for i, state in enumerate(["pending", "running", "failed", "done", "failed_permanent"]):
        await data.source(f"doc00000000{i}", "document")
        await data.stage(f"doc00000000{i}", "rag", state)
    await data.source("mail00000001", "email")
    await data.stage("mail00000001", "rag", "pending")
    r = await app.call("search_documents", user, {"query": "x"})
    assert r["index_backlog"]["count"] == 3 and "3 Quellen ausstehend" in r["index_backlog"]["message"]
    assert (await app.call("search_emails", user, {"query": "x"}))["index_backlog"]["count"] == 1
    assert "index_backlog" not in await app.call("search_images", user, {"query": "x"})
    await data.pool.execute("UPDATE alice.source_stages SET state = 'done'")
    assert "index_backlog" not in await app.call("search_documents", user, {"query": "x"})


async def test_weaviate_down_is_an_error_not_an_empty_list(app, data, weaviate, user):
    """AK-44"""
    weaviate.down = True
    for tool, args in [("search_documents", {"query": "x"}), ("search_documents", {}), ("search_emails", {"query": "x"}),
                       ("search_images", {"query": "x"}), ("search_images", {})]:
        r = await app.call(tool, user, args)
        assert r["error"] == "search_unavailable" and "results" not in r, (tool, args)
        assert "nicht verfügbar" in r["message"]


async def test_database_down_is_an_error_for_search(app, data, weaviate, user, monkeypatch):
    from app.store import DbDown

    async def boom(*a, **k):
        raise DbDown("Die Datenbank ist gerade nicht verfügbar.")
    monkeypatch.setattr(app.store, "source_states", boom)
    weaviate.add("document", "doc000000001", "x", ["Katze"])
    r = await app.call("search_documents", user, {"query": "Katze"})
    assert r["error"] == "search_unavailable"


async def test_accent_and_umlaut_insensitive_search(app, data, weaviate, user):
    """PROJ-151 AK-15: 'Café-Treffen' finds 'Cafe Treffen'; 'Zählerausbau' finds 'Zaehlerausbau'."""
    await add_mail(data, weaviate, "mail00000001", "Cafe Treffen am Freitag", ["Bis Freitag im Cafe"])
    await add_mail(data, weaviate, "mail00000002", "Zaehlerausbau", ["Der Zaehlerausbau ist erledigt"])
    r = await app.call("search_emails", user, {"query": "Café-Treffen"})
    assert [h["source_id"] for h in r["results"]] == ["mail00000001"]
    r = await app.call("search_emails", user, {"query": "Zählerausbau"})
    assert [h["source_id"] for h in r["results"]] == ["mail00000002"]
    r = await app.call("search_emails", user, {"query": "Cafe Treffen"})  # unchanged without accents
    assert [h["source_id"] for h in r["results"]] == ["mail00000001"]


async def test_sender_filter_finds_forwarded_mail(app, data, weaviate, user):
    """PROJ-151 AK-16: a forwarded mail (sender = the forwarder) is found by the original sender; a direct mail too."""
    await add_mail(data, weaviate, "mail00000001", "Fwd: Ihre Rechnung von Stadtwerke",
                   ["Von: Stadtwerke Rechnung 12,00 EUR"], sender=("Ich", "ich@home.org"))
    await add_mail(data, weaviate, "mail00000002", "Ihre Rechnung", ["Rechnung 20 EUR"],
                   sender=("Stadtwerke", "info@stadtwerke.de"))
    await add_mail(data, weaviate, "mail00000003", "Rechnung Hallo", ["Rechnung von Stadtwerke"],
                   sender=("Ich", "ich@home.org"))  # no forward marker: stays excluded
    for q in ({"query": "Rechnung"}, {}):
        r = await app.call("search_emails", user, {**q, "sender": "Stadtwerke"})
        assert {h["source_id"] for h in r["results"]} == {"mail00000001", "mail00000002"}, q



async def test_sender_with_umlaut_finds_spelled_out_addresses(app, data, weaviate, user):
    """PROJ-151 live 2026-12-22: 'Köhler' missed the mails from ...@koehler-reifen.example without the name in from_name;
    'Koehler' finds the mail named 'Reifen Köhler GmbH' too."""
    await add_mail(data, weaviate, "mail00000001", "Ihre Auftragsbestätigung", ["Termin 30.12.2026 12:30"],
                   sender=("Reifen Köhler GmbH", "auftrag@koehler-reifen.example"))
    await add_mail(data, weaviate, "mail00000002", "Termin Reifenwechsel", ["Bitte Felgen mitbringen"],
                   sender=("Berger, Tom", "t.berger@koehler-reifen.example"))
    await add_mail(data, weaviate, "mail00000003", "Fwd: Termin bei Köhler", ["Weitergeleitet von Köhler Nord"],
                   sender=("Ich", "ich@home.org"))
    await add_mail(data, weaviate, "mail00000004", "Fwd: Werbung von Nichtköhler", ["Angebot von Nichtköhler"],
                   sender=("Ich", "ich@home.org"))  # text only by word prefix: no infix match in the body
    for sender in ("Köhler", "Koehler"):
        for q in ({}, {"query": "Termin"}):
            r = await app.call("search_emails", user, {**q, "sender": sender})
            assert {h["source_id"] for h in r["results"]} == {"mail00000001", "mail00000002", "mail00000003"}, \
                (sender, q)


# ---------------------------------------------------------------- PROJ-160 recipients
async def test_mail_recipients_count_preview_matched(app, data, weaviate, user):
    """PROJ-160 AK-1..10"""
    for i in range(5):
        to = tuple((f"Chor {j}", f"chor{j}-{i}@verteiler.example.org") for j in range(150))
        await add_mail(data, weaviate, f"mail0000000{i}", f"Rundmail {i}", ["Probe Chor"], to=to,
                       cc=(("Zora Zufall", "zora@cc.example.org"),) if i == 0 else ())
    r = await app.call("search_emails", user, {"query": "Probe"})
    assert r["count"] == 5 and len(json.dumps(r, ensure_ascii=False)) < 12000
    h = r["results"][0]
    assert h["to_count"] == 150 and len(h["to_preview"]) == 3 and "to_note" in h and "to_matched" not in h
    r = await app.call("search_emails", user, {"query": "Probe", "recipient": "chor149"})
    assert r["count"] == 5 and len(json.dumps(r, ensure_ascii=False)) < 12000
    assert all(len(x["to_matched"]) == 1 and x["to_matched_total"] == 1 for x in r["results"])
    r = await app.call("search_emails", user, {"query": "Probe", "recipient": "verteiler"})
    assert all(len(x["to_matched"]) == 10 and x["to_matched_total"] == 150 for x in r["results"])
    r = await app.call("search_emails", user, {"query": "Probe", "recipient": "zufall"})
    h = r["results"][0]
    assert h["to_matched"] == [{"name": "Zora Zufall", "address": "zora@cc.example.org", "cc": True}]


async def test_mail_without_to_recipients(app, data, weaviate, user):
    """PROJ-160 AK-4"""
    await add_mail(data, weaviate, "mail00000001", "Bcc", ["Hallo"], to=())
    h = (await app.call("search_emails", user, {"query": "Hallo"}))["results"][0]
    assert h["to_count"] == 0 and h["to_preview"] == []
