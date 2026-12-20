"""PDF password interface (PROJ-155): right can_manage_dms_folders, pass-through to the register."""
import pytest

from tests.conftest import USERS

PATH = "/etl/pdf-passwords"


@pytest.fixture
async def pw_env(env):
    from cryptography.fernet import Fernet

    env.reg.s.pdf_password_key = Fernet.generate_key().decode()
    await env.execute("TRUNCATE alice.pdf_passwords CASCADE")
    uid = USERS["admin"][0]
    await env.execute("INSERT INTO alice.permissions_system (user_id, can_manage_dms_folders) VALUES ($1::uuid, TRUE) "
                      "ON CONFLICT (user_id) DO UPDATE SET can_manage_dms_folders = TRUE", uid)
    yield env
    await env.execute("DELETE FROM alice.permissions_system WHERE user_id = ANY($1::uuid[])",
                      [u[0] for u in USERS.values()])


async def test_401_and_403(pw_env):  # AK-2, AK-3
    env = pw_env
    for h in ({}, {"Authorization": "Bearer nonsense"}):
        assert (await env.http.get(PATH, headers=h)).status_code == 401
        assert (await env.http.post(PATH, headers=h, json={"password": "x"})).status_code == 401
    calls = [
        ("GET", PATH, None), ("POST", PATH, {"password": "x"}), ("PUT", f"{PATH}/1", {"password": "y"}),
        ("DELETE", f"{PATH}/1", None), ("GET", f"{PATH}/1/reveal", None)]
    for role in ("haushalt", "guest"):
        for method, path, body in calls:
            r = await env.http.request(method, path, headers=env.headers(role), json=body)
            assert r.status_code == 403, (role, method, path)
    assert (await env.fetchval("SELECT count(*) FROM alice.pdf_passwords")) == 0


async def test_right_not_role_decides(pw_env):
    env = pw_env
    uid = USERS["haushalt"][0]  # a haushalt user who was given the right works
    await env.execute("INSERT INTO alice.permissions_system (user_id, can_manage_dms_folders) VALUES ($1::uuid, TRUE)",
                      uid)
    assert (await env.http.get(PATH, headers=env.headers("haushalt"))).status_code == 200
    await env.execute("UPDATE alice.permissions_system SET can_manage_dms_folders = FALSE WHERE user_id = $1::uuid",
                      USERS["admin"][0])  # an admin without the right does not
    assert (await env.http.get(PATH, headers=env.headers("admin"))).status_code == 403


async def test_flow_and_duplicate_label(pw_env):  # AK-4–10
    env = pw_env
    h = env.headers()
    r = await env.http.post(PATH, headers=h, json={"password": "Geheim1", "label": "Bank"})
    assert r.status_code == 200, r.text
    pid = r.json()["id"]
    lst = (await env.http.get(PATH, headers=h)).json()
    assert lst["items"][0]["label"] == "Bank" and lst["items"][0]["decrypted_count"] == 0
    assert "Geheim1" not in (await env.http.get(PATH, headers=h)).text
    assert (await env.http.get(f"{PATH}/{pid}/reveal", headers=h)).json()["password"] == "Geheim1"
    d = await env.http.post(PATH, headers=h, json={"password": "Geheim1"})
    assert d.status_code == 409 and d.json()["label"] == "Bank"
    assert (await env.http.post(PATH, headers=h, json={"password": ""})).status_code == 422
    assert (await env.http.post(PATH, headers=h, json={"password": "x" * 257})).status_code == 422
    assert (await env.http.put(f"{PATH}/{pid}", headers=h, json={"label": "Neu"})).status_code == 200
    assert (await env.http.get(PATH, headers=h)).json()["items"][0]["label"] == "Neu"
    assert (await env.http.delete(f"{PATH}/{pid}", headers=h)).status_code == 200
    assert (await env.http.get(PATH, headers=h)).json()["items"] == []


async def test_retry_event_has_admin_name(pw_env):  # AK-22
    env = pw_env
    sid = await env.source(1, states={"extract": "failed_permanent", "thumbnail": "failed_permanent"},
                           error="PDF ist passwortgeschützt")
    r = await env.http.post(PATH, headers=env.headers(), json={"password": "pw-1"})
    assert r.json()["retried"] == 1
    msg = await env.fetchval("SELECT message FROM alice.source_events WHERE source_id = $1", sid)
    assert msg == f"Neuversuch nach neuem PDF-Passwort (von {USERS['admin'][1]})"


async def test_key_missing_message(pw_env):  # EC-8
    env = pw_env
    env.reg.s.pdf_password_key = ""
    r = await env.http.post(PATH, headers=env.headers(), json={"password": "x"})
    assert r.status_code == 503 and r.json()["error"] == "pdf_key_unavailable"
    assert (await env.http.get(PATH, headers=env.headers())).json()["key_ok"] is False
