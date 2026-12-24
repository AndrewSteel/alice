"""Auth, input validation and 503 handling — no database needed (db layer is stubbed)."""
import time

import jwt
import pytest
from fastapi.testclient import TestClient

from app import db
from app.main import app
from tests.conftest import OTHER_PRIVATE, PRIVATE, USER_A

SID = "3f2b8c1e-5d4a-4f6b-9a1c-0d2e7b8c9a10"


def tok(key=PRIVATE, uid=USER_A, exp=3600, claim="sub"):
    return jwt.encode({claim: uid, "exp": int(time.time()) + exp}, key, algorithm="RS256")


def hdr(t=None):
    return {"Authorization": f"Bearer {t or tok()}"}


@pytest.fixture
def client(monkeypatch):
    async def noop(): ...
    monkeypatch.setattr(db, "init_pool", noop)
    monkeypatch.setattr(db, "close_pool", noop)
    with TestClient(app) as c:
        yield c


CALLS = [("get", "/sessions"), ("get", f"/sessions/messages?session_id={SID}"),
         ("patch", "/sessions"), ("delete", f"/sessions?session_id={SID}")]


@pytest.mark.parametrize("method,url", CALLS)
def test_missing_bad_expired_token_401(client, method, url):
    assert getattr(client, method)(url).status_code == 401
    assert getattr(client, method)(url, headers=hdr(tok(OTHER_PRIVATE))).status_code == 401
    assert getattr(client, method)(url, headers=hdr(tok(exp=-10))).status_code == 401
    forged = tok().rsplit(".", 1)[0] + ".AAAA"
    assert getattr(client, method)(url, headers=hdr(forged)).status_code == 401
    assert getattr(client, method)(url, headers=hdr(tok(uid="not-a-uuid"))).status_code == 401


def test_invalid_session_id_400(client):
    for bad in ("", "x", "'; DROP TABLE alice.sessions; --"):
        assert client.get("/sessions/messages", params={"session_id": bad}, headers=hdr()).status_code == 400
        assert client.delete("/sessions", params={"session_id": bad}, headers=hdr()).status_code == 400
        assert client.patch("/sessions", json={"session_id": bad, "title": "x"}, headers=hdr()).status_code == 400
    assert client.get("/sessions/messages", headers=hdr()).status_code == 400
    assert client.patch("/sessions", json={"title": "x"}, headers=hdr()).status_code == 400
    assert client.patch("/sessions", content="nope", headers=hdr()).status_code == 400


def test_rename_truncates_and_defaults_empty(client, monkeypatch):
    seen = []

    async def rename(sid, uid, title):
        seen.append(title)
        return True

    monkeypatch.setattr(db, "rename_session", rename)
    assert client.patch("/sessions", json={"session_id": SID, "title": "x" * 300}, headers=hdr()).json() == {"ok": True}
    assert client.patch("/sessions", json={"session_id": SID}, headers=hdr()).status_code == 200
    assert seen == ["x" * 255, ""]


def test_forbidden_when_not_owner(client, monkeypatch):
    async def no(*a):
        return False

    monkeypatch.setattr(db, "is_owner", no)
    monkeypatch.setattr(db, "rename_session", no)
    monkeypatch.setattr(db, "delete_session", no)
    for r in (client.get(f"/sessions/messages?session_id={SID}", headers=hdr()),
              client.patch("/sessions", json={"session_id": SID, "title": "t"}, headers=hdr()),
              client.delete(f"/sessions?session_id={SID}", headers=hdr())):
        assert r.status_code == 403 and r.json() == {"error": "Forbidden"}


def test_db_down_503(client, monkeypatch):
    async def down(*a):
        raise OSError("connection refused")

    monkeypatch.setattr(db, "list_sessions", down)
    r = client.get("/sessions", headers=hdr())
    assert r.status_code == 503 and "refused" not in r.text
