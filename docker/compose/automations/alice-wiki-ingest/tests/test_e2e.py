"""End to end against the real register: eligibility, one commit per ingest, rules for the LLM answer,
change / deletion of sources, order and release of the backlog, errors, concurrency, rebuild."""
import asyncio
import json
import re
from datetime import datetime, timedelta, timezone

import pytest

from app import pages as P

from .conftest import git

pytestmark = pytest.mark.asyncio


def page(ref=None, *, type="organization", title="Stadtwerke Musterstadt GmbH", aliases=(), ops=(), id=None):
    e = {"page": id, "ref": ref, "type": type, "title": title, "aliases": list(aliases), "operations": list(ops)}
    return e


def add(text, src, section="Chronik", **kw):
    return {"op": "add", "section": section, "text": text, "sources": src if isinstance(src, list) else [src], **kw}


def processed_id(req):
    return re.search(r"^id: ([a-z0-9]{12})$", req["user"], re.M).group(1)


def stmt_ids(env, title):
    return {s.text: s.id for p in env.store.pages.values() if p.title == title for s in p.statements()}


async def page_by_title(env, title):
    await env.store.refresh()
    return next(p for p in env.store.pages.values() if p.title == title)


def simple(text="Rechnung über 30 EUR", title="Stadtwerke Musterstadt GmbH", **kw):
    return lambda req: {"pages": [page(title=title, ops=[add(text, processed_id(req))], **kw)]}


# ---------------------------------------------------------------- AK-1, 8, 10, 11, 12, 13, 32, 53
async def test_ingest_writes_pages_in_one_commit(env):
    # AK-11: structure from the start
    files = env.wiki_files()
    for f in ("wiki/SCHEMA.md", "wiki/README.md", "wiki/index.md",
              *(f"wiki/{d}/index.md" for d in ("persons", "organizations", "contracts", "accounts", "securities",
                                               "places", "topics"))):
        assert f in files, f
    schema_before = (env.repo / "wiki/SCHEMA.md").read_text()
    sid = await env.document(title="Stromrechnung")

    def script(req):
        src = processed_id(req)
        return {"pages": [
            page("o1", ops=[add("Lieferant von Strom. Siehe [Vertrag](page:c1)", src)]),
            page("c1", type="contract", title="Stromvertrag", ops=[add("Tarif 30 EUR", src, date="2026-10"),
                                                                     add("Offen: Laufzeit unbekannt", src,
                                                                         state="open_question")])]}

    env.gateway.script = script
    await env.run()
    assert (await env.stage(sid))["state"] == "done"
    log = env.commits("wiki/organizations", "wiki/contracts")
    assert log[0] == f"Alice ETL|wiki: {sid} Stromrechnung"
    changed = git(env.repo, "show", "--name-only", "--format=", "HEAD").split()
    assert all(f.startswith("wiki/") for f in changed)  # AK-8
    assert sorted(f.rsplit("/", 1)[0] for f in changed if "index" not in f) == ["wiki/contracts", "wiki/organizations"]
    pages = list(env.page_texts().values())
    assert len(pages) == 2
    for text in pages:  # AK-12
        fm = P.split_frontmatter(text)[0]
        assert {"type", "id", "title", "aliases", "sources"} <= set(fm) and fm["sources"] == [sid]
        for line in P.split_frontmatter(text)[1].splitlines():
            if line.startswith("- "):
                assert f"(src:{sid})" in line
    org = await page_by_title(env, "Stadtwerke Musterstadt GmbH")
    contract = await page_by_title(env, "Stromvertrag")
    assert f"[Vertrag](page:{contract.id})" in next(org.statements()).text
    # AK-13: new pages are in the index of their type
    assert f"(page:{org.id})" in (env.repo / "wiki/organizations/index.md").read_text()
    assert f"(page:{contract.id})" in (env.repo / "wiki/contracts/index.md").read_text()
    # AK-10 event
    msgs = [e["message"] for e in (await env.reg.get_source(sid))["events"] if e["event"] == "wiki_ingest"]
    assert "angelegt" in msgs[0] and "Stromvertrag" in msgs[0]
    # AK-53 / AK-32: schema in every call, background key, thinking off, SCHEMA unchanged
    call = env.gateway.calls[0]
    assert (env.repo / "wiki/SCHEMA.md").read_text() == schema_before
    assert schema_before.strip() in call["messages"][0]["content"]
    assert call["chat_template_kwargs"] == {"enable_thinking": False}
    assert env.gateway.headers[0]["authorization"] == "Bearer test-key"
    # AK-25 / AK-27 language instruction
    assert "Deutsch" in call["messages"][0]["content"]


async def test_language_configurable(env):  # AK-27
    env.settings.language = "en"
    await env.document()
    await env.run()
    assert "English" in env.gateway.calls[0]["messages"][0]["content"]


async def test_statements_are_one_commit_per_source_and_second_changes_page(env):  # AK-10, AK-19
    a = await env.document(title="A")
    b = await env.document(title="B")
    env.gateway.script = simple()
    await env.run()
    c = await env.document(title="C")
    await env.run()
    org = await page_by_title(env, "Stadtwerke Musterstadt GmbH")
    assert sorted(org.sources) == sorted([a, b, c])  # A and B stay, nothing lost (AK-19)
    assert len(list(org.statements())) == 3
    log = env.commits("wiki/organizations")
    assert [l.split("|")[1].split()[1] for l in log[:3]] == [c, b, a]
    msgs = [e["message"] for e in (await env.reg.get_source(c))["events"] if e["event"] == "wiki_ingest"]
    assert "geändert" in msgs[0] and "angelegt" not in msgs[0]


