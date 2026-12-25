"""Against a real PostgreSQL with the production schema (TEST_POSTGRES_DSN) and a fake IMAP server."""
import asyncio
import logging
import os

import pytest
from httpx import ASGITransport, AsyncClient

from app import crypto
from tests.conftest import ADMIN, GUEST, HOUSE, hdr
from tests.fakeimap import FakeImap

LISTED = {"id", "display_name", "imap_host", "imap_port", "imap_username", "ssl_enabled", "sync_interval",
          "start_date", "owner_name", "status", "last_error", "mails_indexed", "last_synced_at", "created_at"}
HOUSEHOLD = {"id", "display_name", "status", "last_error", "mails_indexed", "last_synced_at"}


@pytest.fixture
async def client(pool):
    from app.main import app

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        yield c


@pytest.fixture
def imap():
    s = FakeImap()
    yield s
    s.close()


def body(imap, **kw):
    return {"display_name": "Privat", "imap_host": "127.0.0.1", "imap_port": imap.port, "imap_username": imap.username,
            "password": imap.password, "ssl_enabled": False, **kw}


async def row(pool, mid):
    return await pool.fetchrow("SELECT * FROM alice.imap_mailboxes WHERE id = $1::uuid", mid)


async def count(pool):
    return await pool.fetchval("SELECT COUNT(*) FROM alice.imap_mailboxes WHERE owner_id = $1::uuid", ADMIN)


async def create(client, imap, **kw):
    r = await client.post("/mailboxes", json=body(imap, **kw), headers=hdr())
    assert r.status_code == 201, r.text
    return r.json()


# ---------------------------------------------------------------- list
async def test_list_admin_and_household(pool, client, imap):
    assert (await client.get("/mailboxes", headers=hdr())).json() == {"mailboxes": []}
    a = await create(client, imap, display_name="A")
    await pool.execute("UPDATE alice.imap_mailboxes SET created_at = NOW() - INTERVAL '1 day' WHERE id = $1::uuid", a["id"])
    b = await create(client, imap, display_name="B", imap_host="localhost")
    await pool.execute("UPDATE alice.imap_mailboxes SET status = 'error', last_error = 'login_rejected' WHERE id = $1::uuid", a["id"])
    admin = (await client.get("/mailboxes", headers=hdr())).json()["mailboxes"]
    assert [m["display_name"] for m in admin] == ["B", "A"] and set(admin[0]) == LISTED
    assert admin[0]["owner_name"] == "Name admin" and admin[1]["last_error"] == "login_rejected"
    house = (await client.get("/mailboxes", headers=hdr(HOUSE))).json()["mailboxes"]
    assert [m["id"] for m in house] == [b["id"], a["id"]] and all(set(m) == HOUSEHOLD for m in house)
    assert (await client.get("/mailboxes", headers=hdr(GUEST))).status_code == 403


async def test_old_last_error_sentence_hidden_from_household(pool, client, imap):
    m = await create(client, imap)
    sentence = "Server imap.secret-host.example nicht gefunden"
    await pool.execute("UPDATE alice.imap_mailboxes SET status='error', last_error=$2 WHERE id=$1::uuid", m["id"], sentence)
    assert (await client.get("/mailboxes", headers=hdr(HOUSE))).json()["mailboxes"][0]["last_error"] == "imap_error"
    assert (await client.get("/mailboxes", headers=hdr())).json()["mailboxes"][0]["last_error"] == sentence


async def test_no_password_in_any_response(pool, client, imap):
    m = await create(client, imap)
    enc = await pool.fetchval("SELECT password_enc FROM alice.imap_mailboxes WHERE id=$1::uuid", m["id"])
    texts = [(await client.get("/mailboxes", headers=hdr())).text, str(m),
             (await client.put("/mailboxes", json={"id": m["id"], "display_name": "N"}, headers=hdr())).text,
             (await client.post("/mailboxes", json=body(imap, password="wrong"), headers=hdr())).text]
    for t in texts:
        assert "password" not in t and imap.password not in t and enc not in t


# ---------------------------------------------------------------- create
async def test_create_success_defaults_and_format(pool, client, imap):
    r = await client.post("/mailboxes", json={k: v for k, v in body(imap).items() if k not in ("imap_port", "ssl_enabled")}
                          | {"imap_port": imap.port, "ssl_enabled": False}, headers=hdr())
    m = r.json()
    assert r.status_code == 201 and set(m) == LISTED
    assert (m["status"], m["last_error"], m["owner_name"], m["mails_indexed"]) == ("active", None, "Name admin", 0)
    db = await row(pool, m["id"])
    assert str(db["owner_id"]) == ADMIN and db["next_sync_at"] is not None
    assert crypto.decrypt_password(db["password_enc"]) == imap.password
    assert imap.commands.count("LOGIN") == 1


