"""Nightly wiki lint (PROJ-130) against the real register (throwaway PostgreSQL, temporary git repo) and a
fake LLM gateway. Pages are written directly through the register; sources are real register entries."""
import asyncio
import json
import pathlib
import re
import time
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from app import lintmech as M
from app import pages as P
from app.lint import AlreadyRunning, LintScheduler, LintState, Linter
from app.llm import LlmClient
from app.registry import RegistryUnavailable
from app.store import WikiStore

from .conftest import FakeGateway, git

pytestmark = pytest.mark.asyncio


class Clock:
    def __init__(self):
        self.t = 1000.0
        self.wall = datetime(2026, 12, 3, 0, 29, tzinfo=timezone(timedelta(hours=1)))

    def mono(self):
        return self.t

    def now(self):
        return self.wall + timedelta(seconds=self.t - 1000)


def key_id(key):
    return "p-" + key.ljust(10, "0")


def mk(type_, title, stmts, key=None, idents=(), aliases=()):
    """stmts: (text, [sources], state, date) with state and date optional; ids are derived from the key."""
    key = key or re.sub(r"[^a-z0-9]", "", title.lower())[:8]
    page = P.Page(key_id(key), type_, title, list(aliases), [], "", "", {}, list(idents))
    sec = page.section("Chronik")
    for i, st in enumerate(stmts):
        text, srcs, state, date = (list(st) + [None, None])[:4]
        sec.items.append(P.Statement(f"{key[:4].ljust(4, '0')}s{i:03d}", text, list(srcs), state or "fact", date))
    return page


def sid(page, i=0):
    return f"{page.id[2:6]}s{i:03d}"


async def put(env, *pages, raw=None):
    files = dict(raw or {})
    allp = {**env.store.pages, **{p.id: p for p in pages}}
    for p in pages:
        p.path = P.file_path(p)
        files[p.path] = p.render()
    for kind in ("start", *P.TYPES):
        path, text = P.render_index(kind, list(allp.values()), "de")
        files[path] = text
    await env.client.commit(files, "test: pages")
    await env.store.refresh()


@pytest.fixture
async def lint(env):
    gw = FakeGateway()
    clock = Clock()
    async with env.pool.acquire() as con:
        await con.execute("TRUNCATE alice.wiki_lint_pages")
        await con.execute("DELETE FROM alice.wiki_lint_state")
        await con.execute("DELETE FROM alice.rebuild_runs")
    llm = LlmClient("http://gw", "lint-key", "", 600, 1000,
                    client=httpx.AsyncClient(transport=httpx.MockTransport(gw.handler), base_url="http://gw",
                                             timeout=600))
    lt = Linter(env.settings, env.store, env.client, llm, LintState(env.state), mono=clock.mono, now=clock.now)
    lt.gw, lt.clock, lt.env = gw, clock, env
    yield lt
    await llm.close()


def messages(env):
    return git(env.repo, "log", "--format=%an|%s").splitlines()


def lint_commits(env):
    return [m for m in messages(env) if "|wiki-lint:" in m]


def text_of(env, page_id):
    p = env.store.pages[page_id]
    return (env.repo / p.path).read_text()


def report(env):
    return (env.repo / "wiki/LINT.md").read_text()


def group_ids(req):
    return re.findall(r"^PAGE (p-[a-z0-9]+)", req["user"], re.M)