# ---------------------------------------------------------------- eligibility
async def test_classify_not_settled_is_not_taken(env):  # AK-2
    sid = await env.document(classify=False)
    head = git(env.repo, "rev-parse", "HEAD")
    await env.run()
    assert env.gateway.calls == [] and (await env.stage(sid))["state"] == "pending"
    assert git(env.repo, "rev-parse", "HEAD") == head


async def test_classify_failed_permanent_uses_full_text_only(env):  # AK-3
    await env.document(content="## Seite 1\n\nVolltext der Rechnung\n", classify="failed_permanent")
    env.gateway.script = simple()
    await env.run()
    user = env.gateway.calls[0]["messages"][1]["content"]
    assert "Volltext der Rechnung" in user and "document type" not in user and "summary:" not in user


async def test_only_important_mails(env):  # AK-4
    ids = {c: await env.email(f"Mail {c}", category=c) for c in ("important", "promotion", "social", "spam")}
    failed = await env.email("Mail kaputt", classify="failed_permanent")
    env.gateway.script = simple()
    await env.run()
    assert (await env.stage(ids["important"]))["state"] == "done"
    for c in ("promotion", "social", "spam"):
        assert (await env.stage(ids[c]))["state"] == "skipped"
    assert (await env.stage(failed))["state"] == "skipped"
    assert len(env.gateway.calls) == 1


async def test_images_skipped_without_llm(env):  # AK-5
    sid = await env.image()
    await env.run()
    assert (await env.stage(sid))["state"] == "skipped" and env.gateway.calls == []


async def test_attachment_gets_important_parent_mail(env):  # AK-6
    mail = await env.email("Hier der Vertrag im Anhang", category="important")
    plain = await env.email("Werbung", category="promotion")
    att1 = await env.document(parents=[mail], title="Anhang1", content="Vertragstext\n")
    att2 = await env.document(parents=[plain], title="Anhang2", content="Anderer Vertragstext\n")
    seen = {}

    def script(req):
        seen[processed_id(req)] = req["user"]
        return None

    env.gateway.script = script
    await env.run()
    assert "PARENT MAILS" in seen[att1] and "Hier der Vertrag im Anhang" in seen[att1]
    assert f"CITABLE SOURCE IDS: {att1}, {mail}" in seen[att1]
    assert "PARENT MAILS" not in seen[att2]


async def test_database_stage_not_needed(env):  # AK-7
    sid = await env.document()
    assert (await env.stage(sid, "database"))["state"] == "pending"
    await env.run()
    assert (await env.stage(sid))["state"] == "done"


async def test_no_statements_no_commit(env):  # AK-9
    sid = await env.document()
    head = git(env.repo, "rev-parse", "HEAD")
    env.gateway.script = lambda req: {"pages": []}
    await env.run()
    assert (await env.stage(sid))["state"] == "done" and git(env.repo, "rev-parse", "HEAD") == head
    msgs = [e["message"] for e in (await env.reg.get_source(sid))["events"] if e["event"] == "wiki_ingest"]
    assert msgs == ["keine wiki-relevanten Aussagen"]


# ---------------------------------------------------------------- rules for the answer
async def test_aliases_find_existing_page(env):  # AK-16, AK-26
    a = await env.document(title="Erste", content="Huawei Technologies Co., Ltd. liefert.\n")
    env.gateway.script = lambda req: {"pages": [page(title="Huawei Technologies Co., Ltd.",
                                                      aliases=["华为技术有限公司"],
                                                      ops=[add("Lieferant", processed_id(req))])]}
    await env.run()
    b = await env.document(title="Zweite", content="华为技术有限公司 hat eine Rechnung geschickt.\n", language="zh")
    hp = await page_by_title(env, "Huawei Technologies Co., Ltd.")
    seen = {}

    def script(req):
        seen["user"] = req["user"]
        return {"pages": [page(id=hp.id, type=None, title="", ops=[add("Rechnung", processed_id(req))])]}

    env.gateway.script = script
    await env.run()
    assert f"PAGE {hp.id}" in seen["user"] and "华为技术有限公司" in seen["user"]  # handed over as candidate
    assert len(env.page_texts()) == 1
    assert sorted((await page_by_title(env, "Huawei Technologies Co., Ltd.")).sources) == sorted([a, b])
    # the same entity under another new title with an alias: extended, not duplicated (AK-16)
    c = await env.document(title="Dritte")
    env.gateway.script = lambda req: {"pages": [page(title="huawei technologies co., ltd.",
                                                      ops=[add("noch etwas", processed_id(req))])]}
    await env.run()
    assert len(env.page_texts()) == 1


@pytest.mark.parametrize("bad", ["no_source", "foreign_source", "no_text", "bad_state"])
async def test_invalid_answer_writes_nothing(env, bad):  # AK-17
    other = await env.document(title="Andere")
    sid = await env.document(title="Diese")
    head = git(env.repo, "rev-parse", "HEAD")

    def script(req):
        op = add("Eine Aussage", processed_id(req))
        if bad == "no_source":
            op["sources"] = []
        elif bad == "foreign_source":
            op["sources"] = [other]
        elif bad == "no_text":
            op["text"] = ""
        else:
            op["state"] = "gewiss"
        return {"pages": [page(ops=[op])]}

    env.gateway.script = script
    env.settings.concurrency = 1
    items = (await env.client.claim(10, source_ids=[sid]))["items"]
    await env.worker.process(items[0])
    st = await env.stage(sid)
    assert st["state"] == "failed" and st["attempts"] == 1 and "Wiki-Ingest abgelehnt" in st["last_error"]
    assert git(env.repo, "rev-parse", "HEAD") == head and env.page_texts() == {}


async def test_invalid_page_link_not_written(env):  # AK-18
    await env.document()
    env.gateway.script = lambda req: {"pages": [page(ops=[add("Siehe [Konto](page:p-zzzzzzzzzz)", processed_id(req))])]}
    await env.run()
    text = next(iter(env.page_texts().values()))
    assert "p-zzzzzzzzzz" not in text and "Siehe Konto" in text