async def test_create_defaults(pool, client, imap, monkeypatch):
    from app import main

    seen = {}

    async def fake(host, port, use_ssl, user, pw):
        seen.update(port=port, ssl=use_ssl)

    monkeypatch.setattr(main, "test_connection", fake)
    r = await client.post("/mailboxes", json={"display_name": " D ", "imap_host": " h.example.invalid ",
                                              "imap_username": "u", "password": "p"}, headers=hdr())
    m = r.json()
    assert r.status_code == 201 and seen == {"port": 993, "ssl": True}
    assert (m["imap_port"], m["ssl_enabled"], m["sync_interval"], m["start_date"]) == (993, True, 15, None)
    assert (m["display_name"], m["imap_host"]) == ("D", "h.example.invalid")


async def test_create_with_failed_test_saves_nothing(pool, client, imap):
    r = await client.post("/mailboxes", json=body(imap, password="wrong"), headers=hdr())
    assert (r.status_code, r.json()) == (422, {"error": "login_rejected"})
    r2 = await client.post("/mailboxes", json=body(imap, imap_port=1), headers=hdr())
    assert r2.status_code == 422 and r2.json()["error"] == "server_unreachable"
    assert await count(pool) == 0


async def test_create_timeout_is_422_within_15s(pool, client, monkeypatch):
    from app import imapcheck

    monkeypatch.setattr(imapcheck, "DEADLINE_SECONDS", 0.5)
    s = FakeImap(hang=True)
    try:
        r = await client.post("/mailboxes", json=body(s), headers=hdr())
    finally:
        s.close()
    assert (r.status_code, r.json()) == (422, {"error": "connection_timeout"}) and await count(pool) == 0


async def test_validation_does_not_contact_server(pool, client, imap):
    for bad in ({"display_name": ""}, {"imap_port": 0}, {"sync_interval": 5000}, {"start_date": "x"}):
        r = await client.post("/mailboxes", json=body(imap, **bad), headers=hdr())
        assert r.status_code == 400
    assert imap.logins == 0 and await count(pool) == 0


async def test_duplicate_409_without_contact(pool, client, imap):
    await create(client, imap, imap_host="127.0.0.1")
    logins = imap.logins
    r = await client.post("/mailboxes", json=body(imap, imap_host=" 127.0.0.1 ", imap_username=imap.username.upper()), headers=hdr())
    assert (r.status_code, r.json()) == (409, {"error": "mailbox_exists"})
    assert imap.logins == logins and await count(pool) == 1


async def test_concurrent_creates_yield_one(pool, client, imap):
    rs = await asyncio.gather(*[client.post("/mailboxes", json=body(imap), headers=hdr()) for _ in range(5)])
    assert sorted(r.status_code for r in rs).count(201) == 1 and await count(pool) == 1
    assert {r.status_code for r in rs} <= {201, 409}


async def test_password_roundtrip_with_special_chars(pool, client, imap):
    pw = "Pä ss\"wört\\ß 日本"
    m = await create(client, imap, password=imap.password)  # stored via the API
    enc = crypto.encrypt_password(pw)  # same helper the API uses; format "<iv>:<cipher>" of the import
    iv, ct = enc.split(":")
    assert len(bytes.fromhex(iv)) == 16 and crypto.decrypt_password(enc) == pw
    from Crypto.Cipher import AES  # independent decryption like alice-mail-import does it
    import hashlib
    from Crypto.Util.Padding import unpad
    plain = unpad(AES.new(hashlib.sha256(os.environ["MAIL_ENC_KEY"].encode()).digest(), AES.MODE_CBC,
                          bytes.fromhex(iv)).decrypt(bytes.fromhex(ct)), 16).decode()
    assert plain == pw


async def test_key_missing_503(pool, client, imap, monkeypatch):
    monkeypatch.delenv("MAIL_ENC_KEY")
    m = None
    r = await client.post("/mailboxes", json=body(imap), headers=hdr())
    assert (r.status_code, r.json()) == (503, {"error": "encryption_unavailable"}) and await count(pool) == 0
    monkeypatch.setenv("MAIL_ENC_KEY", "test-key-for-pytest")
    m = await create(client, imap)
    monkeypatch.delenv("MAIL_ENC_KEY")
    assert (await client.get("/mailboxes", headers=hdr())).status_code == 200
    r = await client.put("/mailboxes", json={"id": m["id"], "password": "new"}, headers=hdr())
    assert r.status_code == 503 and r.json() == {"error": "encryption_unavailable"}
    r = await client.put("/mailboxes", json={"id": m["id"], "display_name": "Neu"}, headers=hdr())
    assert r.status_code == 200 and r.json()["display_name"] == "Neu"
    assert (await client.delete(f"/mailboxes?id={m['id']}", headers=hdr())).status_code == 204


