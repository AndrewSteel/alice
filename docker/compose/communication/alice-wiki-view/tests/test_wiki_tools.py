"""PROJ-132: agent tools wiki_search and wiki_read_page (in-process, fakes for register, database, search service)."""
from __future__ import annotations

import pytest

from app import wiki as W
from app.tools import WikiTools
from tests.conftest import ACCOUNT, CONTRACT, IBAN, ORG, OLD, S_DOC, S_MAIL, SEC, USERS, page

HAUSHALT = USERS["haushalt"][0]
GUEST = USERS["guest"][0]


async def call(env, tool, args, user=HAUSHALT):
    r = await env.client.post(f"/internal/tools/{tool}", json={"user_id": user, "arguments": args})
    assert r.status_code == 200
    return r.json()


async def reload(env):
    await env.svc.cache.get()
    env.svc.cache.snapshot.built -= 100  # a refresh right after another one is skipped
    await env.svc.cache.refresh()


async def test_access(env):
    for u in (GUEST, "nope", ""):
        assert (await call(env, "wiki_search", {"query": "swm"}, u))["error"] == "access_denied"
        assert (await call(env, "wiki_read_page", {"page_id": ORG}, u))["error"] == "access_denied"
    assert "error" not in await call(env, "wiki_search", {"query": "swm"}, USERS["admin"][0])
    env.pool.roles[HAUSHALT] = "guest"  # role changed after the JWT was issued
    assert (await call(env, "wiki_search", {"query": "swm"}))["error"] == "access_denied"
    env.pool.roles[HAUSHALT] = "haushalt"
    env.pool.fail_users = True
    assert (await call(env, "wiki_search", {"query": "swm"}))["error"] == "access_denied"
    env.pool.fail_users = False
    env.pool.active = False
    assert (await call(env, "wiki_read_page", {"page_id": ORG}))["error"] == "access_denied"


async def test_search_alias_original_script_ident_hash(env):
    r = await call(env, "wiki_search", {"query": "stadtwerke"})
    top = r["results"][0]
    assert top["id"] == ORG and top["type"] == "organization" and top["url"] == f"/wiki/{ORG}"
    assert top["source_count"] == 4 and "华为" in top["aliases"] and top["snippet"]
    assert [x["id"] for x in (await call(env, "wiki_search", {"query": "华为"}))["results"]] == [ORG]
    assert [x["id"] for x in (await call(env, "wiki_search", {"query": "LU2082999306"}))["results"]] == [SEC]
    for q in ("DE89 3704 0044 0532 0130 00", "DE89370400440532013000"):
        assert [x["id"] for x in (await call(env, "wiki_search", {"query": q}))["results"]] == [ACCOUNT]


async def test_search_same_hits_as_view(env):
    for q in ("stadtwerke", "preis", "konto", "text", "x€"):
        tool = [x["id"] for x in (await call(env, "wiki_search", {"query": q, "limit": 50}))["results"]]
        view = [x["id"] for x in (await env.get("/wiki/search", params={"q": q})).json()["results"]]
        assert tool == view


async def test_search_type_list_and_limits(env):
    await env.svc.cache.get()
    for i in range(12):
        pid = f"p-v{i:09d}"
        env.registry.files[f"wiki/contracts/v{i:02d}-{pid[2:]}.md"] = page("contract", pid, f"Vertrag {i:02d}", "\n## A\n")
    await reload(env)
    r = await call(env, "wiki_search", {"type": "contract", "limit": 10})
    assert len(r["results"]) == 10 and r["total"] == 13 and r["more_available"] is True
    titles = [x["title"] for x in r["results"]]
    assert titles == sorted(titles, key=str.casefold)
    assert (await call(env, "wiki_search", {"type": "Verträge"}))["total"] == 13


@pytest.mark.parametrize("args,param", [
    ({}, "query"), ({"query": "a"}, "query"), ({"query": "swm", "type": "xx"}, "type"),
    ({"query": "swm", "limit": 0}, "limit"), ({"query": "swm", "limit": 51}, "limit"),
    ({"query": "swm", "limit": "viele"}, "limit")])
async def test_search_parameter_errors(env, args, param):
    r = await call(env, "wiki_search", args)
    assert r["error"] == "invalid_parameter" and r["parameter"] == param