async def test_ingest_without_json_fails_with_backoff(env):  # AK-41
    sid = await env.document()
    head = git(env.repo, "rev-parse", "HEAD")
    env.gateway.script = lambda req: "das ist kein JSON"
    await env.run()
    st = await env.stage(sid)
    assert st["state"] == "failed" and st["attempts"] == 1 and st["next_retry_at"]
    assert git(env.repo, "rev-parse", "HEAD") == head
    assert len(env.gateway.calls) == 2  # one immediate second try


async def test_timeout_fails_and_fifth_failure_is_permanent(env):  # AK-41
    sid = await env.document()
    env.gateway.slow = True
    for n in range(5):
        items = (await env.client.claim(1, source_ids=[sid]))["items"]
        assert items, n
        await env.worker.process(items[0])
        async with env.pool.acquire() as con:
            await con.execute("UPDATE alice.source_stages SET next_retry_at = NOW() - interval '1 s' "
                              "WHERE source_id = $1 AND stage = 'wiki' AND state = 'failed'", sid)
    st = await env.stage(sid)
    assert st["state"] == "failed_permanent" and "Zeitüberschreitung" in st["last_error"]


async def test_all_seven_states_and_contradiction(env):  # AK-58, AK-59, AK-21, AK-60
    a = await env.document(title="Vertrag Dezember", content="Kündigungsfrist 3 Monate, 30 EUR\n")
    env.gateway.script = lambda req: {"pages": [page(type="contract", title="Stromvertrag", ops=[
        add("Kündigungsfrist 3 Monate", processed_id(req)), add("Preis 30 EUR/Monat", processed_id(req), date="2025-12")])]}
    await env.run()
    st = await env.stage(a)
    assert st["state"] == "done", st
    ids = stmt_ids(env, "Stromvertrag")
    b = await env.document(title="Vertrag Januar", content="Kündigungsfrist 1 Monat, 35 EUR\n")
    pg = await page_by_title(env, "Stromvertrag")

    def script(req):
        src = processed_id(req)
        return {"pages": [page(id=pg.id, type=None, title="", ops=[
            add("Preis 35 EUR/Monat", src, date="2026-01", ref="neu"),
            {"op": "mark", "statement": ids["Preis 30 EUR/Monat"], "state": "outdated", "by": "neu"},
            add(f"Quelle {a} nennt 3 Monate, Quelle {b} nennt 1 Monat; nicht aufgelöst", [a, b],
                state="contradiction"),
            {"op": "mark", "statement": ids["Kündigungsfrist 3 Monate"], "state": "contradiction"},
            add("Kündigungsfrist 1 Monat", src, state="contradiction"),
            add("Synthese aus beiden", [a, b], state="synthesis"),
            add("Vermutlich Preiserhöhung", src, state="interpretation"),
            add("Ist das Sonderkonditionen?", src, state="hypothesis"),
            add("Wann endet der Vertrag?", src, state="open_question"),
        ])]}

    env.gateway.script = script
    await env.run()
    pg = await page_by_title(env, "Stromvertrag")
    states = {s.text: s.state for s in pg.statements()}
    assert states["Preis 30 EUR/Monat"] == "outdated" and states["Preis 35 EUR/Monat"] == "fact"
    assert states["Kündigungsfrist 3 Monate"] == "contradiction"  # nothing removed (AK-59)
    assert {"fact", "synthesis", "interpretation", "hypothesis", "open_question", "contradiction", "outdated"} <= set(states.values())
    old = next(s for s in pg.statements() if s.text == "Preis 30 EUR/Monat")
    new = next(s for s in pg.statements() if s.text == "Preis 35 EUR/Monat")
    assert old.by == new.id and old.date == "2025-12" and old.sources == [a] and new.sources == [b]
    text = (env.repo / pg.path).read_text()
    assert "**Veraltet:** Preis 30 EUR/Monat" in text and "state=contradiction" in text


async def test_cannot_delete_foreign_statement(env):  # AK-61
    await env.document(title="A")
    env.gateway.script = simple("Aussage von A")
    await env.run()
    pg = await page_by_title(env, "Stadtwerke Musterstadt GmbH")
    sid = next(pg.statements()).id
    b = await env.document(title="B")
    env.gateway.script = lambda req: {"pages": [page(id=pg.id, ops=[{"op": "remove", "statement": sid}])]}
    await env.run()
    assert (await env.stage(b))["state"] == "failed"
    assert [s.text for s in (await page_by_title(env, pg.title)).statements()] == ["Aussage von A"]


async def test_page_with_300_sources_keeps_all_links(env):  # AK-20
    srcs = []
    for i in range(300):
        srcs.append("%012x" % (0x100000000000 + i))
    org = P.Page("p-abcdefghij", "organization", "Große Firma", [], [P.Section("Chronik", [
        P.Statement(f"{i:08x}", f"Rechnung {i}", [s]) for i, s in enumerate(srcs)])], "")
    org.path = P.file_path(org)
    await env.client.commit({org.path: org.render()}, "test: big page")
    sid = await env.document(title="Nummer 301", content="Rechnung der Großen Firma, Große Firma\n")
    seen = {}

    def script(req):
        seen["user"] = req["user"]
        return {"pages": [page(id=org.id, type=None, title="", ops=[add("Rechnung 301", processed_id(req))])]}

    env.gateway.script = script
    await env.run()
    assert (await env.stage(sid))["state"] == "done", await env.stage(sid)
    assert "not shown" in seen["user"]  # the shown part is limited, the page is not rewritten
    pg = await page_by_title(env, "Große Firma")
    assert set(srcs) <= set(pg.sources) and sid in pg.sources and len(pg.sources) == 301