# ---------------------------------------------------------------- update
async def test_update_partial_no_test_keeps_status(pool, client, imap):
    m = await create(client, imap)
    await pool.execute("UPDATE alice.imap_mailboxes SET status='error', last_error='tls_failed', "
                       "next_sync_at = NOW() + INTERVAL '1 hour' WHERE id=$1::uuid", m["id"])
    before = await row(pool, m["id"])
    logins = imap.logins
    # the WebApp sends all fields; only name and interval differ
    r = await client.put("/mailboxes", json={"id": m["id"], **body(imap, display_name="Neu", sync_interval=30, password="")},
                         headers=hdr())
    assert r.status_code == 200 and set(r.json()) == LISTED
    assert (r.json()["display_name"], r.json()["sync_interval"], r.json()["status"], r.json()["last_error"]) == ("Neu", 30, "error", "tls_failed")
    after = await row(pool, m["id"])
    assert imap.logins == logins and after["next_sync_at"] == before["next_sync_at"]
    assert after["password_enc"] == before["password_enc"] and after["imap_host"] == before["imap_host"]


async def test_update_start_date_sets_due_without_test(pool, client, imap):
    m = await create(client, imap)
    await pool.execute("UPDATE alice.imap_mailboxes SET next_sync_at = NOW() + INTERVAL '1 hour' WHERE id=$1::uuid", m["id"])
    r = await client.put("/mailboxes", json={"id": m["id"], "start_date": "2026-01-02"}, headers=hdr())
    assert r.json()["start_date"] == "2026-01-02"
    assert (await row(pool, m["id"]))["next_sync_at"].timestamp() < (await pool.fetchval("SELECT NOW()")).timestamp() + 1
    r = await client.put("/mailboxes", json={"id": m["id"], "start_date": None}, headers=hdr())
    assert r.json()["start_date"] is None


async def test_update_credentials_tested_and_status_reset(pool, client, imap):
    m = await create(client, imap)
    await pool.execute("UPDATE alice.imap_mailboxes SET status='error', last_error='login_rejected', "
                       "next_sync_at = NOW() + INTERVAL '1 hour' WHERE id=$1::uuid", m["id"])
    imap.password = "new-secret"
    logins = imap.logins
    r = await client.put("/mailboxes", json={"id": m["id"], "password": "new-secret"}, headers=hdr())
    assert r.status_code == 200 and (r.json()["status"], r.json()["last_error"]) == ("active", None)
    assert imap.logins == logins + 1
    db = await row(pool, m["id"])
    assert crypto.decrypt_password(db["password_enc"]) == "new-secret" and db["next_sync_at"] <= await pool.fetchval("SELECT NOW()")


async def test_update_host_change_uses_stored_password(pool, client, imap):
    m = await create(client, imap, imap_host="localhost")
    r = await client.put("/mailboxes", json={"id": m["id"], "imap_host": "127.0.0.1"}, headers=hdr())
    assert r.status_code == 200 and r.json()["imap_host"] == "127.0.0.1" and imap.logins == 2


async def test_update_failed_test_leaves_mailbox_unchanged(pool, client, imap):
    m = await create(client, imap)
    before = await row(pool, m["id"])
    r = await client.put("/mailboxes", json={"id": m["id"], "display_name": "Neu", "password": "wrong"}, headers=hdr())
    assert (r.status_code, r.json()) == (422, {"error": "login_rejected"})
    assert dict(await row(pool, m["id"])) == dict(before)


async def test_update_unreadable_stored_password(pool, client, imap):
    m = await create(client, imap)
    await pool.execute("UPDATE alice.imap_mailboxes SET password_enc = 'garbage' WHERE id=$1::uuid", m["id"])
    r = await client.put("/mailboxes", json={"id": m["id"], "imap_port": imap.port, "imap_host": "localhost"}, headers=hdr())
    assert (r.status_code, r.json()) == (422, {"error": "password_unreadable"})
    r = await client.put("/mailboxes", json={"id": m["id"], "imap_host": "localhost", "password": imap.password}, headers=hdr())
    assert r.status_code == 200


