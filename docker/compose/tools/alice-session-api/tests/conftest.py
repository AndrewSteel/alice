"""
Fixtures. A throwaway RSA key pair is generated for the JWT tests. DB-backed
tests need a PostgreSQL with sql/init-schema.sql applied and are skipped unless
TEST_POSTGRES_DSN is set (scripts/test-services.sh sets it).
"""
import os
import tempfile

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

USER_A = "c0000000-0000-0000-0000-00000000000a"
USER_B = "c0000000-0000-0000-0000-00000000000b"


@pytest.fixture
async def pool(monkeypatch):
    if not DSN:
        pytest.skip("TEST_POSTGRES_DSN not set")
    from app import db

    monkeypatch.setattr(db, "POSTGRES_DSN", DSN)
    await db.init_pool()
    p = db.pool()
    await p.execute("DELETE FROM alice.users WHERE id = ANY($1::uuid[])", [USER_A, USER_B])
    for uid, name in ((USER_A, "sa-test-a"), (USER_B, "sa-test-b")):
        await p.execute("INSERT INTO alice.users (id, username, role, is_active) VALUES ($1::uuid, $2, 'haushalt', TRUE)",
                        uid, name)
    yield p
    await p.execute("DELETE FROM alice.users WHERE id = ANY($1::uuid[])", [USER_A, USER_B])
    await db.close_pool()