async def test_securities_and_depots(env):  # AK-22, AK-24
    d1 = await env.document(title="Depot 1")
    env.gateway.script = lambda req: {"pages": [page(type="account", title="Depot Eins", ops=[add("Depot bei Bank X", processed_id(req))])]}
    await env.run()
    depot = await page_by_title(env, "Depot Eins")
    buy = await env.document(title="Kauf", content="Kauf 10 Stück DE0000000000\n")
    env.gateway.script = lambda req: {"pages": [
        page("w", type="security", title="Beispiel AG", aliases=["DE0000000000"],
             ops=[add(f"Depot: [Depot Eins](page:{depot.id})", processed_id(req)),
                  add("2026-01-05 Kauf 10 Stück, 500 EUR", processed_id(req), section="Chronik", date="2026-01-05")]),
        page(id=depot.id, type=None, title="", ops=[add("Enthält [Beispiel AG](page:w)", processed_id(req), section="Wertpapiere")])]}
    await env.run()
    sell = await env.document(title="Verkauf", content="Verkauf 10 Stück DE0000000000\n")
    sec = await page_by_title(env, "Beispiel AG")
    seen = {}

    def script(req):
        seen["user"] = req["user"]
        return {"pages": [page(id=sec.id, type=None, title="", ops=[add("2026-03-01 Verkauf 10 Stück, 520 EUR", processed_id(req), date="2026-03-01")])]}

    env.gateway.script = script
    await env.run()
    assert f"PAGE {sec.id}" in seen["user"]  # found over the ISIN alias
    secs = [p for p in env.store.pages.values() if p.type == "security"]
    assert len(secs) == 1 and len(list(secs[0].statements())) == 3
    depot = await page_by_title(env, "Depot Eins")
    assert f"page:{secs[0].id}" in next(s for s in depot.statements() if "Enthält" in s.text).text


# ---------------------------------------------------------------- change, deletion, return
async def test_changed_source_is_rederived(env):  # AK-28
    a = await env.document(title="A", content="Preis 30 EUR\nVertrag ABC\n")
    env.gateway.script = lambda req: {"pages": [page(ops=[add("Preis 30 EUR", processed_id(req)),
                                                           add("Vertrag ABC", processed_id(req))])]}
    await env.run()
    b = await env.document(title="B", content="Auch ABC\n")
    pg = await page_by_title(env, "Stadtwerke Musterstadt GmbH")
    ids = {s.text: s.id for s in pg.statements()}
    env.gateway.script = lambda req: {"pages": [page(id=pg.id, ops=[{"op": "cite", "statement": ids["Vertrag ABC"]}])]}
    await env.run()
    await env.edit_source(a, "Preis 30 EUR", "Preis 35 EUR")
    assert (await env.stage(a))["state"] == "pending"
    await env.stage_write(a, "classify", "document", fields={"type": "Invoice", "title": "A", "summary": "S"})
    seen = {}

    def script(req):
        seen["user"] = req["user"]
        return {"pages": [page(id=pg.id, ops=[add("Preis 35 EUR", processed_id(req))])]}

    env.gateway.script = script
    await env.run()
    pg = await page_by_title(env, "Stadtwerke Musterstadt GmbH")
    texts = {s.text: s.sources for s in pg.statements()}
    assert "Preis 30 EUR" not in texts and texts["Preis 35 EUR"] == [a]
    assert sorted(texts["Vertrag ABC"]) == sorted([b])  # the link of A is gone, B's statement stays (A's was re-derived)
    assert "Preis 30 EUR" not in seen["user"]  # the old statements of the changed source are not shown


async def test_deleted_source_is_removed_without_llm(env):  # AK-29
    a = await env.document(title="A")
    env.gateway.script = lambda req: {"pages": [page(ops=[add("nur A", processed_id(req))])]}
    await env.run()
    b = await env.document(title="B")
    pg = await page_by_title(env, "Stadtwerke Musterstadt GmbH")
    only = next(s.id for s in pg.statements())
    env.gateway.script = lambda req: {"pages": [page(id=pg.id, ops=[add("A und B", [processed_id(req), a])])]} \
        if False else {"pages": [page(id=pg.id, ops=[add("nur B", processed_id(req))])]}
    await env.run()
    pg = await page_by_title(env, "Stadtwerke Musterstadt GmbH")
    assert {s.text: s.sources for s in pg.statements()} == {"nur A": [a], "nur B": [b]}
    calls = len(env.gateway.calls)
    await env.delete(a)
    await env.run()
    assert len(env.gateway.calls) == calls  # no LLM call
    pg = await page_by_title(env, "Stadtwerke Musterstadt GmbH")
    assert [s.text for s in pg.statements()] == ["nur B"] and a not in pg.sources
    assert a not in "".join(env.page_texts().values())
    assert git(env.repo, "log", "-1", "--format=%s", "--", pg.path).startswith(f"wiki: {a}")
    assert (await env.stage(a))["state"] == "done"


async def test_deleted_before_first_ingest(env):  # EC-6
    sid = await env.document()
    await env.delete(sid)
    head = git(env.repo, "rev-parse", "HEAD")
    await env.run()
    assert env.gateway.calls == [] and git(env.repo, "rev-parse", "HEAD") == head


async def test_mail_category_change(env):  # AK-31
    imp = await env.email("Wichtige Mail")
    env.gateway.script = lambda req: {"pages": [page(ops=[add("aus Mail", processed_id(req))])]}
    await env.run()
    assert (await env.stage(imp))["state"] == "done"
    await env.edit_source(imp, "category: important", "category: promotion")
    await env.run()
    assert (await env.stage(imp))["state"] == "skipped"
    assert imp not in "".join(env.page_texts().values())
    promo = await env.email("Werbung", category="promotion")
    await env.run()
    assert (await env.stage(promo))["state"] == "skipped"
    await env.edit_source(promo, "category: promotion", "category: important")
    await env.run()
    assert (await env.stage(promo))["state"] == "done"