async def test_search_no_hit_special_chars(env):
    r = await call(env, "wiki_search", {"query": "zzzz"})
    assert r["results"] == [] and r["total"] == 0 and "error" not in r
    assert "error" not in await call(env, "wiki_search", {"query": ".*[(<!--"})


async def test_search_broken_page_marker_and_backlog(env):
    r = await call(env, "wiki_search", {"query": "Seitenlink"})
    assert r["results"][0]["warning"]
    assert "wiki_backlog" not in r and "backlog_unknown" not in r
    env.pool.backlog = 7
    r = await call(env, "wiki_search", {"query": "stadtwerke"})
    assert r["wiki_backlog"]["message"] == "Wiki unvollständig, 7 Quellen ausstehend."
    env.pool.fail_backlog = True
    r = await call(env, "wiki_search", {"query": "stadtwerke"})
    assert "Rückstand unbekannt" in r["backlog_unknown"] and r["results"]


async def test_empty_wiki_and_unavailable(env):
    env.registry.files = {p: t for p, t in env.registry.files.items() if "/index" in p or "README" in p}
    await reload(env)
    r = await call(env, "wiki_search", {"query": "swm"})
    assert r["results"] == [] and r["wiki_empty"] == "Wiki wird noch aufgebaut." and "error" not in r
    env.svc.cache.snapshot = None
    env.registry.down = True
    for tool, a in (("wiki_search", {"query": "swm"}), ("wiki_read_page", {"page_id": ORG})):
        assert (await call(env, tool, a))["error"] == "wiki_unavailable"


async def test_read_page_states_sources_links(env):
    r = await call(env, "wiki_read_page", {"page_id": ORG})
    assert r["id"] == ORG and r["url"] == f"/wiki/{ORG}" and r["source_count"] == 4
    assert r["sections"] == [{"section": "Verträge", "statements": 6}] or r["sections"][0]["section"] == "Verträge"
    items = r["content"][0]["statements"]
    states = [i.get("state") for i in items]
    assert states[:4] == ["fact", "contradiction", "outdated", "hypothesis"]
    assert "(" not in items[0]["text"].split("siehe")[1].split("und")[0]  # no link syntax
    assert "<!--" not in str(r) and "page:" not in str(r["content"]) and "src:" not in str(r["content"])
    assert items[0]["sources"] == [S_DOC]
    assert items[1]["date"] == "2026-01"
    assert items[2]["superseded_by_id"] == "22222222" and items[2]["superseded_by"] == "Preis 35 €"
    assert items[4]["state"] == "fact"  # unreadable comment counts as fact


async def test_read_page_page_links_and_backlinks(env):
    r = await call(env, "wiki_read_page", {"page_id": ORG})
    by = {l["target_id"]: l for l in r["page_links"]}
    assert by[CONTRACT]["title"] == "Stromvertrag"
    assert by[CONTRACT]["target_id"] == CONTRACT and "broken" not in by[CONTRACT]
    assert by[CONTRACT]["title"]
    # merged id resolves to the remaining page
    merged = [l for l in r["page_links"] if l.get("resolved_from") == OLD]
    assert merged and merged[0]["target_id"] == CONTRACT
    c = await call(env, "wiki_read_page", {"page_id": CONTRACT})
    assert ORG in [b["id"] for b in c["linked_from"]]
    assert {"id", "type", "title"} <= set(c["linked_from"][0])


async def test_read_page_broken_link_and_merged_and_start(env):
    env.registry.files["wiki/topics/t-ffffffffff.md"] = page(
        "topic", "p-ffffffffff", "Thema", "\n## A\n- Siehe [weg](page:p-zzzzzzzzzz) <!-- s=aaaaaaaa state=fact -->\n")
    await reload(env)
    r = await call(env, "wiki_read_page", {"page_id": "p-ffffffffff"})
    assert r["page_links"] == [{"target_id": "p-zzzzzzzzzz", "broken": True, "title": None}]
    m = await call(env, "wiki_read_page", {"page_id": OLD})
    assert m["id"] == CONTRACT and m["merged_from"] == OLD and CONTRACT in m["merged_note"]
    assert (await call(env, "wiki_read_page", {"page_id": "idx-start"}))["type"] == "index"
    assert (await call(env, "wiki_read_page", {"page_id": "idx-organization"}))["title"]


