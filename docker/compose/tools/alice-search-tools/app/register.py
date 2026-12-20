"""Client for the read interface of alice-source-registry (PROJ-115): register entry and source markdown."""
from __future__ import annotations

import httpx


class RegistryDown(Exception):
    """Register (or its repo) not reachable or timed out."""


class RegistryNotFound(Exception):
    pass


class RegistryLocked(Exception):
    """Markdown locked by an invalid hand edit (HTTP 423/409) or missing."""


class Registry:
    def __init__(self, base_url: str, timeout: float = 5.0, client: httpx.AsyncClient | None = None):
        self.http = client or httpx.AsyncClient(base_url=base_url, timeout=timeout)
        self.timeout = timeout

    async def close(self) -> None:
        await self.http.aclose()

    async def _get(self, path: str) -> dict:
        try:
            r = await self.http.get(path, timeout=self.timeout)
        except httpx.HTTPError as exc:
            raise RegistryDown(exc.__class__.__name__) from exc
        if r.status_code == 404:
            raise RegistryNotFound(path)
        if r.status_code in (409, 423):
            raise RegistryLocked(r.text[:300])
        if r.status_code >= 400:
            raise RegistryDown(f"HTTP {r.status_code}")
        return r.json()

    async def source(self, source_id: str) -> dict:
        return await self._get(f"/sources/{source_id}")

    async def document(self, source_id: str) -> dict:
        return await self._get(f"/sources/{source_id}/document")