async def test_update_duplicate_rules(pool, client, imap):
    a = await create(client, imap)  # 127.0.0.1
    b = await create(client, imap, imap_host="localhost")
    r = await client.put("/mailboxes", json={"id": b["id"], "imap_host": " 127.0.0.1 "}, headers=hdr())
    assert (r.status_code, r.json()) == (409, {"error": "mailbox_exists"})
    # existing duplicates stay editable when the credentials do not change
    await pool.execute("UPDATE alice.imap_mailboxes SET imap_host = '127.0.0.1' WHERE id=$1::uuid", b["id"])
    logins = imap.logins
    r = await client.put("/mailboxes", json={"id": b["id"], "imap_host": "127.0.0.1", "display_name": "X"}, headers=hdr())
    assert r.status_code == 200 and imap.logins == logins
    # the mailbox itself does not count
    r = await client.put("/mailboxes", json={"id": a["id"], "imap_host": "127.0.0.1", "imap_port": imap.port}, headers=hdr())
    assert r.status_code == 200


async def test_update_errors(pool, client, imap):
    unknown = "11111111-1111-1111-1111-111111111111"
    r = await client.put("/mailboxes", json={"id": unknown, "display_name": "x"}, headers=hdr())
    assert (r.status_code, r.json()) == (404, {"error": "mailbox_not_found"})
    m = await create(client, imap)
    for b, code in (({"id": "x", "display_name": "a"}, "invalid_id"), ({"id": m["id"]}, "no_fields"),
                    ({"id": m["id"], "password": ""}, "no_fields")):
        r = await client.put("/mailboxes", json=b, headers=hdr())
        assert (r.status_code, r.json()) == (400, {"error": code})


async def test_deleted_during_test_is_404(pool, client, imap, monkeypatch):
    from app import main

    m = await create(client, imap)

    async def slow(*a):
        await pool.execute("DELETE FROM alice.imap_mailboxes WHERE id=$1::uuid", m["id"])

    monkeypatch.setattr(main, "test_connection", slow)
    r = await client.put("/mailboxes", json={"id": m["id"], "password": "x"}, headers=hdr())
    assert (r.status_code, r.json()) == (404, {"error": "mailbox_not_found"})


async def test_hanging_test_does_not_block_other_requests(pool, client, imap, monkeypatch):
    from app import imapcheck

    monkeypatch.setattr(imapcheck, "DEADLINE_SECONDS", 2.0)
    s = FakeImap(hang=True)
    try:
        slow = asyncio.create_task(client.post("/mailboxes", json=body(s), headers=hdr()))
        await asyncio.sleep(0.3)
        r = await asyncio.wait_for(client.get("/mailboxes", headers=hdr()), 1.0)
        assert r.status_code == 200
        assert (await slow).status_code == 422
    finally:
        s.close()


# ---------------------------------------------------------------- delete
async def test_delete_only_mailbox_row(pool, client, imap):
    m = await create(client, imap)
    other = await create(client, imap, imap_host="localhost")
    await pool.execute("INSERT INTO alice.mail_import_mailboxes (mailbox_id, archive_key) VALUES ($1::uuid, 'k-test-140')", m["id"])
    r = await client.delete(f"/mailboxes?id={m['id']}", headers=hdr())
    assert r.status_code == 204 and r.content == b""
    assert await row(pool, m["id"]) is None and await row(pool, other["id"]) is not None
    assert await pool.fetchval("SELECT COUNT(*) FROM alice.mail_import_mailboxes WHERE archive_key='k-test-140'") == 1
    await pool.execute("DELETE FROM alice.mail_import_mailboxes WHERE archive_key='k-test-140'")
    r = await client.delete(f"/mailboxes?id={m['id']}", headers=hdr())
    assert (r.status_code, r.json()) == (404, {"error": "mailbox_not_found"})
    assert (await client.delete("/mailboxes?id=zzz", headers=hdr())).json() == {"error": "invalid_id"}


async def test_household_cannot_write(pool, client, imap):
    m = await create(client, imap)
    logins = imap.logins
    assert (await client.delete(f"/mailboxes?id={m['id']}", headers=hdr(HOUSE))).status_code == 403
    assert (await client.put("/mailboxes", json={"id": m["id"], "password": "x"}, headers=hdr(HOUSE))).status_code == 403
    assert (await client.post("/mailboxes", json=body(imap), headers=hdr(HOUSE))).status_code == 403
    assert imap.logins == logins and await row(pool, m["id"]) is not None


# ---------------------------------------------------------------- logs
async def test_logs_contain_no_password_or_key(pool, client, imap, caplog):
    caplog.set_level(logging.DEBUG)
    m = await create(client, imap, password=imap.password)
    await client.post("/mailboxes", json=body(imap, password="wrong-pw-xyz"), headers=hdr())
    await client.put("/mailboxes", json={"id": m["id"], "password": "other-pw-xyz"}, headers=hdr())
    log = caplog.text
    for secret in (imap.password, "wrong-pw-xyz", "other-pw-xyz", os.environ["MAIL_ENC_KEY"]):
        assert secret not in log
