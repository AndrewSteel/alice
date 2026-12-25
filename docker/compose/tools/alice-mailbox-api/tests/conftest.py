"""
Fixtures. A throwaway RSA key pair is generated for the JWT tests. DB-backed tests need a PostgreSQL with
sql/init-schema.sql applied and are skipped unless TEST_POSTGRES_DSN is set (scripts/test-services.sh sets it).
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
os.environ["MAIL_ENC_KEY"] = "test-key-for-pytest"  # gitleaks:allow — test value

ADMIN = "d0000000-0000-0000-0000-0000000000a1"
HOUSE = "d0000000-0000-0000-0000-0000000000b1"
GUEST = "d0000000-0000-0000-0000-0000000000c1"
ROLES = {ADMIN: "admin", HOUSE: "haushalt", GUEST: "guest"}


def token(uid=ADMIN, role=None, key=PRIVATE, exp=600):
    return jwt.encode({"user_id": uid, "role": role or ROLES.get(uid, "guest"), "exp": int(time.time()) + exp},
                      key, algorithm="RS256")


def hdr(uid=ADMIN, **kw):
    return {"Authorization": "Bearer " + token(uid, **kw)}


@pytest.fixture
async def pool(monkeypatch):
    if not DSN:
        pytest.skip("TEST_POSTGRES_DSN not set")
    from app import db

    monkeypatch.setattr(db, "POSTGRES_DSN", DSN)
    await db.init_pool()
    p = db.pool()
    # Other services' tests (alice-mail-import) leave mailboxes in the shared throwaway database; the
    # duplicate check is global, so start from an empty table.
    await p.execute("DELETE FROM alice.imap_mailboxes")
    await p.execute("DELETE FROM alice.users WHERE id = ANY($1::uuid[])", list(ROLES))
    for uid, role in ROLES.items():
        await p.execute("INSERT INTO alice.users (id, username, display_name, role, is_active) "
                        "VALUES ($1::uuid, $2, $3, $4, TRUE)", uid, "mb-test-" + role, "Name " + role, role)
    yield p
    await p.execute("DELETE FROM alice.users WHERE id = ANY($1::uuid[])", list(ROLES))  # cascades to mailboxes
    await db.close_pool()