@pytest.mark.parametrize("pid", ["p-zzzzzzzzzz", "../documents/x", "../../etc/passwd", "wiki/README.md",
                                 "README", "SCHEMA", "LINT", "a/b", "%2e%2e"])
async def test_read_page_not_found_and_traversal(env, pid):
    r = await call(env, "wiki_read_page", {"page_id": pid})
    assert r["error"] == "not_found" and "content" not in r


async def test_read_page_broken_frontmatter(env):
    r = await call(env, "wiki_read_page", {"page_id": "p-eeeeeeeeee"})
    assert r["broken"] is True and "fehlerhaft" in r["message"] and "kein frontmatter" in r["raw_text"]
    assert "content" not in r and "state" not in str(r)


async def test_read_page_truncation_and_section(env):
    stmts = "".join(f"- Aussage {i} " + "x" * 100 + f" [Quelle](src:{S_DOC}) <!-- s={i:08d} state=fact -->\n"
                    for i in range(120))
    env.registry.files["wiki/topics/gross-gggggggggg.md"] = page(
        "topic", "p-gggggggggg", "Groß", "\n## Eins\n" + stmts + "\n## Zwei\n" + stmts[:300] + "\n## Drei\n"
        "- kurz <!-- s=99999999 state=hypothesis -->\n", sources=[S_DOC])
    await reload(env)
    r = await call(env, "wiki_read_page", {"page_id": "p-gggggggggg"})
    got = sum(len(s["statements"]) for s in r["content"])
    assert r["truncated"] is True and 0 < got < 120
    assert all(s["text"].endswith("x") for sec in r["content"] for s in sec["statements"])  # never cut inside
    assert len(str(r["content"])) <= 8000 * 1.3
    names = {n["section"] for n in r["not_delivered"]}
    assert {"Zwei", "Drei"} <= names and "Gekürzt" in r["truncated_note"]
    assert {s["section"] for s in r["sections"]} == {"Eins", "Zwei", "Drei"}
    d = await call(env, "wiki_read_page", {"page_id": "p-gggggggggg", "section": "drei"})
    assert [x["section"] for x in d["content"]] == ["Drei"] and "truncated" not in d
    e = await call(env, "wiki_read_page", {"page_id": "p-gggggggggg", "section": "Eins"})
    assert e["truncated"] and e["not_delivered"][0]["statements_missing"] > 0
    bad = await call(env, "wiki_read_page", {"page_id": "p-gggggggggg", "section": "Vier"})
    assert bad["error"] == "invalid_parameter" and bad["sections"] == ["Eins", "Zwei", "Drei"]


async def test_read_page_list_limits(env):
    links = "".join(f"- [x{i}](page:p-l{i:09d}) <!-- s={i:08d} state=fact -->\n" for i in range(70))
    env.registry.files["wiki/topics/hub-hhhhhhhhhh.md"] = page("topic", "p-hhhhhhhhhh", "Hub", "\n## L\n" + links)
    for i in range(80):
        env.registry.files[f"wiki/topics/b{i:02d}-b{i:09d}.md"] = page(
            "topic", f"p-b{i:09d}", f"B{i:02d}", "\n## L\n- [h](page:p-hhhhhhhhhh) <!-- s=aaaaaaaa state=fact -->\n")
    await reload(env)
    r = await call(env, "wiki_read_page", {"page_id": "p-hhhhhhhhhh"})
    assert len(r["page_links"]) == 50 and len(r["linked_from"]) == 50 and r["more_available"] is True


async def test_no_writes_and_fresh_after_refresh(env):
    before = dict(env.registry.files)
    await call(env, "wiki_search", {"query": "swm"})
    await call(env, "wiki_read_page", {"page_id": ORG})
    assert env.registry.files == before
    env.registry.files[f"wiki/contracts/strom-{CONTRACT[2:]}.md"] = page(
        "contract", CONTRACT, "Stromvertrag NEU", "\n## Details\n", sources=[S_DOC])
    env.svc.cache.snapshot.built -= 10_000  # older than max age: the next call re-reads
    assert (await call(env, "wiki_read_page", {"page_id": CONTRACT}))["title"] == "Stromvertrag NEU"


