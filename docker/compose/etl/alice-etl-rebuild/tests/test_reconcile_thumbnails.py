"""PROJ-126: level 8 (source <-> thumbnail) of the reconciliation, with a stand-in for alice-thumbnails (its
file list); the register is the real one."""
from app.clients import Unavailable

from .test_reconcile import gaps, nas_sources, reconcile


class FakeThumbnails:
    def __init__(self):
        self.names: list[str] = []
        self.down = False

    async def files(self, timeout):
        if self.down:
            raise Unavailable("Vorschaubild-Dienst nicht erreichbar: ConnectError")
        return {"total": len(self.names), "files": list(self.names)}

    async def close(self):
        pass


async def thumbnail_done(env, ids):
    for sid in ids:
        tok = (await env.reg.claim("thumbnail", 1, ["document"], None, False, None, None, [sid]))["items"][0]["token"]
        await env.reg.complete(sid, "thumbnail", tok)


async def test_missing_file_repaired_orphan_reported(env):  # AK-30, AK-31, AK-33
    _, _, ids = await nas_sources(env, 40)  # enough sources: the repair stays below the 5 % guard
    await thumbnail_done(env, ids)
    th = FakeThumbnails()
    th.names = [f"{sid}.jpg" for sid in ids[1:]] + ["zzzzzzzzzzzz.jpg", "notiz.txt"]
    env.reconciler.thumbnails = th
    r = await reconcile(env)
    assert r["state"] == "complete"
    lv = r["summary"]["levels"]["8"]
    assert (lv["gaps"], lv["repaired"], lv["reported"]) == (3, 1, 2)
    assert lv["by_gap"] == {"thumbnail_missing": 1, "thumbnail_orphan": 2}
    assert (await env.stage(ids[0], "thumbnail"))["state"] == "pending"  # AK-30: generated again by the stage
    assert "reconcile_thumbnail_retry" in {e["event"] for e in (await env.reg.get_source(ids[0]))["events"]}
    g8 = await gaps(env, r["id"], 8)  # AK-33: list over the PROJ-120 interface
    assert {(g["gap"], g["action"], g["path"]) for g in g8} == {
        ("thumbnail_missing", "repaired", f"{ids[0]}.jpg"),
        ("thumbnail_orphan", "reported", "zzzzzzzzzzzz.jpg"),
        ("thumbnail_orphan", "reported", "notiz.txt")}
    assert th.names[-2:] == ["zzzzzzzzzzzz.jpg", "notiz.txt"]  # AK-31: nothing deleted (no such call exists)


async def test_only_done_is_checked(env):  # AK-32
    _, _, ids = await nas_sources(env, 3)
    tok = (await env.reg.claim("thumbnail", 1, ["document"], None, False, None, None, [ids[0]]))["items"][0]["token"]
    await env.reg.fail(ids[0], "thumbnail", tok, "PDF ist passwortgeschützt", permanent=True)
    await env.execute("UPDATE alice.source_stages SET state = 'skipped' WHERE source_id = $1 AND stage = 'thumbnail'",
                      ids[1])
    env.reconciler.thumbnails = FakeThumbnails()
    r = await reconcile(env)
    assert r["summary"]["levels"]["8"]["gaps"] == 0


async def test_deleted_source_keeps_its_file_and_is_checked(env):  # AK-29, AK-30
    _, paths, ids = await nas_sources(env, 40)
    await thumbnail_done(env, ids[:2])
    await env.reg.remove_location(ids[0], {"path": paths[0]})
    await env.reg.remove_location(ids[1], {"path": paths[1]})
    th = FakeThumbnails()
    th.names = [f"{ids[0]}.jpg"]  # deleted source with its file: not orphaned; ids[1]: deleted, file missing
    env.reconciler.thumbnails = th
    r = await reconcile(env)
    g8 = await gaps(env, r["id"], 8)
    assert [(g["gap"], g["source_id"]) for g in g8] == [("thumbnail_missing", ids[1])]
    assert "gelöscht" in g8[0]["detail"]


async def test_thumbnail_service_unreachable(env):
    th = FakeThumbnails()
    th.down = True
    env.reconciler.thumbnails = th
    r = await reconcile(env)
    assert r["state"] == "incomplete" and "Ebene 8 nicht geprüft" in r["reason"]


async def test_level_off_without_service(env):
    r = await reconcile(env)
    assert "8" not in r["summary"]["levels"]
