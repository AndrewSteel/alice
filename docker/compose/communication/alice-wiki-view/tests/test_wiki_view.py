from __future__ import annotations

import time

import pytest

from app import wiki as W
from .conftest import ACCOUNT, CONTRACT, IBAN, OLD, ORG, S_ATT, S_DEL, S_DOC, S_MAIL, SEC


# ---------------------------------------------------------------- access (AK-1..4, EC-9)
async def test_access_roles(env):
    paths = ["/wiki/tree", f"/wiki/pages/{ORG}", "/wiki/lint", "/wiki/search?q=strom", f"/wiki/sources/{S_DOC}"]
    for p in paths:
        assert (await env.get(p, role=None)).status_code == 401
        assert (await env.get(p, role="guest")).status_code == 403
        assert (await env.get(p, role="haushalt")).status_code == 200, p
        assert (await env.get(p, role="admin")).status_code == 200, p
    assert (await env.client.get("/wiki/tree", headers={"Authorization": "Bearer x"})).status_code == 401


async def test_role_change_takes_effect_and_inactive(env):
    assert (await env.get("/wiki/tree")).status_code == 200
    env.pool.roles["a1310000-0000-0000-0000-00000000a002"] = "guest"
    assert (await env.get("/wiki/tree")).status_code == 403
    env.pool.roles["a1310000-0000-0000-0000-00000000a002"] = "haushalt"
    env.pool.active = False
    assert (await env.get("/wiki/tree")).status_code == 403


async def test_health_open(env):
    assert (await env.client.get("/health")).status_code == 200


# ---------------------------------------------------------------- tree (AK-5..7, EC-1)
async def test_tree(env):
    t = (await env.get("/wiki/tree")).json()
    assert [f["type"] for f in t["folders"]] == list(W.TYPES)
    org = next(f for f in t["folders"] if f["type"] == "organization")
    assert org["count"] == 1 and org["pages"][0]["title"] == "Stadtwerke Musterstadt GmbH"
    topics = next(f for f in t["folders"] if f["type"] == "topic")
    assert topics["pages"][0]["broken"] is True and topics["pages"][0]["id"] == "p-eeeeeeeeee"
    assert t["total"] == 5 and t["start"] == "idx-start"
    assert t["lint"]["exists"] and t["lint"]["stale"] is True  
    flat = str(t)
    assert "SCHEMA" not in flat and "README" not in flat


async def test_tree_duplicate_titles_and_empty(env):
    env.registry.files["wiki/persons/anna-pppppppppp.md"] = __import__("tests.conftest", fromlist=["x"]).page("person", "p-pppppppppp", "Anna", "")
    env.registry.files["wiki/persons/anna-qqqqqqqqqq.md"] = __import__("tests.conftest", fromlist=["x"]).page("person", "p-qqqqqqqqqq", "Anna", "")
    env.svc.cache.snapshot = None
    t = (await env.get("/wiki/tree")).json()
    assert next(f for f in t["folders"] if f["type"] == "person")["count"] == 2
    env.registry.files = {}
    env.svc.cache.snapshot = None
    t = (await env.get("/wiki/tree")).json()
    assert t["total"] == 0 and all(f["count"] == 0 for f in t["folders"])
    r = await env.get("/wiki/pages/idx-start")
    assert r.status_code == 200 and r.json()["synthesized"]


# ---------------------------------------------------------------- page (AK-16..26, 33..36)
async def test_page_states_and_no_comments(env):
    p = (await env.get(f"/wiki/pages/{ORG}")).json()
    items = [i for s in p["sections"] for i in s["items"]]
    states = [i.get("state") for i in items if i["kind"] == "statement"]
    assert states == ["fact", "contradiction", "outdated", "hypothesis"]
    out = next(i for i in items if i.get("state") == "outdated")
    assert out["by"] == "22222222" and out["text"].startswith("Preis 30")  # label prefix removed, badge instead
    assert "<!--" not in str(p) and "state=" not in str(p)
    md = [i["text"] for i in items if i["kind"] == "md"]
    assert any("Ohne Kommentar" in m and "kaputt" not in m for m in md)  # no usable comment → plain text
    assert p["type"] == "organization" and p["aliases"] == ["Stadtwerke", "华为"]


async def test_page_links_sources_backlinks(env):
    p = (await env.get(f"/wiki/pages/{ORG}")).json()
    assert p["links"][CONTRACT] == {"exists": True, "target": CONTRACT, "title": "Stromvertrag"}
    assert p["links"][OLD]["target"] == CONTRACT  # merged id resolves
    assert p["source_meta"][S_DEL]["deleted"] is True
    assert "ffffffffffff" not in p["source_meta"] and "ffffffffffff" in p["sources"]  # unknown source
    assert p["source_count"] == 4 and p["source_meta_ok"]
    c = (await env.get(f"/wiki/pages/{CONTRACT}")).json()
    assert c["backlinks"] == [{"type": "organization", "pages": [{"id": ORG, "title": "Stadtwerke Musterstadt GmbH"}]}]
    assert (await env.get(f"/wiki/pages/{ORG}")).json()["backlinks"] == []  # a broken page's links don't count
    b = (await env.get("/wiki/pages/p-eeeeeeeeee")).json()
    assert b["broken"] and "kein frontmatter" in b["raw"]


async def test_merged_and_unknown_ids(env):
    r = (await env.get(f"/wiki/pages/{OLD}")).json()
    assert r["id"] == CONTRACT and r["merged_from"] == OLD
    assert (await env.get("/wiki/pages/p-nonexistent")).status_code == 404
    for bad in ("..%2F..%2Fetc%2Fpasswd", "a b", "x" * 80, "%2e%2e"):
        assert (await env.get(f"/wiki/pages/{bad}")).status_code == 404