# ================================================================ class 1
async def test_broken_links_sources_and_sources_field(env, lint):
    q1, q3 = await env.register("q1"), await env.register("q3")
    q2 = "zzzzzzzzzzzz"  # not in the register
    await env.delete(q3)
    other = mk("organization", "Gegenstelle", [("Text", [q1])], key="geg")
    a = mk("organization", "Stadtwerke", [
        (f"Strom, siehe [Vertrag](page:p-nichtda000) und [Gegenstelle](page:{other.id})", [q1, q2]),
        ("Nur geloescht", [q3]), ("Bleibt", [q1])], key="sw")
    await put(env, a, other)
    # frontmatter sources do not match the links (AK-10)
    path = env.repo / env.store.pages[a.id].path
    path.write_text(path.read_text().replace("sources:\n- " + q1, "sources:\n- " + q1 + "\n- aaaaaaaaaaaa", 1))
    await env.client.tree()
    await env.store.refresh()
    await lint.run(mechanical_only=True)
    text = text_of(env, a.id)
    assert "Strom, siehe Vertrag und [Gegenstelle]" in text and "p-nichtda000" not in text  # AK-8
    assert "Nur geloescht" not in text and "Bleibt" in text  # AK-9
    assert q2 not in text and q3 not in text and "aaaaaaaaaaaa" not in text  # q2 unknown → no `sources` any more
    fm = P.split_frontmatter(text)[0]
    assert fm["sources"] == [q1]  # AK-10
    assert "Stadtwerke" in report(env) and "wiki-lint" in messages(env)[0]
    assert env.gateway.calls == [] and lint.gw.calls == []


async def test_index_and_empty_pages(env, lint):
    q = await env.register()
    empty = mk("topic", "Leer", [], key="leer")
    b = mk("topic", "Verlinkt", [(f"Siehe [Leer](page:{empty.id})", [q])], key="verl")
    await put(env, empty, b)
    (env.repo / "wiki/topics/index.md").write_text("---\ntype: index\nid: idx-topic\ntitle: Themen\nschema: 1\n---\n"
                                                    "# Themen\n\n- [Alt](page:p-weg0000000)\n")
    await lint.run(mechanical_only=True)
    assert empty.id not in env.store.pages  # AK-12
    assert "Siehe Leer" in text_of(env, b.id)
    index = (env.repo / "wiki/topics/index.md").read_text()
    assert f"[Verlinkt](page:{b.id})" in index and "Alt" not in index and "Leer" not in index  # AK-11
    assert "Siehe Leer" in text_of(env, b.id)
    assert "Leere Seiten gelöscht" in report(env)


async def test_merge_by_ident(env, lint):
    qs = [await env.register(f"q{i}") for i in range(7)]
    x = mk("security", "Fonds Alpha", [(f"S{i}", [qs[i]]) for i in range(5)], key="x", idents=["isin:LU0000000001"],
           aliases=["Alpha"])
    y = mk("security", "Fonds Alpha Neu", [("Y1", [qs[5]]), ("Y2", [qs[6]]), ("S0", [qs[6]])], key="y",
           idents=["isin:LU0000000001", "wkn:ABC123"], aliases=["Beta"])
    y.extra["merged_ids"] = ["p-fruehere00"]
    z = mk("topic", "Wertpapiere", [(f"Fonds [Neu](page:{y.id}) und [alt](page:p-fruehere00)", [qs[0]])], key="z")
    account = mk("account", "Konto", [("K", [qs[0]])], key="k", idents=["isin:LU0000000001"])  # other type (AK-15)
    await put(env, x, y, z, account)
    await lint.run(mechanical_only=True)
    pages = env.store.pages
    assert x.id in pages and y.id not in pages and account.id in pages  # AK-13, AK-15
    win = pages[x.id]
    assert {st.text for st in win.statements()} == {*(f"S{i}" for i in range(5)), "Y1", "Y2"}  # S0 combined (EC-3)
    assert set(win.sources) == set(qs)
    assert set(win.aliases) >= {"Alpha", "Beta", "Fonds Alpha Neu"}
    assert win.extra["merged_ids"] == sorted([y.id, "p-fruehere00"])
    assert "wkn:ABC123" in win.idents
    assert f"[Neu](page:{x.id})" in text_of(env, z.id) and f"[alt](page:{x.id})" in text_of(env, z.id)
    assert len([m for m in lint_commits(env) if "repairs" in m]) == 1
    assert lint.gw.calls == []  # no LLM


