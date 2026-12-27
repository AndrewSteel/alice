"""JWT verification (RS256, public key only) for alice-finance-api."""
from __future__ import annotations

import logging
import os

import jwt

from .errors import ApiError

logger = logging.getLogger("alice-finance-api.auth")

JWT_ALGORITHM = "RS256"
ALLOWED_ROLES = {"admin", "haushalt"}

_public_key: str | None = None


def load_public_key() -> str:
    global _public_key
    if _public_key is not None:
        return _public_key
    path = os.environ.get("JWT_PUBLIC_KEY_PATH", "")
    if not path:
        raise RuntimeError("JWT_PUBLIC_KEY_PATH is not set")
    with open(path) as f:
        _public_key = f.read()
    return _public_key


def authorize(authorization: str | None) -> None:
    """401 without a valid Bearer JWT, 403 unless the role is admin or haushalt."""
    if not authorization or not authorization.startswith("Bearer "):
        raise ApiError(401, "unauthorized")
    token = authorization[len("Bearer "):]
    try:
        payload = jwt.decode(token, load_public_key(), algorithms=[JWT_ALGORITHM],
                             options={"require": ["exp"]})
    except jwt.InvalidTokenError:  # includes expired signature
        raise ApiError(401, "unauthorized")
    except RuntimeError:
        logger.error("JWT public key unavailable")
        raise ApiError(503, "auth_unavailable")
    if payload.get("role") not in ALLOWED_ROLES:
        raise ApiError(403, "forbidden")