async def test_unknown_tool_and_bad_body(env):
    assert (await call(env, "wiki_write", {}))["error"] == "unknown_tool"
    r = await env.client.post("/internal/tools/wiki_search", content=b"nope")
    assert r.status_code == 400


async def test_speed_5000_pages(env):
    import time
    for i in range(5000):
        env.registry.files[f"wiki/topics/s{i:04d}-s{i:09d}.md"] = page(
            "topic", f"p-s{i:09d}", f"Seite {i}", "\n## A\n- Text zu Thema " + "wort " * 40
            + f" <!-- s={i:08d} state=fact -->\n")
    await reload(env)
    for tool, a in (("wiki_search", {"query": "zzzz-kein-treffer"}), ("wiki_search", {"query": "seite 42"}),
                    ("wiki_read_page", {"page_id": "p-s000004999"})):
        t0 = time.monotonic()
        r = await call(env, tool, a)
        assert "error" not in r and time.monotonic() - t0 < 1.0


# ---------------------------------------------------------------- multi-word search, partial hits (PROJ-131 AK-47..50, PROJ-132 AK-41..43)
async def add_pages(env, pages):
    await env.svc.cache.get()
    for pid, (typ, title, body, aliases) in pages.items():
        env.registry.files[f"wiki/topics/{pid}.md"] = page(typ, pid, title, body, aliases=aliases)
    await reload(env)


async def both(env, q):
    t = await call(env, "wiki_search", {"query": q, "limit": 50})
    v = (await env.get("/wiki/search", params={"q": q})).json()
    assert [x["id"] for x in t["results"]] == [x["id"] for x in v["results"]]  # AK-9
    return t, v


async def test_multiword_any_order_and_partial_word(env):
    await add_pages(env, {
        "p-w000000001": ("contract", "Kaufvertrag Wärmepumpe enercity", "\n## A\n", ()),
        "p-w000000002": ("account", "Direkt-Depot ING-DiBa", "\n## A\n", ()),
    })
    for q, pid in (("enercity Wärmepumpe", "p-w000000001"), ("ING Depot", "p-w000000002")):
        t, v = await both(env, q)
        assert [x["id"] for x in t["results"]] == [pid] and "partial_matches" not in t and v["partial"] is False
        assert "missing_words" not in t["results"][0]


async def test_multiword_ranking(env):
    await add_pages(env, {
        "p-w000000003": ("topic", "Zeug Wärmepumpe enercity", "\n## A\n", ()),                      # A: phrase in title
        "p-w000000004": ("topic", "enercity Vertrag", "\n## A\n", ("Heizung Wärmepumpe",)),         # B: words in title/alias
        "p-w000000005": ("topic", "enercity Strom", "\n## A\nEine Wärmepumpe steht im Keller.", ()),  # C: one only in text
    })
    t, _ = await both(env, "Wärmepumpe enercity")
    assert [x["id"] for x in t["results"]][:3] == ["p-w000000003", "p-w000000004", "p-w000000005"]


async def test_partial_hits(env):
    await add_pages(env, {
        "p-w000000006": ("security", "Vanguard FTSE N.America U.ETF", "\n## A\n", ()),
        "p-w000000007": ("topic", "Vanguard Sonstiges", "\n## A\n", ()),  # 1 of 3 words: below half
    })
    t, v = await both(env, "Vanguard FTSE North America")
    assert [x["id"] for x in t["results"]] == ["p-w000000006"]
    assert t["partial_matches"]
    assert t["results"][0]["missing_words"] == ["north"]
    assert v["partial"] is True and v["results"][0]["missing"] == t["results"][0]["missing_words"]
    # a single word never yields partial hits
    t, v = await both(env, "zzzzqqq")
    assert t["results"] == [] and v["partial"] is False


async def test_partial_only_without_full_hit(env):
    await add_pages(env, {
        "p-w000000008": ("topic", "Alpha Beta Gamma", "\n## A\n", ()),
        "p-w000000009": ("topic", "Alpha Beta", "\n## A\n", ()),
    })
    t, _ = await both(env, "Alpha Beta Gamma")
    assert [x["id"] for x in t["results"]] == ["p-w000000008"] and "partial_matches" not in t