async def test_merge_equal_sources_keeps_older_and_three_pages(env, lint):
    q1, q2, q3 = await env.register(), await env.register(), await env.register()
    newer = mk("security", "Neu", [("N", [q2])], key="aaa", idents=["isin:LU0000000002"])
    older = mk("security", "Alt", [("A", [q1])], key="zzz", idents=["isin:LU0000000002"])
    third = mk("security", "Dritte", [("D", [q3, q2])], key="mmm", idents=["isin:LU0000000002"])
    third.sections[0].items[0].sources = [q3]
    await put(env, newer, older, third)
    await lint.run(mechanical_only=True)
    assert list(p for p in env.store.pages) == [older.id]  # AK-14: same count → the older source wins
    assert set(env.store.pages[older.id].extra["merged_ids"]) == {newer.id, third.id}  # AK-16


async def test_ingest_after_merge_extends_remaining_page(env, lint):
    q1 = await env.register()
    x = mk("security", "Fonds Alpha", [("S", [q1])], key="x", idents=["isin:LU2082999306"])
    y = mk("security", "Fonds Alpha Dublette", [("T", [q1])], key="y", idents=["isin:LU2082999306"])
    await put(env, x, y)
    await lint.run(mechanical_only=True)
    sid_ = await env.document(content="Kauf Fonds LU2082999306 am 3.1.", title="Abrechnung")
    env.gateway.script = lambda req: {"pages": [{"page": None, "ref": "n", "type": "security", "title": "Fonds Alpha Umbenannt",
        "identifiers": [{"kind": "isin", "value": "LU2082999306"}],
        "operations": [{"op": "add", "section": "Chronik", "text": "Kauf", "sources": [sid_]}]}]}
    await env.run()
    secs = [p for p in env.store.pages.values() if p.type == "security"]
    assert [p.id for p in secs] == [x.id] and any(st.text == "Kauf" for st in secs[0].statements())  # AK-18


async def test_broken_pages_are_not_touched(env, lint):
    q = await env.register()
    good = mk("topic", "Gut", [("Text", [q])], key="gut")
    sourceless = mk("topic", "Ohne Quelle", [("Mit", [q])], key="oq")
    bad_text = "---\ntype: topic\nid: p-kaputt0000\n---\nkein titel"
    await put(env, good, sourceless, raw={"wiki/topics/kaputt-kaputt0000.md": bad_text})
    p = env.repo / env.store.pages[sourceless.id].path
    p.write_text(p.read_text() + "- Aussage ohne Quelle [Tot](page:p-weg0000000) <!-- s=abcd1234 state=fact -->\n")
    before = p.read_text()
    await env.store.refresh()
    await lint.run(mechanical_only=True)
    assert p.read_text() == before and (env.repo / "wiki/topics/kaputt-kaputt0000.md").read_text() == bad_text  # AK-19
    rep = report(env)
    assert "kaputt-kaputt0000.md" in rep and "Ohne Quelle" in rep


async def test_report_without_work_and_not_a_page(env, lint):
    await lint.run()  # EC-9: empty wiki
    rep = report(env)
    assert "Nichts zu tun." in rep and "Wiki-Lint-Bericht" in rep
    assert "LINT" not in "".join((env.repo / f).read_text() for f in env.wiki_files() if f.endswith("index.md"))  # AK-34
    await env.store.refresh()
    assert not env.store.broken and "wiki/LINT.md" in env.store.texts


class FakeTree:
    def __init__(self, files):
        self.files, self.committed = files, {}

    async def tree(self):
        return {"files": {p: str(hash(t)) for p, t in self.files.items()}}

    async def read_files(self, paths):
        return {p: self.files.get(p) for p in paths}

    async def commit(self, files, message, **kw):
        self.committed = files
        return {"commit": "x"}


class FakeState:
    async def sources(self, ids):
        return {i: M.SourceInfo(False, i, 1.0) for i in ids}

    async def rebuild_from_wiki(self):
        return False


