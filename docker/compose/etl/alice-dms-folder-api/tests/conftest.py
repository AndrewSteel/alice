"""
Fixtures. A throwaway RSA key pair is generated for the JWT tests. DB-backed
tests need a PostgreSQL with sql/init-schema.sql applied and are skipped unless
TEST_POSTGRES_DSN is set (scripts/test-services.sh sets it).
"""
import os
import tempfile
import time

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

DSN = os.environ.get("TEST_POSTGRES_DSN")


def _keypair():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    priv = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                             serialization.NoEncryption()).decode()
    pub = key.public_key().public_bytes(serialization.Encoding.PEM,
                                        serialization.PublicFormat.SubjectPublicKeyInfo).decode()
    return priv, pub


PRIVATE, PUBLIC = _keypair()
OTHER_PRIVATE, _ = _keypair()
_pub_file = tempfile.NamedTemporaryFile("w", suffix=".pem", delete=False)
_pub_file.write(PUBLIC)
_pub_file.close()
os.environ["JWT_PUBLIC_KEY_PATH"] = _pub_file.name
os.environ.setdefault("POSTGRES_DSN", DSN or "postgresql://unused")


def token(role="admin", key=None, exp=600):
    return jwt.encode({"sub": "c0000000-0000-0000-0000-00000000000a", "role": role,
                       "exp": int(time.time()) + exp}, key or PRIVATE, "RS256")


def hdr(role="admin", **kw):
    return {"Authorization": "Bearer " + token(role, **kw)}


@pytest.fixture
def client():
    """App without a database: DB-free tests (auth, input validation)."""
    from httpx import ASGITransport, AsyncClient

    from app.main import app

    return AsyncClient(transport=ASGITransport(app=app), base_url="http://t")


@pytest.fixture
async def pool(monkeypatch):
    if not DSN:
        pytest.skip("TEST_POSTGRES_DSN not set")
    from app import db

    monkeypatch.setattr(db, "POSTGRES_DSN", DSN)
    await db.init_pool()
    p = db.pool()
    await p.execute("DELETE FROM alice.dms_watched_folders WHERE path LIKE '/mnt/nas/pt139%'")
    yield p
    await p.execute("DELETE FROM alice.dms_watched_folders WHERE path LIKE '/mnt/nas/pt139%'")
    await db.close_pool()


@pytest.fixture
async def dbclient(pool):
    from httpx import ASGITransport, AsyncClient

    from app.main import app

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        yield c