async def test_path_manipulation_never_reads(env):
    await env.get("/wiki/tree")
    before = env.registry.reads
    await env.get("/wiki/pages/..%2FSCHEMA")
    await env.get("/wiki/pages/index")
    assert env.registry.reads == before  # only the initial listing was read, nothing for URLs


async def test_lint(env):
    r = (await env.get("/wiki/lint")).json()
    assert r["exists"] and r["run_at"].startswith("2026-01-03T00:30") and r["stale"]
    assert r["links"][ORG]["exists"] and not r["links"]["p-zzzzzzzzzz"]["exists"]
    del env.registry.files["wiki/LINT.md"]
    env.svc.cache.snapshot = None
    r = (await env.get("/wiki/lint")).json()
    assert r["exists"] is False


# ---------------------------------------------------------------- search (AK-11..15)
async def search(env, q):
    return (await env.get("/wiki/search", params={"q": q})).json()["results"]


async def test_search(env):
    assert [r["id"] for r in await search(env, "stadtwerke")][0] == ORG
    assert [r["id"] for r in await search(env, "华为")] == [ORG]  # original script alias
    assert [r["id"] for r in await search(env, "lu2082999306")] == [SEC]  # ISIN, any case
    assert [r["id"] for r in await search(env, IBAN)] == [ACCOUNT]  # hashed IBAN, spaces irrelevant
    assert [r["id"] for r in await search(env, IBAN.replace(" ", "").lower())] == [ACCOUNT]
    assert await search(env, "a") == [] and await search(env, "zzzzqqq") == []


async def test_search_ranking_and_snippet(env):
    r = await search(env, "läuft")
    assert r[0]["id"] == CONTRACT and r[0]["match"] == "text"
    s = r[0]["snippet"]
    assert s["text"][s["start"]:s["end"]].lower() == "läuft"
    env.registry.files["wiki/topics/strom-ffffffffff.md"] = __import__("tests.conftest", fromlist=["x"]).page("topic", "p-ffffffffff", "Strom Thema", "")
    env.svc.cache.snapshot = None
    r = await search(env, "strom")
    assert r[0]["match"] == "title" and r[0]["id"] == "p-ffffffffff"
    assert [x["match"] for x in r].index("text") > 0  # full-text hits come after title hits


# ---------------------------------------------------------------- sources (AK-27..32)
async def test_source_panel(env):
    d = (await env.get(f"/wiki/sources/{S_DOC}")).json()
    assert d["head"]["path"] == "documents/a1b2.md" and d["details"]["summary"] == "Zusammenfassung"
    assert d["details"]["text_truncated"] and d["details"]["next_offset"] == 100
    more = (await env.get(f"/wiki/sources/{S_DOC}", params={"offset": 100})).json()
    assert more["details"]["text"] == "Rest" and env.search.calls[-1][2] == 100
    m = (await env.get(f"/wiki/sources/{S_MAIL}")).json()
    assert m["details"]["attachments"][0]["source_id"] == S_ATT and m["related"][S_ATT]["title"] == "Anhang.pdf"
    a = (await env.get(f"/wiki/sources/{S_ATT}")).json()
    assert a["details"]["parent_mails"][0]["source_id"] == S_MAIL


async def test_source_deleted_unknown_and_down(env):
    d = (await env.get(f"/wiki/sources/{S_DEL}")).json()
    assert d["deleted"] is True and d["head"]["title"] == "Alt"
    assert (await env.get("/wiki/sources/zzzzzzzzzzzz")).status_code == 404
    assert (await env.get("/wiki/sources/not-an-id")).status_code == 404
    env.search.down = True
    assert (await env.get(f"/wiki/sources/{S_DOC}")).status_code == 503


# ---------------------------------------------------------------- errors, freshness (AK-38..41)
async def test_registry_down_and_db_down(env):
    env.registry.down = True
    r = await env.get("/wiki/tree")
    assert r.status_code == 503 and r.json()["error"] == "service_unavailable"
    env.registry.down = False
    assert (await env.get("/wiki/tree")).status_code == 200
    env.pool.fail_sources = True
    p = (await env.get(f"/wiki/pages/{ORG}")).json()  # page still works, chips show ids only
    assert p["source_meta_ok"] is False and p["sections"]


async def test_freshness_and_incremental_read(env):
    await env.get("/wiki/tree")
    n = env.registry.reads
    await env.get("/wiki/tree")
    assert env.registry.reads == n  # within max age: no re-read
    env.svc.cache.max_age = 0
    env.registry.files["wiki/places/ort-gggggggggg.md"] = __import__("tests.conftest", fromlist=["x"]).page("place", "p-gggggggggg", "Ort", "")
    t = (await env.get("/wiki/tree")).json()
    assert next(f for f in t["folders"] if f["type"] == "place")["count"] == 1
    assert env.registry.reads == n + 1  # only the changed file


async def test_read_only_registry_call(env):
    assert not hasattr(env.svc.registry, "commit")


def test_parse_robustness():
    e = W.parse_entry("wiki/persons/x-abcdefghij.md", "b", "---\n: [\n---\nbody")
    assert e.broken and e.id == "p-abcdefghij" and e.type == "person"
    e = W.parse_entry("wiki/organizations/index.md", "b", "---\ntype: index\nid: idx-organization\ntitle: O\n---\n# O\n")
    assert e.type == "index" and not e.broken
    secs = W.parse_body("## A\n- <b>x</b> [Quelle](src:a1b2c3d4e5f6) <!-- s=12345678 state=weird -->\n")
    assert secs[0]["items"][0]["kind"] == "md"  # unknown state: plain text, comment dropped
    assert "<!--" not in secs[0]["items"][0]["text"]