async def test_mechanical_part_scales_to_20000_pages():  # AK-20
    files = {}
    for n in range(20000):
        key = f"{n:010d}"
        page = mk("topic", f"Thema {n}", [(f"Aussage [Nachbar](page:p-{(n + 1) % 20000:010d}) und [weg](page:p-x{n:09d})",
                                          [f"{n % 500:012d}"])], key=key)
        page.id = f"p-{n:010d}"
        page.path = P.file_path(page)
        files[page.path] = page.render()
    reg = FakeTree(files)
    store = WikiStore(reg, "de")
    started = time.monotonic()
    await store.refresh()
    sources = {f"{i:012d}": M.SourceInfo(False, "t", 1.0) for i in range(500)}
    res = await M.mechanical(store, sources, "de")
    elapsed = time.monotonic() - started
    assert len(res.final) == 20000 and sum(res.fixes.page_links.values()) == 20000
    assert elapsed < 600, elapsed


# ================================================================ class 2
async def three_pages(env):
    q = await env.register("gemeinsam")
    qa, qb = await env.register("A"), await env.register("B")
    vertrag = mk("contract", "Vertrag Strom", [("Kündigungsfrist 3 Monate", [q, qa], None, "2025-12")], key="vs")
    werke = mk("organization", "Stadtwerke", [("Kündigungsfrist 1 Monat", [q, qb], None, "2026-01")], key="sw")
    await put(env, vertrag, werke)
    return q, qa, qb, vertrag, werke


async def test_contradiction_marked_on_both_sides(env, lint):
    q, qa, qb, vertrag, werke = await three_pages(env)
    lint.gw.script = lambda req: {"pages": [{"page": vertrag.id, "operations": [
        {"op": "mark", "statement": sid(vertrag), "state": "contradiction",
         "with": [{"page": werke.id, "statement": sid(werke)}]}]}]}
    await lint.run()
    v, w = env.store.pages[vertrag.id], env.store.pages[werke.id]
    sv, sw = v.stmt(sid(vertrag)), w.stmt(sid(werke))
    assert sv.state == sw.state == "contradiction"  # AK-21
    assert sv.text.startswith("Kündigungsfrist 3 Monate") and f"(page:{werke.id})" in sv.text
    assert qb in sv.sources and qa in sw.sources and f"(page:{vertrag.id})" in sw.text
    assert len(list(v.statements())) == 1 and len(list(w.statements())) == 1
    assert "Neue Widersprüche (2)" in report(env)  # AK-30


async def test_outdated_marked(env, lint):
    q, qa, qb, vertrag, werke = await three_pages(env)
    lint.gw.script = lambda req: {"pages": [{"page": vertrag.id, "operations": [
        {"op": "mark", "statement": sid(vertrag), "state": "outdated", "with": [{"page": werke.id, "statement": sid(werke)}]}]}]}
    await lint.run()
    assert env.store.pages[vertrag.id].stmt(sid(vertrag)).state == "outdated"  # AK-22
    assert env.store.pages[werke.id].stmt(sid(werke)).state == "fact"
    assert "Neu als veraltet markiert (1)" in report(env)


async def test_crossref_with_common_source_and_orphans(env, lint):
    q = await env.register("gemeinsam")
    a = mk("topic", "Seite A", [("A", [q])], key="a")
    b = mk("topic", "Seite B", [("B", [q])], key="b")
    c = mk("topic", "Allein", [("C", [await env.register("einzeln")])], key="c")
    await put(env, a, b, c)

    def script(req):
        ids = group_ids(req)
        if a.id in ids and b.id in ids:
            return {"pages": [{"page": a.id, "operations": [{"op": "add", "section": "Verwandte Seiten",
                    "text": f"Siehe [Seite B](page:{b.id})", "sources": [q]}]}]}
        return None
    lint.gw.script = script
    await lint.run()
    pa = env.store.pages[a.id]
    link = [st for st in pa.statements() if f"(page:{b.id})" in st.text]
    assert link and link[0].sources == [q] and any(s.name == "Verwandte Seiten" for s in pa.sections)  # AK-23
    rep = report(env)
    assert "Verwaiste Seiten" in rep and f"(page:{c.id})" in rep and f"(page:{a.id})" in rep.split("Verwaiste")[1]  # AK-25


