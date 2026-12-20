"""Interface extensions for the rag stage (PROJ-127): claim with `settled` (classify done, skipped or
failed_permanent), `changed_since` (new before backlog, no rebuild work), resets on deletion/parents."""
from datetime import datetime, timezone

from .test_registry import _done, claim_one, register, stages

NOV = datetime(2026, 11, 5, 10, 0, tzinfo=timezone.utc)
KINDS = ["document", "email", "image"]


async def _claim(reg, **kw):
    return (await reg.claim("rag", 100, KINDS, ["extract"], True, settled=["classify"], **kw))["items"]


async def _give_back(reg, items):
    for it in items:
        await reg.release(it["source_id"], "rag", it["token"])


async def _fail_permanent(reg, sid, stage):
    token = await claim_one(reg, stage, sid)
    await reg.fail(sid, stage, token, "kaputt", permanent=True)


async def test_rag_reset_rules(reg):
    st = {s["name"]: s for s in await reg.list_stages()}
    assert st["rag"]["resets_on_content_change"] is True
    assert sorted(st["rag"]["resets_on_fields"]) == ["deleted", "parents"]
    assert sorted(st["rag"]["skip_kinds"]) == ["audio", "video"]


async def test_claim_settled_classify(reg):  # AK-1, AK-3, AK-4
    done = (await register(reg, h="sha256:" + "d" * 16, path="/nas/d.pdf"))["id"]
    perm = (await register(reg, h="sha256:" + "p" * 16, path="/nas/p.pdf"))["id"]
    failed = (await register(reg, h="sha256:" + "f" * 16, path="/nas/f.pdf"))["id"]
    pending = (await register(reg, h="sha256:" + "n" * 16, path="/nas/n.pdf"))["id"]
    unextracted = (await register(reg, h="sha256:" + "u" * 16, path="/nas/u.pdf"))["id"]
    await _done(reg, done, "extract", "classify")
    await _done(reg, perm, "extract")
    await _fail_permanent(reg, perm, "classify")
    await _done(reg, failed, "extract")
    token = await claim_one(reg, "classify", failed)
    await reg.fail(failed, "classify", token, "LLM weg")
    await _done(reg, pending, "extract")
    await _fail_permanent(reg, unextracted, "extract")
    items = await _claim(reg)
    assert {i["source_id"] for i in items} == {done, perm}
    await _give_back(reg, items)
    # `requires` alone still means done or skipped (PROJ-118 unchanged)
    plain = (await reg.claim("rag", 100, KINDS, ["extract", "classify"]))["items"]
    assert {i["source_id"] for i in plain} == {done}


async def test_claim_images_and_deleted(reg):  # AK-2, AK-5, AK-35
    img = (await reg.register(kind="image", hash="sha256:" + "i" * 16, title="IMG_1.jpg",
                              location={"path": "/nas/IMG_1.jpg"}, captured=NOV))["id"]
    undescribed = (await reg.register(kind="image", hash="sha256:" + "j" * 16, title="IMG_2.jpg",
                                      location={"path": "/nas/IMG_2.jpg"}, captured=NOV))["id"]
    gone = (await register(reg))["id"]  # nothing done, but deleted: handed out to remove chunks
    await _done(reg, img, "extract")
    assert (await stages(reg, img))["classify"]["state"] == "skipped"
    await reg.remove_location(gone, {"path": "/nas/scanner/scan_0042.pdf"})
    items = {i["source_id"]: i for i in await _claim(reg)}
    assert set(items) == {img, gone} and undescribed not in items
    assert items[gone]["deleted"] is True


async def test_claim_changed_since(reg, pool):  # AK-38: new and changed work before the backlog
    old = (await register(reg, h="sha256:" + "o" * 16, path="/nas/o.pdf"))["id"]
    rebuilt = (await register(reg, h="sha256:" + "r" * 16, path="/nas/r.pdf"))["id"]
    for sid in (old, rebuilt):
        await _done(reg, sid, "extract", "classify")
    async with pool.acquire() as con:
        cutoff = await con.fetchval("SELECT clock_timestamp()")
        # rebuild work (PROJ-120) became due after the cutoff too, but is never "new"
        await con.execute("UPDATE alice.source_stages SET rebuild_run = 1 WHERE stage = 'rag' AND source_id = $1",
                          rebuilt)
    new = (await register(reg, h="sha256:" + "w" * 16, path="/nas/w.pdf"))["id"]
    await _done(reg, new, "extract", "classify")
    items = await _claim(reg, changed_since=cutoff)
    assert [i["source_id"] for i in items] == [new]
    await _give_back(reg, items)
    rest = await _claim(reg)
    assert {i["source_id"] for i in rest} == {old, new, rebuilt}


async def test_claim_api_passes_new_options(reg):
    import httpx

    import app.main as main
    sid = (await register(reg))["id"]
    await _done(reg, sid, "extract")
    await _fail_permanent(reg, sid, "classify")
    main.app.state.reg = reg
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://r") as c:
        r = await c.post("/stages/rag/claim", json={"limit": 5, "kinds": KINDS, "requires": ["extract"],
                                                     "settled": ["classify"], "include_deleted": True,
                                                     "changed_since": "2000-01-01T00:00:00Z"})
        assert r.status_code == 200, r.text
        assert [i["source_id"] for i in r.json()["items"]] == [sid]
        r = await c.post("/stages/rag/claim", json={"settled": ["nope"]})
        assert r.status_code == 404, r.text
