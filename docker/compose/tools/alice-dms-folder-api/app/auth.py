"""JWT verification (RS256, public key only), admin role required."""
from __future__ import annotations

import logging
import os

import jwt
from fastapi import Header, HTTPException

logger = logging.getLogger("alice-dms-folder-api.auth")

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


def require_admin(authorization: str | None = Header(default=None)) -> None:
    """FastAPI dependency: 401 on any token problem, 403 `forbidden` for a valid non-admin token."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="unauthorized")
    token = authorization[len("Bearer "):]
    try:
        payload = jwt.decode(token, load_public_key(), algorithms=[JWT_ALGORITHM])
    except jwt.InvalidTokenError as exc:  # includes expired signature
        logger.warning("Invalid token: %s", exc)
        raise HTTPException(status_code=401, detail="unauthorized")
    except RuntimeError as exc:
        logger.error("JWT public key unavailable: %s", exc)
        raise HTTPException(status_code=503, detail="service_unavailable")
    if payload.get("role") != "admin":
        raise HTTPException(status_code=403, detail="forbidden")
