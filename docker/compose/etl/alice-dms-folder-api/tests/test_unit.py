"""No database needed: paths, auth, input validation, browsing."""
import asyncio
import os

import pytest

from app import main
from app.paths import PathError, browse_path, conflict_type, sort_key, validate_folder_path
from tests.conftest import OTHER_PRIVATE, hdr, token


# ---- paths ----
def test_normalize_and_save_path():
    assert validate_folder_path("/mnt/nas//a/b/../c/") == "/mnt/nas/a/c"
    assert validate_folder_path("  /mnt/nas/Ü ä/x'; DROP--  ") == "/mnt/nas/Ü ä/x'; DROP--"


@pytest.mark.parametrize("raw,code", [
    ("/etc", "outside_mount"), ("/mnt/nas/../x", "outside_mount"), ("/mnt/nasx", "outside_mount"),
    ("mnt/nas/a", "outside_mount"), ("/mnt/nas/a\x00", "outside_mount"),
    ("", "path_required"), ("   ", "path_required"), (None, "path_required"), (5, "path_required"),
    ("/mnt/nas/" + "a" * 500, "path_too_long"), ("/mnt/nas", "path_is_mount"), ("/mnt/nas/", "path_is_mount"),
    ("/mnt/nas/a/..", "path_is_mount"),
])
def test_rejected_paths(raw, code):
    with pytest.raises(PathError) as e:
        validate_folder_path(raw)
    assert e.value.code == code


def test_browse_path():
    assert browse_path(None) == "/mnt/nas" and browse_path("") == "/mnt/nas"
    assert browse_path("/mnt/nas/a/") == "/mnt/nas/a"
    with pytest.raises(PathError):
        browse_path("/mnt/nas/../etc")


def test_sort_key_per_segment():
    paths = ["/mnt/nas/a-b", "/mnt/nas/a/x", "/mnt/nas/A", "/mnt/nas/a"]
    assert sorted(paths, key=sort_key) == ["/mnt/nas/A", "/mnt/nas/a", "/mnt/nas/a/x", "/mnt/nas/a-b"]


def test_conflict_rank():
    active = ["/mnt/nas/a", "/mnt/nas/a/b/c"]
    assert conflict_type("/mnt/nas/a", active) == "exact"
    assert conflict_type("/mnt/nas/a/z", active) == "ancestor"
    assert conflict_type("/mnt/nas/a/b", active) == "ancestor"  # below a AND contains a/b/c: ancestor wins
    assert conflict_type("/mnt/nas", active) is None
    assert conflict_type("/mnt/nas/ab", active) is None
    assert conflict_type("/mnt/nas/x", ["/mnt/nas/x/y"]) == "descendant"
    assert conflict_type("/mnt/nas/x", ["/mnt/nas"]) is None


# ---- auth (no DB reached) ----
ENDPOINTS = [("GET", "/dms/folders"), ("POST", "/dms/folders"), ("PUT", "/dms/folders"),
             ("DELETE", "/dms/folders?id=1"), ("GET", "/dms/folders/browse")]


@pytest.mark.parametrize("method,url", ENDPOINTS)
async def test_401(client, method, url):
    for headers in ({}, {"Authorization": "Bearer junk"}, hdr(key=OTHER_PRIVATE), hdr(exp=-10),
                    {"Authorization": "Basic x"}):
        r = await client.request(method, url, headers=headers)
        assert r.status_code == 401 and r.json() == {"error": "unauthorized"}


@pytest.mark.parametrize("method,url", ENDPOINTS)
@pytest.mark.parametrize("role", ["haushalt", "guest", "ADMIN", None])
async def test_403(client, method, url, role):
    h = {"Authorization": "Bearer " + token(role)} if role else {"Authorization": "Bearer " + token("x")}
    r = await client.request(method, url, headers=h)
    assert r.status_code == 403 and r.json() == {"error": "forbidden"}


