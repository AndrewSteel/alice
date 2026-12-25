"""IMAP password encryption. Same format and key as alice-mail-import (and the former alice-mail-reader):
AES-256-CBC, key = SHA-256 of MAIL_ENC_KEY, stored as "<iv hex>:<ciphertext hex>". Plaintext passwords
only live in memory and never appear in logs or responses."""
from __future__ import annotations

import hashlib
import os

from Crypto.Cipher import AES
from Crypto.Util.Padding import pad, unpad


class KeyMissing(Exception):
    """MAIL_ENC_KEY is not configured."""


class DecryptError(Exception):
    """The stored password cannot be decrypted (wrong key or damaged value). No details on purpose."""


def _key() -> bytes:
    secret = os.environ.get("MAIL_ENC_KEY", "")
    if not secret:
        raise KeyMissing()
    return hashlib.sha256(secret.encode()).digest()


def key_available() -> bool:
    return bool(os.environ.get("MAIL_ENC_KEY", ""))


def encrypt_password(plaintext: str) -> str:
    iv = os.urandom(16)
    cipher = AES.new(_key(), AES.MODE_CBC, iv)
    return iv.hex() + ":" + cipher.encrypt(pad(plaintext.encode("utf-8"), 16)).hex()


def decrypt_password(password_enc: str) -> str:
    key = _key()
    try:
        iv_hex, enc_hex = password_enc.split(":")
        cipher = AES.new(key, AES.MODE_CBC, bytes.fromhex(iv_hex))
        return unpad(cipher.decrypt(bytes.fromhex(enc_hex)), 16).decode("utf-8")
    except Exception:
        raise DecryptError() from None
