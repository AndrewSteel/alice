"""Auth, role rights, input validation, error format — no database and no mail server needed."""
import pytest
from fastapi.testclient import TestClient

from app import db
from app.main import app
from tests.conftest import ADMIN, GUEST, HOUSE, OTHER_PRIVATE, hdr, token

MID = "3f2b8c1e-5d4a-4f6b-9a1c-0d2e7b8c9a10"
GOOD = {"display_name": "Mail", "imap_host": "imap.example.invalid", "imap_username": "u", "password": "p"}


@pytest.fixture
def client(monkeypatch):
    async def noop(): ...
    monkeypatch.setattr(db, "init_pool", noop)
    monkeypatch.setattr(db, "close_pool", noop)
    with TestClient(app) as c:
        yield c


CALLS = [("get", "/mailboxes", None), ("post", "/mailboxes", GOOD), ("put", "/mailboxes", {"id": MID, "display_name": "x"}),
         ("delete", f"/mailboxes?id={MID}", None)]


@pytest.mark.parametrize("method,url,body", CALLS)
def test_missing_forged_expired_token_401(client, method, url, body):
    def call(headers=None):
        r = getattr(client, method)(url, headers=headers or {}, **({"json": body} if body else {}))
        return r
    assert call().status_code == 401
    assert call(hdr(key=OTHER_PRIVATE)).status_code == 401
    assert call(hdr(exp=-10)).status_code == 401
    assert call({"Authorization": "Bearer " + token().rsplit(".", 1)[0] + ".AAAA"}).json() == {"error": "unauthorized"}


@pytest.mark.parametrize("method,url,body", CALLS[1:])
def test_haushalt_cannot_write_guest_nothing_403(client, method, url, body):
    kw = {"json": body} if body else {}
    r = getattr(client, method)(url, headers=hdr(HOUSE), **kw)
    assert (r.status_code, r.json()) == (403, {"error": "forbidden"})
    for m, u, b in CALLS:
        r = getattr(client, m)(u, headers=hdr(GUEST), **({"json": b} if b else {}))
        assert (r.status_code, r.json()) == (403, {"error": "forbidden"})


@pytest.mark.parametrize("field,code", [("display_name", "display_name_required"), ("imap_host", "imap_host_required"),
                                        ("imap_username", "imap_username_required"), ("password", "password_required")])
def test_required_fields(client, field, code):
    for bad in ("MISSING", "", "   "):
        body = dict(GOOD)
        body.pop(field) if bad == "MISSING" else body.__setitem__(field, bad)
        if field == "password" and bad == "   ":
            continue  # a blank password is a password
        r = client.post("/mailboxes", json=body, headers=hdr())
        assert (r.status_code, r.json()) == (400, {"error": code})


@pytest.mark.parametrize("extra,code", [({"imap_port": 0}, "invalid_port"), ({"imap_port": 65536}, "invalid_port"),
                                         ({"imap_port": "993"}, "invalid_port"), ({"sync_interval": 0}, "invalid_sync_interval"),
                                         ({"sync_interval": 1441}, "invalid_sync_interval"),
                                         ({"start_date": "2026-13-01"}, "invalid_start_date"),
                                         ({"start_date": "yesterday"}, "invalid_start_date"),
                                         ({"display_name": "x" * 256}, "field_too_long"),
                                         ({"imap_host": "x" * 256}, "field_too_long"),
                                         ({"imap_username": "x" * 256}, "field_too_long")])
def test_invalid_values(client, extra, code):
    r = client.post("/mailboxes", json={**GOOD, **extra}, headers=hdr())
    assert (r.status_code, r.json()) == (400, {"error": code})
    if "display_name" not in extra or len(extra["display_name"]) > 0:
        r = client.put("/mailboxes", json={"id": MID, **extra}, headers=hdr())
        assert (r.status_code, r.json()) == (400, {"error": code})


def test_put_and_delete_id_checks(client):
    for bad in (None, "", "x", 5):
        r = client.put("/mailboxes", json={"id": bad, "display_name": "x"}, headers=hdr())
        assert (r.status_code, r.json()) == (400, {"error": "invalid_id"})
    for q in ("", "?id=", "?id=x", "?id=' OR 1=1 --"):
        r = client.delete("/mailboxes" + q, headers=hdr())
        assert (r.status_code, r.json()) == (400, {"error": "invalid_id"})
    r = client.put("/mailboxes", json={"id": MID, "password": ""}, headers=hdr())
    assert (r.status_code, r.json()) == (400, {"error": "no_fields"})


def test_invalid_json_and_unknown_route_use_error_format(client):
    r = client.post("/mailboxes", content=b"not json", headers=hdr())
    assert (r.status_code, r.json()) == (400, {"error": "invalid_request"})
    assert client.get("/nope", headers=hdr()).json() == {"error": "not_found"}
