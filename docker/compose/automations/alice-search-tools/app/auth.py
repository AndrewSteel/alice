"""Access rules (PROJ-121/128).

Tools: only `admin` and `haushalt`; the role is read fresh from alice.users, never from a JWT. A failing lookup
(DB down, user inactive or unknown) denies access (AK-3, AK-4).
Thumbnails: Bearer JWT (RS256, public key) + the same fresh role check.
"""
from __future__ import annotations

import logging

import jwt

logger = logging.getLogger("alice-search-tools.auth")
ARCHIVE_ROLES = frozenset({"admin", "haushalt"})
NOT_SIGNED_IN, FORBIDDEN = "not_signed_in", "forbidden"


async def archive_allowed(store, user_id: str) -> bool:
    try:
        role = await store.archive_role(user_id)
    except Exception as exc:
        logger.warning("Role lookup failed: %s", exc.__class__.__name__)
        return False
    return role in ARCHIVE_ROLES


class Jwt:
    def __init__(self, public_key_path: str):
        self.path = public_key_path
        self._key: str | None = None

    def key(self) -> str:
        if self._key is None:
            if not self.path:
                raise RuntimeError("JWT_PUBLIC_KEY_PATH is not set")
            with open(self.path) as f:
                self._key = f.read()
        return self._key

    def user_id(self, authorization: str | None) -> str | None:
        """User id from a valid Bearer token, else None."""
        if not authorization or not authorization.startswith("Bearer "):
            return None
        try:
            payload = jwt.decode(authorization[7:], self.key(), algorithms=["RS256"])
        except jwt.InvalidTokenError:
            return None
        uid = payload.get("user_id") or payload.get("sub")
        return str(uid) if uid else None
