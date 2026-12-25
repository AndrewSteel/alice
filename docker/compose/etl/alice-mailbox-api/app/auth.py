"""JWT verification (RS256, public key only) for alice-mailbox-api."""
from __future__ import annotations

import logging
import os
import uuid
from dataclasses import dataclass

import jwt
from fastapi import Header, HTTPException

logger = logging.getLogger("alice-mailbox-api.auth")

JWT_PUBLIC_KEY_PATH = os.environ.get("JWT_PUBLIC_KEY_PATH", "")
JWT_ALGORITHM = "RS256"

_public_key: str | None = None


@dataclass(frozen=True)
class User:
    id: str
    role: str


def load_public_key() -> str:
    global _public_key
    if _public_key is not None:
        return _public_key
    if not JWT_PUBLIC_KEY_PATH:
        raise RuntimeError("JWT_PUBLIC_KEY_PATH is not set")
    with open(JWT_PUBLIC_KEY_PATH) as f:
        _public_key = f.read()
    return _public_key


def verify(authorization: str | None = Header(default=None)) -> User:
    """FastAPI dependency: verify signature and expiry of the Bearer JWT. 401 on any failure."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="unauthorized")
    token = authorization[len("Bearer "):]
    try:
        payload = jwt.decode(token, load_public_key(), algorithms=[JWT_ALGORITHM], options={"require": ["exp"]})
    except jwt.InvalidTokenError as exc:  # includes expired signature
        logger.warning("Invalid token: %s", exc.__class__.__name__)
        raise HTTPException(status_code=401, detail="unauthorized")
    except (RuntimeError, OSError) as exc:
        logger.error("JWT public key unavailable: %s", exc.__class__.__name__)
        raise HTTPException(status_code=503, detail="auth_unavailable")
    try:
        user_id = str(uuid.UUID(str(payload.get("sub") or payload.get("user_id"))))
    except ValueError:
        raise HTTPException(status_code=401, detail="unauthorized")
    role = payload.get("role")
    return User(user_id, role if isinstance(role, str) else "")
