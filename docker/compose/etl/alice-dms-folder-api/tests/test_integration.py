"""Against a real PostgreSQL with the production schema (TEST_POSTGRES_DSN)."""
import asyncio

from tests.conftest import hdr

P = "/mnt/nas/pt139"


async def make(c, path, **kw):
    r = await c.post("/dms/folders", json={"path": path, **kw}, headers=hdr())
    assert r.status_code == 201, r.text
    return r.json()


async def test_create_list_sorted(dbclient):
    await make(dbclient, f"{P}/a-b")
    await make(dbclient, f"{P}/a/x", description="  desc  ")
    f = await make(dbclient, f"{P}//a/b/../")
    assert f["path"] == f"{P}/a" and f["enabled"] is True and f["description"] is None
    assert set(f) == {"id", "path", "description", "enabled", "created_at", "updated_at"}
    r = await dbclient.get("/dms/folders", headers=hdr())
    mine = [x["path"] for x in r.json()["folders"] if x["path"].startswith(P)]
    assert mine == [f"{P}/a", f"{P}/a/x", f"{P}/a-b"]


async def test_empty_list(dbclient, pool):
    await pool.execute("DELETE FROM alice.dms_watched_folders WHERE path LIKE '/mnt/nas/pt139%'")
    r = await dbclient.get("/dms/folders", headers=hdr())
    assert r.status_code == 200 and "folders" in r.json()


async def test_duplicates_and_overlap(dbclient):
    f = await make(dbclient, f"{P}/d")
    r = await dbclient.post("/dms/folders", json={"path": f"{P}/d/"}, headers=hdr())
    assert (r.status_code, r.json()) == (409, {"error": "path_exists"})
    await dbclient.put("/dms/folders", json={"id": f["id"], "enabled": False}, headers=hdr())
    r = await dbclient.post("/dms/folders", json={"path": f"{P}/d"}, headers=hdr())
    assert r.status_code == 409  # deactivated counts too
    await make(dbclient, f"{P}/d/sub")  # overlap allowed
    await make(dbclient, P)  # contains the others


async def test_concurrent_create(dbclient):
    rs = await asyncio.gather(*[dbclient.post("/dms/folders", json={"path": f"{P}/race"}, headers=hdr()) for _ in range(2)])
    assert sorted(r.status_code for r in rs) == [201, 409]


async def test_update_partial_ignores_legacy_fields(dbclient, pool):
    # PROJ-182: the columns are gone; fields of an old browser tab are ignored (EC-7)
    f = await make(dbclient, f"{P}/u", description="old")
    cols = {r["column_name"] for r in await pool.fetch(
        "SELECT column_name FROM information_schema.columns WHERE table_schema='alice' AND table_name='dms_watched_folders'")}
    assert "suggested_type" not in cols and "sort_order" not in cols
    r = await dbclient.put("/dms/folders", json={"id": f["id"], "enabled": False, "suggested_type": "Email", "sort_order": 1}, headers=hdr())
    assert r.status_code == 200 and r.json()["enabled"] is False and r.json()["description"] == "old"
    assert r.json()["path"] == f"{P}/u" and r.json()["updated_at"] >= f["updated_at"]
    r = await dbclient.put("/dms/folders", json={"id": f["id"], "description": None, "path": f"{P}/u2/"}, headers=hdr())
    assert r.json()["description"] is None and r.json()["path"] == f"{P}/u2" and r.json()["enabled"] is False
    r = await dbclient.post("/dms/folders", json={"path": f"{P}/legacy", "suggested_type": "Invoice", "sort_order": 3}, headers=hdr())
    assert r.status_code == 201


async def test_update_own_path_and_conflicts(dbclient):
    a = await make(dbclient, f"{P}/ua")
    b = await make(dbclient, f"{P}/ub")
    r = await dbclient.put("/dms/folders", json={"id": a["id"], "path": f"{P}/ua/"}, headers=hdr())
    assert r.status_code == 200
    r = await dbclient.put("/dms/folders", json={"id": a["id"], "path": b["path"]}, headers=hdr())
    assert (r.status_code, r.json()) == (409, {"error": "path_exists"})
    r = await dbclient.put("/dms/folders", json={"id": a["id"], "path": "/etc"}, headers=hdr())
    assert r.status_code == 400
    r = await dbclient.put("/dms/folders", json={"id": 2**31 - 1, "enabled": True}, headers=hdr())
    assert (r.status_code, r.json()) == (404, {"error": "folder_not_found"})


async def test_delete(dbclient):
    f = await make(dbclient, f"{P}/del")
    r = await dbclient.delete("/dms/folders", params={"id": f["id"]}, headers=hdr())
    assert r.status_code == 204 and r.content == b""
    r = await dbclient.delete("/dms/folders", params={"id": f["id"]}, headers=hdr())
    assert (r.status_code, r.json()) == (404, {"error": "folder_not_found"})


async def test_sql_special_characters_literal(dbclient, pool):
    path = f"{P}/o'; DROP TABLE alice.users;-- ä ö"
    f = await make(dbclient, path, description="%_\\'\"")
    assert f["path"] == path and f["description"] == "%_\\'\""


async def test_browse_conflicts(dbclient, tmp_path, monkeypatch):
    from app import main
    a = await make(dbclient, f"{P}/c/a")
    off = await make(dbclient, f"{P}/c/off")
    await dbclient.put("/dms/folders", json={"id": off["id"], "enabled": False}, headers=hdr())
    await make(dbclient, f"{P}/c/d/deep")
    monkeypatch.setattr(main, "_scan", lambda p: [("a", f"{p}/a"), ("d", f"{p}/d"), ("off", f"{p}/off"), ("z", f"{p}/z")])
    r = await dbclient.get("/dms/folders/browse", params={"path": f"{P}/c/"}, headers=hdr())
    assert r.status_code == 200
    body = r.json()
    assert body["path"] == f"{P}/c" and body["conflictType"] == "descendant"
    assert {e["name"]: e["conflictType"] for e in body["entries"]} == {"a": "exact", "d": "descendant", "off": None, "z": None}
    r = await dbclient.get("/dms/folders/browse", params={"path": f"{P}/c/a/x"}, headers=hdr())
    assert r.json()["conflictType"] == "ancestor"
    r = await dbclient.get("/dms/folders/browse", params={"path": f"{P}/c", "excludeFolderId": a["id"]}, headers=hdr())
    assert {e["name"]: e["conflictType"] for e in r.json()["entries"]}["a"] is None
    r = await dbclient.get("/dms/folders/browse", headers=hdr())
    assert r.json()["conflictType"] is None


async def test_database_unavailable(dbclient, monkeypatch):
    from app import db

    real = db.pool()

    class Broken:
        async def fetch(self, *a, **k):
            raise OSError("down")

        async def close(self):
            await real.close()
    monkeypatch.setattr(db, "_pool", Broken())
    r = await dbclient.get("/dms/folders", headers=hdr())
    assert (r.status_code, r.json()) == (503, {"error": "database_unavailable"})
