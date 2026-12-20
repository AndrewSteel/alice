"""Client for the internal interface of alice-source-registry (PROJ-115); alice-thumbnails reads markdowns, never writes them."""
from __future__ import annotations

from datetime import datetime

import httpx

THUMBNAIL = "thumbnail"
KINDS = ["document", "image", "email"]  # audio/video: stage skipped (PROJ-115)


class RegistryUnavailable(Exception):
    """Register (or its repo) not reachable: nothing counts as a failed attempt."""


class RegistryKeyProblem(Exception):
    """The key of the PDF password list is missing or wrong (PROJ-155 EC-8)."""


class RegistryConflict(Exception):
    """409: markdown locked by an invalid hand edit or missing, or the claim is no longer ours."""


class RegistryNotFound(Exception):
    pass


class RegistryError(Exception):
    pass


class RegistryClient:
    def __init__(self, base_url: str, timeout: float = 120, client: httpx.AsyncClient | None = None):
        self.http = client or httpx.AsyncClient(base_url=base_url, timeout=timeout)

    async def close(self) -> None:
        await self.http.aclose()

    async def _call(self, method: str, path: str, *, json=None):
        try:
            r = await self.http.request(method, path, json=json)
        except httpx.TransportError as exc:
            raise RegistryUnavailable(f"Register nicht erreichbar: {exc.__class__.__name__}") from exc
        if r.status_code == 503 and '"pdf_key_unavailable"' in r.text:
            raise RegistryKeyProblem("Schlüssel für PDF-Passwörter fehlt oder ist falsch")
        if r.status_code in (502, 503, 504):
            raise RegistryUnavailable(f"Register antwortet {r.status_code}: {r.text[:300]}")
        if r.status_code == 409:
            raise RegistryConflict(r.text[:500])
        if r.status_code == 404:
            raise RegistryNotFound(r.text[:300])
        if r.status_code >= 400:
            raise RegistryError(f"{method} {path}: {r.status_code} {r.text[:500]}")
        return r.json()

    async def claim(self, stage: str, limit: int, *, since: datetime | None = None,
                    before: datetime | None = None) -> dict:
        """Due work of `stage` for documents, images and mails; deleted sources never come (AK-2, AK-3)."""
        body: dict = {"limit": limit, "kinds": KINDS}
        if since is not None:
            body["registered_since"] = since.isoformat()
        if before is not None:
            body["registered_before"] = before.isoformat()
        return await self._call("POST", f"/stages/{stage}/claim", json=body)

    async def get_source(self, source_id: str) -> dict:
        return await self._call("GET", f"/sources/{source_id}")

    async def read_document(self, source_id: str) -> dict:
        return await self._call("GET", f"/sources/{source_id}/document")

    def _stage(self, source_id: str, stage: str, action: str) -> str:
        return f"/sources/{source_id}/stages/{stage}/{action}"

    async def done(self, source_id: str, stage: str, token: str, skipped: bool = False) -> dict:
        return await self._call("POST", self._stage(source_id, stage, "done"),
                                json={"token": token, "skipped": skipped})

    async def fail(self, source_id: str, stage: str, token: str, error: str, permanent: bool = False) -> dict:
        return await self._call("POST", self._stage(source_id, stage, "fail"),
                                json={"token": token, "error": error, "permanent": permanent})

    async def release(self, source_id: str, stage: str, token: str, delay_seconds: int = 0) -> dict:
        return await self._call("POST", self._stage(source_id, stage, "release"),
                                json={"token": token, "delay_seconds": max(0, min(86400, int(delay_seconds)))})

    async def heartbeat(self, source_id: str, stage: str, token: str) -> dict:
        return await self._call("POST", self._stage(source_id, stage, "heartbeat"), json={"token": token})

    async def pdf_passwords(self, source_id: str) -> list[list]:
        """Stored PDF passwords in clear text, the one that opened this source before first (PROJ-155)."""
        res = await self._call("GET", f"/sources/{source_id}/pdf-passwords")
        return [[i["id"], i["password"]] for i in res["items"]]

    async def pdf_password_used(self, source_id: str, password_id: int) -> dict:
        return await self._call("POST", f"/sources/{source_id}/pdf-passwords/used",
                                json={"password_id": password_id, "stage": THUMBNAIL})