@pytest.mark.parametrize("name", ["no_common_source", "foreign_source", "remove", "reword", "new_page", "title", "state",
                                  "format"])
async def test_rule_breaking_answers_are_discarded(env, lint, name):
    q, qa, qb, vertrag, werke = await three_pages(env)
    foreign = await env.register("fremd")
    lonely = mk("topic", "Einzeln", [("E", [await env.register("e")])], key="e")
    await put(env, lonely)
    mark = {"op": "mark", "statement": sid(vertrag), "state": "contradiction", "with": [{"page": werke.id, "statement": sid(werke)}]}
    answers = {
        "no_common_source": {"pages": [{"page": vertrag.id, "operations": [{"op": "add", "section": "x", "text": f"Siehe [E](page:{lonely.id})", "sources": [q]}]}]},
        "foreign_source": {"pages": [{"page": vertrag.id, "operations": [{**mark, "sources": [foreign]}]}]},
        "remove": {"pages": [{"page": vertrag.id, "operations": [{"op": "remove", "statement": sid(vertrag)}]}]},
        "reword": {"pages": [{"page": vertrag.id, "operations": [{**mark, "text": "Ganz anders"}]}]},
        "new_page": {"pages": [{"page": None, "type": "topic", "title": "Neu", "operations": []}]},
        "title": {"pages": [{"page": vertrag.id, "title": "Anderer Titel", "operations": []}]},
        "state": {"pages": [{"page": vertrag.id, "operations": [{**mark, "state": "fact"}]}]},
        "format": "das ist kein json",
    }
    lint.gw.script = lambda req: answers[name]
    if name == "no_common_source":  # group must contain the unrelated page: it is its own group, the answer names two groups
        lint.gw.script = lambda req: answers[name] if vertrag.id in group_ids(req) and lonely.id not in group_ids(req) else None
    before = {p: text_of(env, p) for p in (vertrag.id, werke.id)}
    await lint.run()
    assert {p: text_of(env, p) for p in before} == before  # nothing written (AK-24, 26, 27)
    rep = report(env)
    assert "Verworfene LLM-Antworten" in rep
    assert lint.last["counts"]["backlog"] >= 1  # still pending


async def test_already_marked_is_not_reported_again(env, lint):
    q, qa, qb, vertrag, werke = await three_pages(env)
    lint.gw.script = lambda req: {"pages": [{"page": vertrag.id, "operations": [
        {"op": "mark", "statement": sid(vertrag), "state": "contradiction", "with": [{"page": werke.id, "statement": sid(werke)}]}]}]}
    await lint.run()
    head = git(env.repo, "rev-parse", "HEAD").strip()
    async with env.pool.acquire() as con:
        await con.execute("TRUNCATE alice.wiki_lint_pages")  # check everything again
    await lint.run()
    assert "Neue Widersprüche" not in report(env)  # AK-28
    assert git(env.repo, "diff", "--stat", head, "HEAD", "--", "wiki/topics", "wiki/contracts", "wiki/organizations") == ""


async def test_gateway_call_properties_and_language(env, lint):
    await three_pages(env)
    env.settings.language = "en"
    lint.s = env.settings
    lint.gw.script = lambda req: None
    await lint.run()
    body, headers = lint.gw.calls[0], lint.gw.headers[0]
    assert headers["authorization"] == "Bearer lint-key"  # background key of the lint (AK-29)
    assert body["chat_template_kwargs"] == {"enable_thinking": False}
    assert lint.llm.http.timeout.read == 600
    system = body["messages"][0]["content"]
    assert (env.repo / "wiki/SCHEMA.md").read_text().strip()[:40] in system
    assert "English" in system and "Related pages" in system  # AK-33
    assert "Wiki lint report" in report(env)