# ---------------------------------------------------------------- order, release, window
def set_window(env, inside: bool):
    now = datetime.now(timezone.utc).astimezone(__import__("zoneinfo").ZoneInfo(env.settings.timezone))
    start = (now - timedelta(hours=1)).strftime("%H:%M")
    end = (now + timedelta(hours=1)).strftime("%H:%M")
    env.settings.backlog_window = f"{start}-{end}" if inside else f"{end}-{(now + timedelta(hours=2)).strftime('%H:%M')}"


async def backlog_env(env):
    docs = {}
    for year in (2024, 2022, 2025):
        docs[year] = await env.document(title=f"Dok {year}", fields={"document_date": f"{year}-05-01"})
    await asyncio.sleep(0.05)
    env.worker.cutoff = datetime.now(timezone.utc)  # everything so far is backlog
    await asyncio.sleep(0.05)
    return docs


async def test_backlog_locked_by_default_new_first(env):  # AK-33, AK-34
    docs = await backlog_env(env)
    new = await env.document(title="Neu")
    order = []
    env.gateway.script = lambda req: order.append(processed_id(req))
    await env.run()
    assert order == [new]
    assert [(await env.stage(s))["state"] for s in docs.values()] == ["pending"] * 3


async def test_backlog_released_window_and_chronological(env):  # AK-35, AK-36, EC-10
    docs = await backlog_env(env)
    env.settings.backlog_released = True
    set_window(env, inside=False)
    await env.run()
    assert env.gateway.calls == []  # outside the window nothing of the backlog
    new = await env.document(title="Neu")
    order = []
    env.gateway.script = lambda req: order.append(processed_id(req))
    await env.run()
    assert order == [new]  # new sources any time
    set_window(env, inside=True)
    env.worker.backlog.built = 0
    await env.run()
    assert order[1:] == [docs[2022], docs[2024], docs[2025]]


async def test_backlog_source_without_date_sorted_by_captured(env):  # AK-36
    late = datetime(2026, 11, 20, tzinfo=timezone.utc)
    undated = await env.document(title="Ohne Datum", captured=late)
    dated = await env.document(title="Mit Datum", fields={"document_date": "2026-11-10"})
    await asyncio.sleep(0.05)
    env.worker.cutoff = datetime.now(timezone.utc)
    env.settings.backlog_released = True
    set_window(env, inside=True)
    order = []
    env.gateway.script = lambda req: order.append(processed_id(req))
    await env.run()
    assert order == [dated, undated]


async def test_single_trigger_ignores_lock_and_window(env):  # AK-37
    docs = await backlog_env(env)
    set_window(env, inside=False)
    res = await env.worker.trigger(docs[2024])
    assert res == {"started": True, "outcome": "done"}
    assert (await env.stage(docs[2024]))["state"] == "done" and (await env.stage(docs[2022]))["state"] == "pending"
    again = await env.worker.trigger(docs[2024])  # a done source can be ingested again
    assert again["started"]


async def test_backlog_uses_collective_commits(env):  # AK-38
    env.settings.batch_commits = True
    env.reg.s.batch_max_files = 500
    docs = [await env.document(title=f"Dok {i}", fields={"document_date": f"2024-01-{i + 1:02d}"}) for i in range(6)]
    await asyncio.sleep(0.05)
    env.worker.cutoff = datetime.now(timezone.utc)
    env.settings.backlog_released = True
    set_window(env, inside=True)
    env.gateway.script = lambda req: {"pages": [page(title=f"Firma {processed_id(req)}", ops=[add("x", processed_id(req))])]}
    before = len(git(env.repo, "log", "--format=%s").splitlines())
    await env.run()
    assert [(await env.stage(s))["state"] for s in docs] == ["done"] * 6
    await env.reg.flush_due(force=True)
    subjects = git(env.repo, "log", "--format=%s").splitlines()[: len(git(env.repo, "log", "--format=%s").splitlines()) - before]
    assert len(subjects) == 1 and subjects[0].startswith("rebuild: wiki 6 sources")
    assert len(env.page_texts()) == 6


async def test_long_source_in_sections(env):  # AK-39
    env.settings.source_chars = 2000
    body = "".join(f"## Abschnitt {i}\n\n{'Satz mit Inhalt. ' * 20}MARKE{i:03d}\n\n" for i in range(14))
    sid = await env.document(content=body)
    env.gateway.script = lambda req: {"pages": [page(ops=[add(re.search(r"part (\d+) of (\d+)", req["user"]).group(0), processed_id(req))])]}
    await env.run()
    assert (await env.stage(sid))["state"] == "done"
    assert len(env.gateway.calls) >= 3
    sent = "".join(c["messages"][1]["content"] for c in env.gateway.calls)
    assert all(f"MARKE{i:03d}" in sent for i in range(14))
    assert re.search(r"part 1 of (\d+)", env.gateway.calls[0]["messages"][1]["content"])
    assert len(env.page_texts()) == 1 and git(env.repo, "log", "--format=%s", "-1").startswith("wiki: " + sid)


# ---------------------------------------------------------------- errors, concurrency, hand changes
async def test_gateway_down_gives_work_back(env):  # AK-40
    sid = await env.document()
    env.gateway.down = True
    await env.worker.step(); await env.worker.wait_idle()
    st = await env.stage(sid)
    assert st["state"] == "pending" and st["attempts"] == 0
    errors, warnings = env.worker.health()
    assert any("LLM" in w for w in warnings) and not errors
    env.gateway.down = False
    env.gateway.script = simple()
    await env.run()
    assert (await env.stage(sid))["state"] == "done" and not env.worker.health()[1]


