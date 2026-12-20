"""End to end against the real register (in-process), the throwaway PostgreSQL, a temporary git repo and
the in-memory index (FakeIndex). Skipped without TEST_POSTGRES_DSN (scripts/test-services.sh sets it)."""
import asyncio
import logging

from app.source import HEAD, TEXT

from .conftest import COLLECTIONS, git

INVOICE = {"document_date": "2026-10-14", "sender": "Stadtwerke Musterstadt", "recipient": "Familie Muster",
           "tags": ["strom", "rechnung"], "amount_gross": 119.0}


def words(n, tag):
    return " ".join(f"{tag}wort{i}" for i in range(n))


def pages(n, per_page=900):
    return "\n\n".join(f"## Seite {i}\n\n" + ". ".join(words(12, f"p{i}") for _ in range(per_page // 120)) + "."
                       for i in range(1, n + 1)) + "\n"


def heads(env, kind="document"):
    return [o for o in env.index.objects(COLLECTIONS[kind]) if o["chunk_kind"] == HEAD]


# ---------------------------------------------------------------- flow and scope
async def test_document_flow_without_repo_change(env):  # AK-1, AK-9, AK-19, AK-25
    sid = await env.document(pages(3), fields=INVOICE)
    assert (await env.stage(sid))["state"] == "pending"
    head, status = git(env.repo, "rev-parse", "HEAD"), git(env.repo, "status", "--porcelain")
    path = (await env.reg.get_source(sid))["path"]
    text = (env.repo / path).read_text()
    await env.run()
    assert (await env.stage(sid))["state"] == "done"
    assert git(env.repo, "rev-parse", "HEAD") == head and git(env.repo, "status", "--porcelain") == status
    assert (env.repo / path).read_text() == text
    chunks = env.chunks(sid)
    assert [c["chunk_kind"] for c in chunks].count(HEAD) == 1 and len(chunks) > 3
    for c in chunks:
        assert c["doc_type"] == "Invoice" and c["document_date"] == "2026-10-14T00:00:00Z"
        assert c["sender"] == "Stadtwerke Musterstadt" and c["recipient"] == "Familie Muster"
        assert c["tags"] == ["strom", "rechnung"] and c["title"] == "Testdokument" and c["language"] == "de"
        assert c["source_id"] == sid and c["parents"] == []
        assert not {"role", "roles", "permissions", "users", "amount_gross"} & set(c)
    assert {c["page"] for c in chunks if c["chunk_kind"] == TEXT} == {"1", "2", "3"}
    assert env.index.objects("EmailChunk") == [] and env.index.objects("ImageChunk") == []


async def test_mail_and_image(env):  # AK-2, AK-17, AK-18, AK-20
    mail = await env.email("Hallo Max,\n\nhier das Angebot.\n\n> Alte Frage\n\n## Anhänge\n\n- [a.pdf](</x/a.pdf>) (pdf)\n",
                           fields={"attachments": [{"filename": "a.pdf", "path": "/x/a.pdf"}]})
    img = await env.image(text_in_image="BAGNO 42", fields={
        "location": {"city": "Rimini", "district": "Marina Centro", "country": "Italien", "country_code": "IT"},
        "gps": {"latitude": 44.06, "longitude": 12.57, "altitude": None}, "camera": {"make": "Apple", "model": "X"}})
    await env.run()
    assert (await env.stage(mail))["state"] == "done" and (await env.stage(img))["state"] == "done"
    m = env.chunks(mail, "email")
    assert m[0]["text"] == "Angebot Dachsanierung\nKurz gesagt.\nVon: Erika Muster\nKategorie: Wichtig"
    full = " ".join(c["text"] for c in m[1:])
    assert "> Alte Frage" in full and "a.pdf" not in full
    for c in m:
        assert c["category"] == "Wichtig" and c["has_attachments"] is True and c["from_address"] == "erika@example.invalid"
        assert c["to_names"] == ["Max Muster"] and c["cc_addresses"] == ["cc@example.invalid"]
        assert c["message_id"].startswith("<m") and c["in_reply_to"] == "<prev@example.invalid>"
        assert c["date"] == "2026-10-03T09:15:00+02:00"
    i = env.chunks(img, "image")
    assert [(c["chunk_kind"], c.get("section")) for c in i] == [(HEAD, None), (TEXT, "Beschreibung"), (TEXT, "Text im Bild")]
    assert "Ort: Rimini, Italien" in i[0]["text"]
    assert all(c["city"] == "Rimini" and c["country_code"] == "IT" and c["latitude"] == 44.06 for c in i)


async def test_waits_for_classification(env):  # AK-3
    pending = await env.document(classify=False)
    failed = await env.document(classify=False)
    tok = await env._claim("classify", failed, "document")
    await env.reg.fail(failed, "classify", tok, "LLM nicht erreichbar")
    running = await env.document(classify=False)
    await env._claim("classify", running, "document")
    await env.run()
    for sid in (pending, failed, running):
        assert (await env.stage(sid))["state"] == "pending" and env.chunks(sid) == []


async def test_failed_permanent_classification_indexed(env):  # AK-4
    sid = await env.document("Volltext ohne Typ.\n", classify="failed_permanent")
    await env.run()
    assert (await env.stage(sid))["state"] == "done"
    chunks = env.chunks(sid)
    assert chunks[0]["chunk_kind"] == HEAD and chunks[0]["text"] == "scan.pdf"
    assert all("doc_type" not in c for c in chunks) and chunks[1]["text"] == "Volltext ohne Typ."


async def test_image_place_later(env):  # AK-5
    sid = await env.image()
    await env.run()
    assert all("city" not in c for c in env.chunks(sid, "image"))
    tok = await env._claim("locate", sid, "image")
    await env.reg.write_document(sid, stage="locate", token=tok, fields={
        "location": {"city": "Rimini", "district": None, "country": "Italien", "country_code": "IT"}})
    await env.reg.complete(sid, "locate", tok)
    assert (await env.stage(sid))["state"] == "pending"
    await env.run()
    chunks = env.chunks(sid, "image")
    assert all(c["city"] == "Rimini" and c["country"] == "Italien" for c in chunks)
    assert "Ort: Rimini, Italien" in chunks[0]["text"] and len(heads(env, "image")) == 1


async def test_undescribed_image_waits(env):  # AK-2 (image needs its description)
    sid = await env.image(describe=False)
    await env.run()
    assert (await env.stage(sid))["state"] == "pending" and env.chunks(sid, "image") == []


async def test_audio_video_skipped(env):  # AK-6
    a = await env.register("song.mp3", kind="audio")
    v = await env.register("film.mp4", kind="video")
    await env.run()
    assert (await env.stage(a))["state"] == "skipped" and (await env.stage(v))["state"] == "skipped"
    assert all(env.index.objects(c) == [] for c in COLLECTIONS.values())


async def test_backlog_without_trigger(env):  # AK-7, AK-8
    ids = [await env.document(f"Dokument {i}\n") for i in range(5)]
    await env.run()
    assert [(await env.stage(s))["state"] for s in ids] == ["done"] * 5
    assert len(heads(env)) == 5  # AK-16: number of sources = number of head chunks


async def test_document_without_text(env):  # AK-15
    sid = await env.document("Kein Text extrahiert.\n\n- Original: [x.pdf](</mnt/nas/x.pdf>)\n",
                             extraction={"method": "text", "empty": True})
    await env.run()
    assert (await env.stage(sid))["state"] == "done"
    assert [c["chunk_kind"] for c in env.chunks(sid)] == [HEAD]


async def test_attachment_parents(env):  # AK-23
    mail = await env.email("Siehe Anhang.\n")
    sid = await env.document("Anhangtext\n", parents=[mail])
    await env.run()
    assert all(c["parents"] == [mail] for c in env.chunks(sid))


async def test_invalid_date_logged(env, caplog):  # AK-24
    sid = await env.document("Text\n", fields={**INVOICE, "document_date": "14.10.2026"})
    with caplog.at_level(logging.WARNING, logger="alice-rag-index"):
        await env.run()
    assert (await env.stage(sid))["state"] == "done"
    assert all("document_date" not in c for c in env.chunks(sid)) and env.chunks(sid)[1]["text"] == "Text"
    assert any("fields.document_date" in r.getMessage() and "14.10.2026" in r.getMessage() for r in caplog.records)


# ---------------------------------------------------------------- changes
async def test_hand_correction_replaces_word(env):  # AK-28
    sid = await env.document("Der Vertrag endet im Dezember.\n")
    await env.run()
    await env.hand_edit_text(sid, "Dezember", "Januar")
    assert (await env.stage(sid))["state"] == "pending"
    await env.run()
    assert "Dezember" in " ".join(c["text"] for c in env.chunks(sid))  # waits for the classification
    await env.reclassify(sid)
    await env.run()
    full = " ".join(c["text"] for c in env.chunks(sid))
    assert "Januar" in full and "Dezember" not in full


async def test_shorter_version_no_leftovers(env):  # AK-29, AK-30
    sid = await env.document(pages(20, per_page=500))
    await env.run()
    before = env.chunks(sid)
    assert len(before) >= 21
    await env.run()  # nothing due: unchanged
    await env.reg.retry(sid, "extract")
    await env.stage_write(sid, "extract", "document", content=pages(14, per_page=500))
    await env.reclassify(sid)
    await env.run()
    after = env.chunks(sid)
    assert len({c["generation"] for c in after}) == 1 and len(heads(env)) == 1
    assert {c["page"] for c in after if c["chunk_kind"] == TEXT} == {str(i) for i in range(1, 15)}
    assert len({(c["chunk_index"]) for c in after}) == len(after)  # no duplicates


async def test_reindex_unchanged_and_direct_edit(env):  # AK-30, AK-33
    sid = await env.document(pages(2))
    await env.run()
    before = {i: dict(o) for i, o in env.index.data["DocumentChunk"].items()}
    some = next(iter(env.index.data["DocumentChunk"]))
    env.index.data["DocumentChunk"][some]["text"] = "manipuliert"
    await env.reg.retry(sid, "rag")
    await env.run()
    after = env.index.data["DocumentChunk"]
    assert set(after) == set(before) and after[some]["text"] == before[some]["text"]


async def test_type_change(env):  # AK-31
    sid = await env.document("Text\n", doc_type="Invoice")
    await env.run()
    await env.reg.retry(sid, "classify")
    await env.stage_write(sid, "classify", "document", fields={"type": "Contract", "title": "Vertrag",
                                                             "summary": "Ein Vertrag.", "fields": {}})
    await env.run()
    chunks = env.chunks(sid)
    assert chunks and all(c["doc_type"] == "Contract" for c in chunks) and len(heads(env)) == 1


async def test_manual_title_survives(env):  # AK-32
    sid = await env.document("Text\n")
    await env.run()
    await env.hand_edit_text(sid, "title: Testdokument", "title: Mein Titel")
    await env.run()
    assert all(c["title"] == "Mein Titel" for c in env.chunks(sid))
    # the pipeline writes the title again (rebuild of classify): the hand value stays (manual, PROJ-115)
    await env.reg.retry(sid, "classify")
    await env.stage_write(sid, "classify", "document", fields={"type": "Invoice", "title": "Pipeline-Titel",
                                                             "summary": "S.", "fields": {}})
    await env.run()
    assert all(c["title"] == "Mein Titel" for c in env.chunks(sid))
    assert env.chunks(sid)[0]["text"].startswith("Mein Titel")


async def test_stopped_mid_replacement(env, settings):  # AK-34
    settings.batch_size = 3
    sid = await env.document(pages(4))
    await env.run()
    old = {c["generation"] for c in env.chunks(sid)}
    await env.hand_edit_text(sid, "p1wort0", "neuwort")
    await env.reclassify(sid)

    async def stop(n):
        if n == env.index.writes and n >= 2:
            raise asyncio.CancelledError
    env.index.writes = 0
    env.index.on_write = stop
    await env.worker.step()
    await env.worker.wait_idle()
    env.index.on_write = None
    gens = {c["generation"] for c in env.chunks(sid)}
    assert old <= gens  # the old complete state is still there, with its head chunk
    assert any(c["chunk_kind"] == HEAD and c["generation"] in old for c in env.chunks(sid))
    async with env.pool.acquire() as con:  # timeout of PROJ-115: running falls back to pending
        await con.execute("UPDATE alice.source_stages SET started_at = NOW() - interval '1 day' "
                          "WHERE source_id = $1 AND stage = 'rag'", sid)
    assert await env.reg.reset_stale() == 1
    await env.run()  # taken over again: the new state complete, the old one gone
    chunks = env.chunks(sid)
    assert len({c["generation"] for c in chunks}) == 1 and not old & {c["generation"] for c in chunks}
    assert "neuwort" in " ".join(c["text"] for c in chunks) and len(heads(env)) == 1


# ---------------------------------------------------------------- deletion
async def test_deleted_and_back(env):  # AK-35, AK-36
    sid = await env.document(pages(2))
    await env.run()
    assert env.chunks(sid)
    await env.delete(sid)
    src = await env.reg.get_source(sid)
    assert src["deleted"] and src["path"].startswith("deleted/")
    await env.run()
    assert env.chunks(sid) == [] and (await env.stage(sid))["state"] == "done"
    assert (env.repo / src["path"]).exists()
    await env.reg.add_location(sid, {"path": "/mnt/nas/share/back.pdf"})
    await env.run()
    assert len(env.chunks(sid)) > 1 and (await env.stage(sid))["state"] == "done"


async def test_one_of_two_locations_gone(env):  # AK-37
    sid = await env.document("Text\n")
    await env.reg.add_location(sid, {"path": "/mnt/nas/other/copy.pdf"})
    await env.run()
    await env.reg.remove_location(sid, {"path": "/mnt/nas/other/copy.pdf"})
    assert (await env.stage(sid))["state"] == "done"
    await env.run()
    assert env.chunks(sid)


# ---------------------------------------------------------------- order, load, rebuild
async def test_new_before_backlog(env, settings):  # AK-38
    settings.concurrency = 1
    backlog = [await env.document(f"Bestand {i}\n") for i in range(6)]
    await env.worker.step()  # first start: boundary set, first backlog item indexed
    await env.worker.wait_idle()
    new = await env.document("Neu\n")
    order = []
    for _ in range(20):
        await env.worker.step()
        for a in env.worker.active.values():
            order.append(a["source_id"])
        await env.worker.wait_idle()
    assert order[0] == new
    assert [(await env.stage(s))["state"] for s in backlog + [new]] == ["done"] * 7


async def test_concurrency_limit(env, settings):  # AK-39
    settings.concurrency = 2
    for i in range(7):
        await env.document(f"Text {i}\n")
    peak = 0
    running = 0

    async def slow(n):
        nonlocal running, peak
        running += 1
        peak = max(peak, running)
        await asyncio.sleep(0.01)
        running -= 1
    env.index.on_write = slow
    await env.run()
    assert peak == 2 and len(heads(env)) == 7


async def test_rebuild_from_extract_runs_rag(env):  # AK-40
    sid = await env.document("Alter Text\n")
    await env.run()
    async with env.pool.acquire() as con:  # what a rebuild run from extract does (PROJ-120): stages pending
        await con.execute("UPDATE alice.source_stages SET state = 'pending', rebuild_run = 7 "
                          "WHERE source_id = $1 AND stage IN ('extract', 'classify', 'database', 'rag')", sid)
    await env.run()
    assert (await env.stage(sid))["state"] == "pending"  # waits for extract/classify
    await env.stage_write(sid, "extract", "document", content="Neuer Text\n")
    await env.stage_write(sid, "classify", "document", fields={"type": "Invoice", "title": "T", "summary": "S",
                                                             "fields": {}})
    await env.run()
    assert (await env.stage(sid))["state"] == "done"
    assert "Neuer Text" in " ".join(c["text"] for c in env.chunks(sid))


async def test_rebuild_rag_images_only(env):  # AK-41
    doc = await env.document("Text\n")
    img = await env.image()
    await env.run()
    doc_ids = set(env.index.data["DocumentChunk"])
    async with env.pool.acquire() as con:
        await con.execute("UPDATE alice.source_stages SET state = 'pending', rebuild_run = 8 "
                          "WHERE source_id = $1 AND stage = 'rag'", img)
    env.index.writes = 0
    await env.run()
    assert (await env.stage(img))["state"] == "done" and env.index.writes == 1
    assert set(env.index.data["DocumentChunk"]) == doc_ids and (await env.stage(doc))["state"] == "done"


# ---------------------------------------------------------------- errors
async def test_weaviate_down_gives_back(env, caplog):  # AK-42
    sid = await env.document("Text\n")
    env.index.down = True
    with caplog.at_level(logging.WARNING, logger="alice-rag-index"):
        await env.run(rounds=3)
    st = await env.stage(sid)
    assert st["state"] == "pending" and st["attempts"] == 0
    errors, warnings = env.worker.health()
    assert any("Weaviate" in w for w in warnings)
    env.index.down = False
    await env.run()
    assert (await env.stage(sid))["state"] == "done" and env.chunks(sid)


async def test_weaviate_down_during_write(env):  # AK-42 (claimed work)
    sid = await env.document(pages(3))

    async def down(n):
        env.index.down = True
    env.index.on_write = down
    await env.worker.step()
    await env.worker.wait_idle()
    st = await env.stage(sid)
    assert st["state"] == "pending" and st["attempts"] == 0
    env.index.on_write = None
    env.index.down = False
    await env.run()
    assert (await env.stage(sid))["state"] == "done"


async def test_rejected_keeps_old_state(env, settings):  # AK-43
    settings.batch_size = 2
    sid = await env.document(pages(3))
    await env.run()
    old = {i: dict(o) for i, o in env.index.data["DocumentChunk"].items()}
    await env.hand_edit_text(sid, "p2wort3", "geaendert")
    await env.reclassify(sid)
    for attempt in range(1, 6):
        env.index.writes = 0
        env.index.reject_after = 1
        async with env.pool.acquire() as con:
            await con.execute("UPDATE alice.source_stages SET next_retry_at = NOW() WHERE source_id = $1 "
                              "AND stage = 'rag'", sid)
        await env.run(rounds=3)
        st = await env.stage(sid)
        assert st["attempts"] == attempt
        assert env.index.data["DocumentChunk"] == old  # previous complete state, nothing of the new one
    assert st["state"] == "failed_permanent" and "abgelehnt" in st["last_error"]


async def test_locked_markdown_leaves_index(env):  # AK-44
    sid = await env.document("Text\n")
    await env.run()
    before = dict(env.index.data["DocumentChunk"])
    path = env.repo / (await env.reg.get_source(sid))["path"]
    path.write_text(path.read_text().replace("kind: document", "kind: [kaputt"))
    await env.reg.scan()
    await env.reg.retry(sid, "rag")
    await env.run()
    assert env.index.data["DocumentChunk"] == before
    assert (await env.stage(sid))["attempts"] == 0


async def test_missing_collection_takes_no_work(env):
    sid = await env.document("Text\n")
    del env.index.data["ImageChunk"]
    await env.run(rounds=3)
    assert (await env.stage(sid))["state"] == "pending"
    assert any("ImageChunk" in w for w in env.worker.health()[1])


async def test_large_document_in_portions(env, settings):  # EC-1, EC-6
    settings.batch_size = 10
    sid = await env.document(pages(30, per_page=1200))
    await env.run()
    assert env.index.max_batch <= 10 and len(env.chunks(sid)) > 60
    assert (await env.stage(sid))["state"] == "done"


async def test_same_content_one_chunk_set(env):  # EC-4
    sid = await env.document("Text\n")
    again = await env.reg.register(kind="document", hash="sha256:0000000000000001", title="kopie.pdf",
                                   location={"path": "/mnt/nas/kopie.pdf"}, complete=True)
    assert again["id"] == sid
    await env.run()
    assert len(heads(env)) == 1


# ---------------------------------------------------------------- reconciliation interface
async def test_index_sources_and_remove(env):
    a = await env.document("A\n")
    b = await env.document("B\n")
    await env.run()
    listing = await env.worker.index_sources()
    assert listing["document"]["heads"] == sorted([a, b]) and listing["image"]["sources"] == []
    res = await env.worker.remove_sources([a])
    assert res[0]["removed"] == 2 and env.chunks(a) == [] and env.chunks(b)