async def test_groups_contain_changed_pages_only_and_first_run(env, lint):
    qs = [await env.register(f"q{i}") for i in range(10)]
    pages = [mk("topic", f"Thema {i}", [(f"T{i}", [qs[i]])], key=f"t{i}") for i in range(10)]
    await put(env, *pages)
    lint.gw.script = lambda req: None
    await lint.run()
    assert len(lint.gw.calls) == 10  # AK-7: first run, every page is pending
    lint.gw.calls.clear()
    shared = mk("topic", "Thema 3", [("T3", [qs[3]]), ("neu", [qs[4]])], key="t3")
    changed = mk("topic", "Thema 2", [("T2", [qs[2]]), ("neu", [qs[2]])], key="t2")
    await put(env, shared, changed)
    await lint.run()
    seen = [set(group_ids(c and {"user": c["messages"][1]["content"]})) for c in lint.gw.calls]
    assert seen and all(g & {pages[2].id, pages[3].id} for g in seen)  # AK-4
    assert {pages[2].id, pages[3].id} <= set().union(*seen) and pages[0].id not in set().union(*seen)
    assert any({pages[3].id, pages[4].id} <= g for g in seen)  # neighbour with a common source


async def test_budget_and_continuation(env, lint):
    qs = [await env.register(f"q{i}") for i in range(5)]
    await put(env, *[mk("topic", f"Thema {i}", [(f"T{i}", [qs[i]])], key=f"t{i}") for i in range(5)])
    env.settings.lint_budget_seconds = 150

    def script(req):
        lint.clock.t += 100
        return None
    lint.gw.script = script
    await lint.run()
    assert len(lint.gw.calls) == 2 and lint.last["status"] == "budget" and lint.last["counts"]["backlog"] == 3  # AK-5
    assert "3 ungeprüfte Seiten" in report(env)
    lint.gw.calls.clear()
    env.settings.lint_budget_seconds = 10_000
    await lint.run()
    assert len(lint.gw.calls) == 3 and lint.last["counts"]["backlog"] == 0


async def test_rebuild_from_wiki_only_mechanical(env, lint):
    await three_pages(env)
    async with env.pool.acquire() as con:
        await con.execute("INSERT INTO alice.rebuild_runs (start_stage, state, started_by) VALUES ('wiki', 'running', 't')")
    await lint.run()
    assert lint.gw.calls == [] and "übersprungen wegen Neuaufbau" in report(env)  # AK-6
    async with env.pool.acquire() as con:
        await con.execute("UPDATE alice.rebuild_runs SET state = 'done'")
    lint.gw.script = lambda req: None
    await lint.run()
    assert len(lint.gw.calls) >= 1  # still pending


async def test_ingest_removed_statement_meanwhile(env, lint):
    q, qa, qb, vertrag, werke = await three_pages(env)

    async def concurrent(req):
        pass
    answer = {"pages": [{"page": vertrag.id, "operations": [
        {"op": "mark", "statement": sid(vertrag), "state": "contradiction", "with": [{"page": werke.id, "statement": sid(werke)}]}]}]}

    def script(req):
        # an ingest removes the statement on the other page before the lint writes
        pg = env.store.pages[werke.id].copy()
        pg.sections[0].items = [mk("organization", "Stadtwerke", [("Neu", [q])], key="sw").sections[0].items[0]]
        pg.sections[0].items[0].id = "neu00001"
        pg.path = env.store.pages[werke.id].path
        (env.repo / pg.path).write_text(pg.render())
        return answer
    lint.gw.script = script
    await lint.run()
    v = env.store.pages[vertrag.id]
    assert v.stmt(sid(vertrag)).state == "contradiction"  # the rest is written
    assert env.store.pages[werke.id].stmt(sid(werke)) is None
    assert "neu00001" in text_of(env, werke.id).replace("s=neu00001", "neu00001")
    assert lint.last["counts"]["backlog"] >= 1  # AK-38: stays pending