async def test_preempted_three_times_no_failed_attempt_no_pause(env):  # PROJ-154 AK-13
    sid = await env.document()
    env.gateway.script = simple()
    env.gateway.preempt = 3
    for _ in range(3):
        await env.worker.step(); await env.worker.wait_idle()
        st = await env.stage(sid)
        assert st["state"] == "pending" and st["attempts"] == 0
        assert env.worker.llm_paused_until == 0.0 and not env.worker.llm_reason
    await env.run()
    st = await env.stage(sid)
    assert st["state"] == "done" and st["attempts"] == 0
    assert env.worker.stats["preempted"] == 3


async def test_crash_before_commit_leaves_wiki_untouched(env, monkeypatch):  # AK-42
    sid = await env.document()
    env.gateway.script = simple()
    head = git(env.repo, "rev-parse", "HEAD")
    orig = env.client.commit

    async def boom(files, message, batch=False, key="wiki"):
        # the register writes the files; the crash happens after the first one (simulated by the journal)
        raise RuntimeError("crash")

    monkeypatch.setattr(env.client, "commit", boom)
    await env.worker.step(); await env.worker.wait_idle()
    assert (await env.stage(sid))["state"] == "failed"
    assert git(env.repo, "rev-parse", "HEAD") == head and git(env.repo, "status", "--porcelain") == ""
    monkeypatch.setattr(env.client, "commit", orig)
    async with env.pool.acquire() as con:
        await con.execute("UPDATE alice.source_stages SET next_retry_at = NOW() - interval '1 s' WHERE source_id = $1", sid)
    await env.run()
    assert (await env.stage(sid))["state"] == "done"


async def test_register_crash_while_writing_is_reverted(env):  # AK-42, EC-9
    sid = await env.document()
    env.gateway.script = lambda req: {"pages": [page("a", title="Firma A", ops=[add("x", processed_id(req))]),
                                                page("b", title="Firma B", ops=[add("y", processed_id(req))]),
                                                page("c", title="Firma C", ops=[add("z", processed_id(req))])]}
    head = git(env.repo, "rev-parse", "HEAD")
    calls = {"n": 0}
    real_write, real_restore = env.reg.repo.write, env.reg.repo.restore

    def crashing_write(rel, text):
        if rel.startswith("wiki/"):
            calls["n"] += 1
            if calls["n"] == 3:
                env.reg._save_journal = lambda data: None  # the dead process clears nothing either
                raise RuntimeError("power cut")
        return real_write(rel, text)

    env.reg.repo.write = crashing_write
    env.reg.repo.restore = lambda rel: None  # a dead process cleans up nothing
    await env.worker.step(); await env.worker.wait_idle()
    env.reg.repo.write, env.reg.repo.restore = real_write, real_restore
    del env.reg._save_journal
    assert git(env.repo, "status", "--porcelain", "wiki") != ""  # half written, nothing committed
    assert git(env.repo, "rev-parse", "HEAD") == head
    # restart of the register: the journal reverts what was written, no teilweise Seite is committed
    await env.reg.wiki_recover()
    assert git(env.repo, "rev-parse", "HEAD") == head and git(env.repo, "status", "--porcelain", "wiki") == ""
    assert env.page_texts() == {}
    await env.reg.scan()
    assert git(env.repo, "rev-parse", "HEAD") == head
    async with env.pool.acquire() as con:
        await con.execute("UPDATE alice.source_stages SET next_retry_at = NOW() - interval '1 s' WHERE source_id = $1", sid)
    await env.run()
    assert (await env.stage(sid))["state"] == "done" and len(env.page_texts()) == 3


async def test_locked_markdown_not_ingested(env):  # AK-43
    sid = await env.document()
    path = env.repo / (await env.reg.get_source(sid))["path"]
    path.write_text(path.read_text().replace("kind: document", "kind: [kaputt", 1))
    await env.reg.scan()
    head = git(env.repo, "rev-parse", "HEAD")
    await env.run()
    assert env.gateway.calls == [] and git(env.repo, "rev-parse", "HEAD") == head


async def test_broken_page_not_overwritten(env):  # AK-44
    await env.document(title="A")
    env.gateway.script = simple("erste Aussage")
    await env.run()
    pg = await page_by_title(env, "Stadtwerke Musterstadt GmbH")
    path = env.repo / pg.path
    path.write_text(path.read_text().replace("type: organization", "type: [kaputt", 1))
    broken = path.read_text()
    b = await env.document(title="B")
    env.gateway.script = lambda req: {"pages": [page(title="Stadtwerke Musterstadt GmbH", ops=[add("zweite", processed_id(req))])]}
    await env.run()
    st = await env.stage(b)
    assert st["state"] == "failed" and pg.path in st["last_error"]
    assert path.read_text() == broken and len(env.wiki_files()) == len(set(env.wiki_files()))
    assert not any("Stadtwerke" in f and f != pg.path for f in env.wiki_files())


async def test_two_ingests_in_parallel_same_page(env):  # AK-45
    env.settings.concurrency = 2
    a = await env.document(title="A")
    b = await env.document(title="B")
    barrier = {"n": 0}
    pg_id = "p-abcdefghij"
    org = P.Page(pg_id, "organization", "Stadtwerke Musterstadt GmbH", [], [P.Section("Chronik", [])], "")
    org.sections[0].items.append(P.Statement("00000000", "Altbestand", ["c" * 12]))
    org.path = P.file_path(org)
    await env.client.commit({org.path: org.render()}, "test: page")
    release = asyncio.Event()
    real_ask = env.llm.ask

    async def slow_ask(system, user):
        barrier["n"] += 1
        if barrier["n"] >= 2:
            release.set()
        await release.wait()  # both LLM calls are in flight before either commits
        return await real_ask(system, user)

    env.llm.ask = slow_ask
    env.gateway.script = lambda req: {"pages": [page(id=pg_id, type=None, title="", ops=[add("Aussage " + processed_id(req), processed_id(req))])]}
    await env.worker.step(); await env.worker.wait_idle()
    pg = await page_by_title(env, "Stadtwerke Musterstadt GmbH")
    assert sorted(s.text for s in pg.statements()) == sorted(["Altbestand", f"Aussage {a}", f"Aussage {b}"])
    log = git(env.repo, "log", "--format=%s", "--", pg.path).splitlines()
    assert {l.split()[1] for l in log[:2]} == {a, b}
    for sid in (a, b):
        files = git(env.repo, "show", "--name-only", "--format=", git(env.repo, "log", "--format=%H", "-1", f"--grep=wiki: {sid}").strip()).split()
        assert pg.path in files