async def test_iban_with_spaces_not_split(env):
    t, v = await both(env, IBAN)
    assert [x["id"] for x in t["results"]] == [ACCOUNT] and v["partial"] is False



# ---------------------------------------------------------------- PROJ-183: the tools keep the result limit
def _size(r) -> int:
    import json
    return len(json.dumps(r, ensure_ascii=False))


async def test_limit_wiki_search(env):
    """AK-6: 50 hits that are too large: snippets and aliases first, id/type/title stay on every hit"""
    for i in range(50):
        env.registry.files[f"wiki/topics/n{i:02d}-n{i:09d}.md"] = page(
            "topic", f"p-n{i:09d}", f"Notenblatt {i:02d}",
            "\n## A\n- Notenblatt " + "text " * 100 + f"<!-- s={i:08d} state=fact -->\n",
            aliases=[f"Alias {j} " + "a" * 60 for j in range(5)])
    await reload(env)
    r = await call(env, "wiki_search", {"query": "Notenblatt", "limit": 50})
    assert _size(r) + 16 * len(r["results"]) <= 12000
    assert len(r["results"]) == 50 and "incomplete" not in r and r["texts_shortened"] is True
    assert all(x["id"] and x["type"] and x["title"] for x in r["results"])
    for i in range(50, 120):  # a bigger wiki: now whole hits must go, with numbers
        env.registry.files[f"wiki/topics/m{i:03d}-m{i:09d}.md"] = page(
            "topic", f"p-m{i:09d}", f"Notenblatt {i:03d} " + "u" * 200, "\n## A\n- kurz <!-- s=00000001 state=fact -->\n")
    await reload(env)
    r = await call(env, "wiki_search", {"query": "Notenblatt", "limit": 50})
    assert _size(r) + 16 * len(r["results"]) <= 12000
    assert r["incomplete"]["shown"] == len(r["results"]) and r["incomplete"]["found"] == r["total"] >= 120


async def test_limit_wiki_read_page(env):
    """AK-7: page text stays as complete as before, only the link lists are cut"""
    stmts = "".join(f"- Aussage {i} " + "x" * 60 + f" <!-- s={i:08d} state=fact -->\n" for i in range(30))
    links = "".join(f"- [Ziel {i} " + "z" * 60 + f"](page:p-l{i:09d}) <!-- s={1000 + i:08d} state=fact -->\n"
                    for i in range(50))
    env.registry.files["wiki/topics/hub-hhhhhhhhhh.md"] = page("topic", "p-hhhhhhhhhh", "Hub", "\n## S\n" + stmts + "\n## L\n" + links)
    for i in range(50):
        env.registry.files[f"wiki/topics/l{i:02d}-l{i:09d}.md"] = page("topic", f"p-l{i:09d}", f"Ziel {i} " + "z" * 60, "\n## L\n- x <!-- s=aaaaaaaa state=fact -->\n")
        env.registry.files[f"wiki/topics/b{i:02d}-b{i:09d}.md"] = page(
            "topic", f"p-b{i:09d}", f"Rück {i:02d} " + "r" * 80, "\n## L\n- [h](page:p-hhhhhhhhhh) <!-- s=aaaaaaaa state=fact -->\n")
    await reload(env)
    r = await call(env, "wiki_read_page", {"page_id": "p-hhhhhhhhhh"})
    assert _size(r) <= 12000 and "incomplete" not in r and "truncated" not in r
    assert sum(len(s["statements"]) for s in r["content"]) == 80  # 30 + 50: the whole text as before
    assert r["page_links_total"] == 50 and len(r["page_links"]) < 50 and r["links_shortened"]
    assert r["more_available"] is True


async def test_limit_wiki_read_page_text_budget_shrinks_last(env):
    """a page whose text alone exceeds the limit: cut at statement boundaries as before, no incomplete marker"""
    stmts = "".join(f"- Aussage {i} " + "x" * 300 + f" <!-- s={i:08d} state=fact -->\n" for i in range(100))
    env.registry.files["wiki/topics/gross-gggggggggg.md"] = page("topic", "p-gggggggggg", "Groß", "\n## Eins\n" + stmts)
    await reload(env)
    r = await call(env, "wiki_read_page", {"page_id": "p-gggggggggg"})
    assert r["truncated"] is True and "incomplete" not in r and _size(r) <= 12000