async def test_commits_and_files(env, lint):
    q, qa, qb, vertrag, werke = await three_pages(env)
    broken = mk("topic", "Defekt", [("Text [x](page:p-weg0000000)", [q])], key="def")
    await put(env, broken)
    lint.gw.script = lambda req: {"pages": [{"page": vertrag.id, "operations": [
        {"op": "mark", "statement": sid(vertrag), "state": "outdated", "with": [{"page": werke.id, "statement": sid(werke)}]}]}]} \
        if vertrag.id in group_ids(req) and False is not None else None
    schema_before, readme = (env.repo / "wiki/SCHEMA.md").read_text(), (env.repo / "wiki/README.md").read_text()
    first = git(env.repo, "rev-parse", "HEAD").strip()
    await lint.run()
    log = git(env.repo, "log", "--format=%an|%s", f"{first}..HEAD").splitlines()
    assert all(line.startswith("Alice ETL|wiki-lint:") or "|wiki-lint:" in line for line in log), log  # AK-36
    assert len(log) >= 3 and "repairs" in log[-1] and "report" in log[0]
    changed = git(env.repo, "diff", "--name-only", first, "HEAD").splitlines()
    assert changed and all(f.startswith("wiki/") for f in changed)
    assert (env.repo / "wiki/SCHEMA.md").read_text() == schema_before  # AK-40
    assert (env.repo / "wiki/README.md").read_text() == readme and "merged_ids" in readme


async def test_crash_while_writing_a_group_leaves_no_partial_commit(env, lint):  # AK-39
    q = await env.register()
    a, b = mk("topic", "Seite A", [("A", [q])], key="a"), mk("topic", "Seite B", [("B", [q])], key="b")
    await put(env, a, b)
    lint.gw.script = lambda req: {"pages": [{"page": a.id, "operations": [
        {"op": "add", "section": "Verwandte Seiten", "text": f"Siehe [B](page:{b.id})", "sources": [q]}]}]}
    real = env.client.commit

    class Flaky:
        async def commit(self, files, message, **kw):
            if message.startswith("wiki-lint: report") or "repairs" in message:
                return await real(files, message, **kw)
            raise RuntimeError("Absturz")
    lint.registry = Flaky()
    head = git(env.repo, "rev-parse", "HEAD").strip()
    await lint.run()
    log = git(env.repo, "log", "--format=%s", f"{head}..HEAD").splitlines()
    assert not any("pages (" in m for m in log)
    assert git(env.repo, "status", "--porcelain", "--", "wiki").strip() == ""
    assert lint.last["status"] == "failed"
    async with env.pool.acquire() as con:
        assert await con.fetchval("SELECT count(*) FROM alice.wiki_lint_pages") == 0  # still pending
    lint.registry = env.client
    await lint.run()
    assert any(f"(page:{b.id})" in st.text for st in env.store.pages[a.id].statements())


async def test_gateway_down_aborts_llm_part_only(env, lint):
    q = await env.register()
    bad = mk("topic", "Defekt", [("Text [x](page:p-weg0000000)", [q])], key="def")
    await put(env, bad)
    lint.gw.down = True
    await lint.run()
    assert "Text x" in text_of(env, bad.id)  # mechanical part done and committed
    assert lint.last["status"] == "aborted" and "Abbruch" not in report(env) and "LLM-Teil abgebrochen" in report(env)  # AK-41
    assert lint.last["counts"]["backlog"] == 1
    lint.gw.down = False
    lint.gw.script = lambda req: None
    await lint.run()
    assert lint.last["status"] == "full" and lint.last["counts"]["backlog"] == 0


async def test_preempted_group_is_asked_again_not_aborted(env, lint):  # PROJ-154 AK-13
    q = await env.register()
    bad = mk("topic", "Defekt", [("Text [x](page:p-weg0000000)", [q])], key="def")
    await put(env, bad)
    lint.gw.preempt = 3
    lint.gw.script = lambda req: None
    await lint.run()
    assert lint.gw.preempted_calls == 3
    assert lint.last["status"] == "full" and lint.last["counts"]["backlog"] == 0


async def test_schema_empty_pauses_llm_part(env, lint):
    await three_pages(env)
    (env.repo / "wiki/SCHEMA.md").write_text("")
    await env.client.tree()
    await env.store.refresh()
    await lint.run()
    assert lint.gw.calls == [] and "SCHEMA.md" in report(env)  # AK-42