async def test_hand_changes_are_committed_not_protected(env):  # AK-46
    sid = await env.document()
    env.gateway.script = simple("erste Aussage")
    await env.run()
    pg = await page_by_title(env, "Stadtwerke Musterstadt GmbH")
    (env.repo / pg.path).write_text((env.repo / pg.path).read_text() + "\nEine Notiz von Hand.\n")
    await env.reg.scan()
    assert git(env.repo, "status", "--porcelain", "wiki") == ""
    assert env.commits(pg.path)[0].startswith("Alice Hand-Korrektur|manual:")
    assert (await env.stage(sid))["state"] == "done"
    assert (await env.reg.read_document(sid))["frontmatter"]["manual"] == []
    b = await env.document(title="B")
    env.gateway.script = lambda req: {"pages": [page(id=pg.id, type=None, title="", ops=[add("zweite", processed_id(req))])]}
    await env.run()
    pg = await page_by_title(env, "Stadtwerke Musterstadt GmbH")
    assert "Eine Notiz von Hand." in (env.repo / pg.path).read_text()  # free lines survive, but are not protected
    (env.repo / pg.path).unlink()  # EC-8
    await env.reg.scan()
    assert env.commits(pg.path)[0].startswith("Alice Hand-Korrektur|manual:")
    await env.document(title="C")
    env.gateway.script = simple("neu angelegt")
    await env.run()
    assert len(env.page_texts()) == 1


async def test_schema_hand_change_and_pause(env):  # AK-54, AK-55, AK-56
    await env.document(title="A")
    env.gateway.script = simple()
    await env.run()
    pages_before = env.page_texts()
    schema = env.repo / "wiki/SCHEMA.md"
    schema.write_text(schema.read_text() + "\n## 13. Eigene Regel\nImmer höflich.\n")
    sid = await env.document(title="B")
    await env.reg.scan()
    assert env.commits("wiki/SCHEMA.md")[0].startswith("Alice Hand-Korrektur|manual: wiki/SCHEMA.md")
    assert env.page_texts() == pages_before
    await env.run()
    assert "Immer höflich." in env.gateway.calls[-1]["messages"][0]["content"]
    assert (await env.stage(sid))["state"] == "done"
    # restart does not overwrite it
    await env.store.refresh()
    env.store.blobs.pop("wiki/SCHEMA.md", None) if False else None
    assert "wiki/SCHEMA.md" not in env.store.structure_files()
    assert "Immer höflich." in schema.read_text()
    # empty SCHEMA: pause without failed attempt, unhealthy with reason; repair continues
    schema.write_text("  \n")
    c = await env.document(title="C")
    calls = len(env.gateway.calls)
    await env.worker.step(); await env.worker.wait_idle()
    st = await env.stage(c)
    assert st["state"] == "pending" and st["attempts"] == 0 and len(env.gateway.calls) == calls
    errors, _ = env.worker.health()
    assert any("SCHEMA.md" in e for e in errors)
    schema.write_text("# Neue Regeln\nBitte kurz.\n")
    await env.run()
    assert (await env.stage(c))["state"] == "done" and not env.worker.health()[0]


async def test_rebuild_reset_keeps_schema_and_readme(env):  # AK-47, AK-48
    sid = await env.document()
    env.gateway.script = simple()
    await env.run()
    schema = (env.repo / "wiki/SCHEMA.md").read_text()
    res = await env.worker.reset()
    assert res["removed"] >= 1
    assert env.page_texts() == {} and (env.repo / "wiki/SCHEMA.md").read_text() == schema
    assert "wiki/README.md" in env.wiki_files() and "wiki/organizations/index.md" in env.wiki_files()
    assert git(env.repo, "log", "--format=%an|%s", "-5").count("wiki: reset for rebuild") == 1


async def test_source_changed_during_ingest_is_dropped(env):  # EC-5
    sid = await env.document()
    real = env.llm.ask

    async def ask(system, user):
        out = await real(system, user)
        await env.edit_source(sid, "Text", "Neuer Text")  # hand correction takes the claim back
        return out

    env.llm.ask = ask
    env.worker.s.heartbeat_seconds = 0.01
    env.gateway.script = simple()
    items = (await env.client.claim(1, source_ids=[sid]))["items"]
    task = asyncio.create_task(env.worker.process(items[0], {}))
    await asyncio.sleep(0)
    await task
    env.llm.ask = real
    assert (await env.stage(sid))["state"] == "pending"
    await env.stage_write(sid, "classify", "document", fields={"type": "Invoice", "title": "T", "summary": "S"})
    await env.run()
    assert (await env.stage(sid))["state"] == "done"


# ---------------------------------------------------------------- #33: identifiers, depot links, masking
IBAN_A, IBAN_B = "DE89 3704 0044 0532 0130 00", "DE89370400440532013000"


