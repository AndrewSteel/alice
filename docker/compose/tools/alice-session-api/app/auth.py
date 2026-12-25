"""JWT verification (RS256, public key only) for alice-session-api."""
from __future__ import annotations

import logging
import os
import uuid

import jwt
from fastapi import Header, HTTPException

logger = logging.getLogger("alice-session-api.auth")

JWT_PUBLIC_KEY_PATH = os.environ.get("JWT_PUBLIC_KEY_PATH", "")
JWT_ALGORITHM = "RS256"

_public_key: str | None = None


def load_public_key() -> str:
    global _public_key
    if _public_key is not None:
        return _public_key
    if not JWT_PUBLIC_KEY_PATH:
        raise RuntimeError("JWT_PUBLIC_KEY_PATH is not set")
    with open(JWT_PUBLIC_KEY_PATH) as f:
        _public_key = f.read()
    return _public_key


def verify(authorization: str | None = Header(default=None)) -> str:
    """FastAPI dependency: verify the Bearer JWT, return the user id. 401 on any failure."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Unauthorized")
    token = authorization[len("Bearer "):]
    try:
        payload = jwt.decode(token, load_public_key(), algorithms=[JWT_ALGORITHM])
    except jwt.InvalidTokenError as exc:  # includes expired signature
        logger.warning("Invalid token: %s", exc)
        raise HTTPException(status_code=401, detail="Unauthorized")
    except RuntimeError as exc:
        logger.error("JWT public key unavailable: %s", exc)
        raise HTTPException(status_code=503, detail="Auth not configured")
    user_id = payload.get("sub") or payload.get("user_id")
    try:
        return str(uuid.UUID(str(user_id)))
    except ValueError:
        raise HTTPException(status_code=401, detail="Unauthorized")
