"""AK-5: thumbnail delivery with login and role; internal tool endpoint."""
import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
import httpx

from app import main as main_mod
from app.main import app as fastapi_app


@pytest.fixture(scope="module")
def keys(tmp_path_factory):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    d = tmp_path_factory.mktemp("keys")
    pub = key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    (d / "pub.pem").write_bytes(pub)
    priv = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    return str(d / "pub.pem"), priv


@pytest.fixture
def client(app, keys, tmp_path):
    app.settings.thumbnail_dir = str(tmp_path)
    app.jwt = main_mod.auth.Jwt(keys[0])
    (tmp_path / "abcdefghijkl.jpg").write_bytes(b"\xff\xd8\xff\xe0JPEGDATA")
    fastapi_app.state.core = app
    # no lifespan: the fixtures bring the backends; same event loop as the database pool
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=fastapi_app), base_url="http://test")


def token(keys, uid, **claims):
    return "Bearer " + jwt.encode({"user_id": uid, "role": "admin", **claims}, keys[1], algorithm="RS256")


async def test_thumbnail_requires_login_and_role(client, keys, data):
    path = "/thumbnail/abcdefghijkl"
    assert (await client.get(path)).status_code == 401
    assert (await client.get(path, headers={"Authorization": "Bearer kaputt"})).status_code == 401
    guest = await data.user("guest")
    r = (await client.get(path, headers={"Authorization": token(keys, guest, role="haushalt")}))  # JWT claim is ignored
    assert r.status_code == 403
    inactive = await data.user("haushalt", active=False)
    assert (await client.get(path, headers={"Authorization": token(keys, inactive)})).status_code == 403
    for role in ("haushalt", "admin"):
        uid = await data.user(role)
        r = (await client.get(path, headers={"Authorization": token(keys, uid, role="guest")}))
        assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg" and r.content.startswith(b"\xff\xd8")


async def test_thumbnail_missing_or_malformed_id(client, keys, data):
    uid = await data.user("haushalt")
    h = {"Authorization": token(keys, uid)}
    assert (await client.get("/thumbnail/zzzzzzzzzzzz", headers=h)).status_code == 404   # no thumbnail (yet): placeholder in the UI
    assert (await client.get("/thumbnail/..%2F..%2Fetc", headers=h)).status_code in (404, 422)
    assert (await client.get("/thumbnail/3f2b8c1e-5d4a-4f6b-9a1c-0d2e7b8c9a10", headers=h)).status_code == 404


async def test_thumbnail_database_failure_is_forbidden(client, keys, data, monkeypatch, app):
    uid = await data.user("haushalt")

    async def boom(*a, **k):
        raise RuntimeError("db down")
    monkeypatch.setattr(app.store, "archive_role", boom)
    assert (await client.get("/thumbnail/abcdefghijkl", headers={"Authorization": token(keys, uid)})).status_code == 403


async def test_internal_tool_endpoint(client, data, weaviate):
    uid = await data.user("haushalt")
    r = (await client.post("/internal/tools/search_documents", json={"user_id": uid, "arguments": {"query": "x"}}))
    assert r.status_code == 200 and r.json()["kind"] == "document"
    guest = await data.user("guest")
    r = (await client.post("/internal/tools/search_documents", json={"user_id": guest, "arguments": {"query": "x"}}))
    assert r.json()["error"] == "access_denied"
    assert (await client.post("/internal/tools/search_documents", content=b"nope")).status_code == 400