async def test_same_identifier_same_page_despite_name_and_spelling(env):  # AK-16, AK-22, EC-3
    await env.document(title="Auszug 2015", content=f"Extra-Konto, IBAN {IBAN_A}\n")
    env.gateway.script = lambda req: {"pages": [page(type="account", title=f"Extra-Konto {IBAN_A}",
                                                      aliases=[IBAN_A],
                                                      ops=[add(f"Konto mit IBAN {IBAN_A}", processed_id(req))])]}
    await env.run()
    acc = await page_by_title(env, "Extra-Konto …3000")
    seen = {}
    await env.document(title="Auszug 2017", content=f"Tagesgeld, IBAN {IBAN_B}\n")

    def script(req):
        seen["user"] = req["user"]
        return {"pages": [page(type="account", title="Tagesgeldkonto", ops=[add("Saldo 5 EUR", processed_id(req))],
                               **{})]}

    env.gateway.script = script
    await env.run()
    assert f"PAGE {acc.id}" in seen["user"]  # found over the identifier although name and spelling differ
    accounts = [p for p in env.store.pages.values() if p.type == "account"]
    assert len(accounts) == 1 and "Tagesgeldkonto" in accounts[0].aliases
    assert accounts[0].title == "Extra-Konto …3000" and len(list(accounts[0].statements())) == 2
    for text in env.page_texts().values():  # AK: nothing in clear text, the identifier stays machine readable
        assert "3704" not in text and "0532" not in text
    assert any(i.startswith("iban:") for i in accounts[0].idents)


async def test_security_same_isin_new_fund_name(env):  # EC-3
    await env.document(title="Kauf", content="Kauf Lyxor Fonds LU2082999306\n")
    env.gateway.script = lambda req: {"pages": [page(type="security", title="Lyxor Fonds",
                                                      ops=[add("Kauf 10 Stück", processed_id(req))])]}
    await env.run()
    await env.document(title="Bestand", content="MUL-Amundi Fonds LU2082999306 10 Stück\n")
    env.gateway.script = lambda req: {"pages": [{**page(type="security", title="MUL-Amundi Fonds",
                                                        ops=[add("Bestand 10 Stück", processed_id(req))]),
                                                 "identifiers": [{"kind": "isin", "value": "LU2082999306"}]}]}
    await env.run()
    secs = [p for p in env.store.pages.values() if p.type == "security"]
    assert len(secs) == 1 and secs[0].idents == ["isin:LU2082999306"] and "MUL-Amundi Fonds" in secs[0].aliases


async def test_invented_identifier_is_not_stored(env):
    await env.document(title="Kauf", content="Kauf Fonds ohne Kennung\n")
    env.gateway.script = lambda req: {"pages": [{**page(type="security", title="Fonds",
                                                        ops=[add("Kauf", processed_id(req))]),
                                                 "identifiers": [{"kind": "isin", "value": "LU2082999306"}]}]}
    await env.run()
    assert next(p for p in env.store.pages.values() if p.type == "security").idents == []


async def test_depot_and_securities_are_linked_both_ways(env):  # AK-22, AK-24
    depot_text = "Depotauszug Depot Nr. 1234567890\nBASF DE000BASF111 10 Stück\nSAP DE0007164600 5 Stück\n"
    await env.document(title="Kostenaufstellung", content="Direkt-Depot Nr. 1234567890\n")
    env.gateway.script = lambda req: {"pages": [page(type="account", title="Direkt-Depot",
                                                      ops=[add("Depot bei Bank X, Nr. 1234567890", processed_id(req))])]}
    await env.run()
    await env.document(title="Depotauszug 06/2026", content=depot_text)
    env.gateway.script = lambda req: {"pages": [
        page(type="security", title="BASF SE", ops=[add("10 Stück", processed_id(req), section="Bestand")]),
        page(type="security", title="SAP SE", ops=[add("5 Stück", processed_id(req), section="Bestand")])]}
    await env.run()
    pages = {p.title: p for p in env.store.pages.values()}
    depot = pages["Direkt-Depot"]
    for name in ("BASF SE", "SAP SE"):
        sec = pages[name]
        assert any(f"(page:{depot.id})" in s.text for s in sec.statements())
        assert any(f"(page:{sec.id})" in s.text for s in depot.statements())
    assert len(depot.sources) == 2  # the depot page names the depot statement source, too
    # link written once, not duplicated by a repeated ingest of the same source
    assert sum(f"(page:{pages['BASF SE'].id})" in s.text for s in depot.statements()) == 1


async def test_non_latin_title_replaced_by_latin_alias(env):
    await env.document(title="Rechnung", content="华为技术有限公司 Rechnung\n")
    env.gateway.script = lambda req: {"pages": [page(title="华为技术有限公司", aliases=["Huawei Jishu"],
                                                      ops=[add("Lieferant", processed_id(req))])]}
    await env.run()
    pg = next(iter(env.store.pages.values()))
    assert pg.title == "Huawei Jishu" and "华为技术有限公司" in pg.aliases
    assert any("huawei-jishu" in p for p in env.page_texts())


async def test_non_latin_title_without_alias_is_rejected(env):
    await env.document(title="Rechnung", content="华为技术有限公司 Rechnung\n")
    env.gateway.script = lambda req: {"pages": [page(title="华为技术有限公司",
                                                      ops=[add("Lieferant", processed_id(req))])]}
    await env.run()
    assert not env.page_texts()


async def test_outdated_pointing_to_itself_is_rejected(env):
    await env.document(title="Bestand A", content="Fonds 10\n")
    env.gateway.script = simple("Bestand 10", title="Fonds X")
    await env.run()
    fonds = await page_by_title(env, "Fonds X")
    sid = next(fonds.statements()).id
    await env.document(title="Bestand B", content="Fonds 12\n")
    env.gateway.script = lambda req: {"pages": [page(id=fonds.id, type=None, title="", ops=[
        add("Bestand 12", processed_id(req)),
        {"op": "mark", "statement": sid, "state": "outdated", "by": sid}])]}
    await env.run()
    assert len((await page_by_title(env, "Fonds X")).sources) == 1  # nothing written