async def test_register_unavailable_no_commit_unhealthy_then_recovers(env, lint):
    await three_pages(env)
    head = git(env.repo, "rev-parse", "HEAD")
    real = env.client.tree

    async def down():
        raise RegistryUnavailable("Register nicht erreichbar: ConnectError")
    env.client.tree = down
    assert await lint.run() is None
    assert git(env.repo, "rev-parse", "HEAD") == head  # AK-43
    errors, _ = lint.health()
    assert errors and "Register nicht erreichbar" in errors[0]
    env.client.tree = real
    lint.gw.script = lambda req: None
    assert await lint.run() is not None and lint.health() == ([], [])


async def test_duplicate_suspicion_and_cleanup_after_source_fix(env, lint):  # AK-31, AK-32
    q1, q2 = await env.register("Quelle 1"), await env.register("Quelle 2")
    a = mk("organization", "Stadtwerke Musterstadt GmbH", [("Versorger", [q1])], key="swm")
    b = mk("organization", "SWM", [("Rechnung", [q2])], key="swk")
    await put(env, a, b)
    before = {p: text_of(env, p) for p in (a.id, b.id)}
    await lint.run(mechanical_only=True)
    assert {p: text_of(env, p) for p in before} == before
    rep = report(env)
    assert "Dubletten-Verdacht" in rep and f"(page:{a.id})" in rep and f"(page:{b.id})" in rep
    assert f"(src:{q1})" in rep and f"(src:{q2})" in rep
    await lint.run(mechanical_only=True)
    assert "Dubletten-Verdacht" in report(env)  # every night again
    # the source of "SWM" is corrected: the statements land on the other page, "SWM" is empty
    moved = env.store.pages[a.id].copy()
    moved.sections[0].items.append(P.Statement("moved001", "Rechnung", [q2]))
    await put(env, moved, mk("organization", "SWM", [], key="swk"))
    await lint.run(mechanical_only=True)
    assert b.id not in env.store.pages and "Dubletten-Verdacht" not in report(env)


# ================================================================ run control, schedule, interface
async def test_no_second_run_and_single_trigger(env, lint):
    lint.gw.script = lambda req: None
    release = asyncio.Event()
    real = env.client.tree

    async def slow():
        await release.wait()
        return await real()
    env.client.tree = slow
    task = lint.start(mechanical_only=True)  # AK-3
    with pytest.raises(AlreadyRunning):  # AK-2
        lint.start()
    release.set()
    await task
    env.client.tree = real
    assert not lint.running and lint.last["mode"] == "mechanical"
    status = await lint.status()
    assert status["last"]["status"] == "mechanical_only" and "counts" in status["last"] and status["last"]["started"]  # AK-35


async def test_scheduler_starts_at_the_planned_time(env, lint):
    env.settings.lint_time = "00:30"
    lint.gw.script = lambda req: None
    sched = LintScheduler(lint, env.settings)
    assert not sched.tick()
    lint.clock.t += 61  # 00:30:01
    assert sched.tick()  # AK-1
    assert not sched.tick()  # not twice
    await lint.task
    assert lint.last["status"] == "full"
    lint.clock.t += 24 * 3600
    lint.running = True
    assert not sched.tick()  # still running at the next planned time (AK-2)
    lint.running = False


async def test_status_survives_restart(env, lint):
    await lint.run(mechanical_only=True)
    again = Linter(env.settings, env.store, env.client, lint.llm, LintState(env.state))
    assert (await again.status())["last"]["status"] == "mechanical_only"


async def test_no_nginx_route_to_the_wiki_service():  # AK-44
    root = pathlib.Path(__file__).resolve().parents[5] / "docker/compose/infra/nginx"
    text = "".join(p.read_text(errors="ignore") for p in root.rglob("*") if p.is_file() and p.suffix in (".conf", ".template", ""))
    assert root.is_dir() and text and "alice-wiki-ingest" not in text and "8024" not in text
