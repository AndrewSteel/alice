"""PROJ-127: level 9 (register <-> RAG index) of the reconciliation, with a stand-in for alice-rag-index (its
source listing and removal); the register is the real one."""
import os

from app.clients import Unavailable

from .test_reconcile import gaps, nas_sources, nightly_detection, reconcile


class FakeRag:
    def __init__(self):
        self.cols = {k: {"collection": c, "sources": set(), "heads": set()}
                     for k, c in (("document", "DocumentChunk"), ("email", "EmailChunk"), ("image", "ImageChunk"))}
        self.down = False
        self.removed: list[str] = []

    def put(self, sid, kind="document", head=True):
        self.cols[kind]["sources"].add(sid)
        if head:
            self.cols[kind]["heads"].add(sid)

    async def sources(self, timeout):
        if self.down:
            raise Unavailable("RAG-Index antwortet 503: Weaviate nicht erreichbar")
        return {"collections": {k: {**v, "sources": sorted(v["sources"]), "heads": sorted(v["heads"])}
                                for k, v in self.cols.items()}}

    async def remove(self, ids, timeout):
        out = []
        for sid in ids:
            for v in self.cols.values():
                v["sources"].discard(sid)
                v["heads"].discard(sid)
            self.removed.append(sid)
            out.append({"source_id": sid, "removed": 3})
        return {"results": out}

    async def close(self):
        pass


async def rag_done(env, ids):
    await env.execute("UPDATE alice.source_stages SET state = 'done' WHERE stage = 'rag' AND source_id = ANY($1::text[])",
                      list(ids))


async def test_consistent_index_no_gaps(env):  # AK-50
    _, _, ids = await nas_sources(env, 5)
    await rag_done(env, ids)
    rag = FakeRag()
    for sid in ids:
        rag.put(sid)
    env.reconciler.rag = rag
    r = await reconcile(env)
    assert r["state"] == "complete" and r["summary"]["levels"]["9"]["gaps"] == 0


async def test_missing_and_orphans_repaired(env):  # AK-46, AK-47
    _, paths, ids = await nas_sources(env, 60)  # enough sources: the repairs stay below the 5 % guard
    await rag_done(env, ids)
    rag = FakeRag()
    for sid in ids[1:]:
        rag.put(sid)
    rag.put(ids[1], head=True)
    os.unlink(paths[2])  # deleted by the detection, its chunks still in the index
    await nightly_detection(env)
    await env.work_all()
    assert (await env.reg.get_source(ids[2]))["deleted"]
    rag.put("zzzzzzzzzzzz", "image", head=False)  # unknown source id
    env.reconciler.rag = rag
    r = await reconcile(env)
    lv = r["summary"]["levels"]["9"]
    assert lv["by_gap"] == {"rag_missing": 1, "rag_orphan": 2} and lv["repaired"] == 3
    assert (await env.stage(ids[0], "rag"))["state"] == "pending"  # indexed again by the stage
    assert "reconcile_rag_retry" in {e["event"] for e in (await env.reg.get_source(ids[0]))["events"]}
    assert "reconcile_rag_removed" in {e["event"] for e in (await env.reg.get_source(ids[2]))["events"]}
    assert sorted(rag.removed) == sorted([ids[2], "zzzzzzzzzzzz"])
    g9 = await gaps(env, r["id"], 9)
    assert {(g["gap"], g["source_id"], g["action"]) for g in g9} == {
        ("rag_missing", ids[0], "repaired"), ("rag_orphan", ids[2], "repaired"), ("rag_orphan", None, "repaired")}


async def test_not_done_is_not_missing(env):  # only rag = done counts (pending: backlog still running)
    _, _, ids = await nas_sources(env, 3)
    env.reconciler.rag = FakeRag()
    r = await reconcile(env)
    assert r["summary"]["levels"]["9"]["gaps"] == 0


async def test_mass_repair_guard(env):  # AK-48
    _, _, ids = await nas_sources(env, 10)
    await rag_done(env, ids)
    env.reconciler.rag = FakeRag()  # empty index: every source missing
    r = await reconcile(env)
    assert r["guard_triggered"] is True and r["summary"]["levels"]["9"]["reported"] == 10
    assert all([(await env.stage(s, "rag"))["state"] == "done" for s in ids])


async def test_rag_unreachable(env):  # AK-49
    _, _, ids = await nas_sources(env, 3)
    await rag_done(env, ids)
    rag = FakeRag()
    rag.down = True
    env.reconciler.rag = rag
    r = await reconcile(env)
    assert r["state"] == "incomplete" and "Ebene 9 nicht geprüft" in r["reason"]
    assert r["summary"]["levels"]["9"]["gaps"] == 0 and r["summary"]["levels"]["4"]["gaps"] == 0
    assert set(r["summary"]["levels"]) >= {"1", "2", "3", "4", "9"} and rag.removed == []


async def test_level_off_without_service(env):
    r = await reconcile(env)
    assert "9" not in r["summary"]["levels"]