# ---- input validation (rejected before any DB access) ----
async def test_create_validation(client):
    for body, code in [({}, "path_required"), ({"path": ""}, "path_required"), ({"path": "/etc"}, "outside_mount"),
                       ({"path": "/mnt/nas"}, "path_is_mount"), ({"path": "/mnt/nas/" + "a" * 500}, "path_too_long"),
                       ({"path": "/mnt/nas/a", "description": 5}, "invalid_body")]:
        r = await client.post("/dms/folders", json=body, headers=hdr())
        assert (r.status_code, r.json()) == (400, {"error": code}), body
    r = await client.post("/dms/folders", content=b"[1]", headers=hdr())
    assert r.status_code == 400


async def test_update_validation(client):
    for body, code in [({"path": "/mnt/nas/a"}, "invalid_id"), ({"id": "x", "path": "/mnt/nas/a"}, "invalid_id"),
                       ({"id": 0, "enabled": True}, "invalid_id"), ({"id": True, "enabled": True}, "invalid_id"),
                       ({"id": 2**31, "enabled": True}, "invalid_id"),
                       ({"id": 1}, "no_fields"), ({"id": 1, "suggested_type": "Invoice"}, "no_fields"),
                       ({"id": 1, "path": "/etc"}, "outside_mount"), ({"id": 1, "enabled": "yes"}, "invalid_body")]:
        r = await client.put("/dms/folders", json=body, headers=hdr())
        assert (r.status_code, r.json()) == (400, {"error": code}), body


@pytest.mark.parametrize("q", ["", "?id=abc", "?id=0", "?id=-1", "?id=1.5", "?id=99999999999"])
async def test_delete_invalid_id(client, q):
    r = await client.delete("/dms/folders" + q, headers=hdr())
    assert (r.status_code, r.json()) == (400, {"error": "invalid_id"})


async def test_browse_outside_mount_reads_nothing(client, monkeypatch):
    def boom(path):
        raise AssertionError("must not read")
    monkeypatch.setattr(main, "_scan", boom)
    for p in ["/etc", "/mnt/nas/../x", "/mnt/nasx"]:
        r = await client.get("/dms/folders/browse", params={"path": p}, headers=hdr())
        assert (r.status_code, r.json()) == (400, {"error": "outside_mount"})


# ---- browse errors (scan faked, DB faked) ----
@pytest.fixture
def no_db(monkeypatch):
    async def active(exclude):
        return ["/mnt/nas/a"]
    monkeypatch.setattr(main.db, "active_paths", active)


async def test_browse_errors(client, monkeypatch, no_db):
    for exc, status, code in [(FileNotFoundError(), 404, "path_not_found"), (NotADirectoryError(), 404, "path_not_found"),
                              (PermissionError(), 503, "path_not_readable"), (OSError(116, "stale"), 503, "nas_unreachable")]:
        def scan(path, exc=exc):
            raise exc
        monkeypatch.setattr(main, "_scan", scan)
        r = await client.get("/dms/folders/browse", params={"path": "/mnt/nas/q"}, headers=hdr())
        assert (r.status_code, r.json()) == (status, {"error": code})


async def test_browse_timeout(client, monkeypatch, no_db):
    import time
    monkeypatch.setattr(main, "BROWSE_TIMEOUT", 0.2)
    monkeypatch.setattr(main, "_scan", lambda p: time.sleep(1) or [])
    start = time.monotonic()
    r = await client.get("/dms/folders/browse", headers=hdr())
    assert (r.status_code, r.json()) == (503, {"error": "nas_unreachable"})
    assert time.monotonic() - start < 0.9


async def test_browse_real_directory(client, tmp_path, monkeypatch, no_db):
    # _scan against a real directory: dirs only, no files, no symlinks, sorted, non-UTF-8 name skipped
    (tmp_path / "b").mkdir(); (tmp_path / "a").mkdir(); (tmp_path / "file.txt").write_text("x")
    (tmp_path / "link").symlink_to(tmp_path / "a")
    os.mkdir(os.fsencode(str(tmp_path)) + b"/bad-\xff")
    assert main._scan(str(tmp_path)) == [("a", f"{tmp_path}/a"), ("b", f"{tmp_path}/b")]
