"""Clients for the internal interfaces of alice-source-registry (wiki files, read-only) and alice-search-tools
(source details, PROJ-128). Both are only reachable inside the Docker network."""
from __future__ import annotations

import httpx

from .wiki import Unavailable


class Registry:
    def __init__(self, base_url: str, timeout: float, client: httpx.AsyncClient | None = None):
        self.http = client or httpx.AsyncClient(base_url=base_url, timeout=timeout)

    async def close(self) -> None:
        await self.http.aclose()

    async def _call(self, method: str, path: str, **kw):
        try:
            r = await self.http.request(method, path, **kw)
        except httpx.HTTPError as exc:
            raise Unavailable(f"Register nicht erreichbar: {exc.__class__.__name__}") from exc
        if r.status_code >= 400:
            raise Unavailable(f"Register antwortet {r.status_code}")
        return r.json()

    async def tree(self) -> dict:
        # scan=false: looking at the wiki must not commit anything
        return await self._call("GET", "/wiki/tree", params={"scan": "false"})

    async def read_files(self, paths: list[str]) -> dict[str, str | None]:
        out: dict[str, str | None] = {}
        for i in range(0, len(paths), 500):
            out.update((await self._call("POST", "/wiki/read", json={"paths": paths[i:i + 500]}))["files"])
        return out


class SearchTools:
    def __init__(self, base_url: str, timeout: float, client: httpx.AsyncClient | None = None):
        self.http = client or httpx.AsyncClient(base_url=base_url, timeout=timeout)

    async def close(self) -> None:
        await self.http.aclose()

    async def details(self, user_id: str, source_id: str, offset: int = 0) -> dict:
        """Result of get_source_details; failures come as {"error": ...} (also raised as Unavailable if the
        service cannot be reached)."""
        args: dict = {"source_id": source_id}
        if offset:
            args["offset"] = offset
        try:
            r = await self.http.post("/internal/tools/get_source_details", json={"user_id": user_id, "arguments": args})
        except httpx.HTTPError as exc:
            raise Unavailable(f"Such-Dienst nicht erreichbar: {exc.__class__.__name__}") from exc
        if r.status_code >= 500:
            raise Unavailable(f"Such-Dienst antwortet {r.status_code}")
        try:
            return r.json()
        except ValueError:
            raise Unavailable("Such-Dienst liefert keine Antwort") from None
