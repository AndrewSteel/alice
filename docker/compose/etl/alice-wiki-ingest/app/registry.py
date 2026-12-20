"""Client for the internal interface of alice-source-registry (PROJ-115, wiki endpoints PROJ-129)."""
from __future__ import annotations

from datetime import datetime

import httpx

STAGE = "wiki"
KINDS = ["document", "email", "image"]


class RegistryUnavailable(Exception):
    """Register (or its repo) not reachable: nothing counts as a failed attempt."""


class RegistryConflict(Exception):
    """409: markdown locked / missing, or the claim is no longer ours."""


class RegistryError(Exception):
    pass


class RegistryClient:
    def __init__(self, base_url: str, timeout: float = 120, client: httpx.AsyncClient | None = None):
        self.http = client or httpx.AsyncClient(base_url=base_url, timeout=timeout)

    async def close(self) -> None:
        await self.http.aclose()

    async def _call(self, method: str, path: str, *, json_body=None, params=None):
        try:
            r = await self.http.request(method, path, json=json_body, params=params)
        except httpx.TransportError as exc:
            raise RegistryUnavailable(f"Register nicht erreichbar: {exc.__class__.__name__}") from exc
        if r.status_code in (502, 503, 504):
            raise RegistryUnavailable(f"Register antwortet {r.status_code}: {r.text[:300]}")
        if r.status_code == 409:
            raise RegistryConflict(r.text[:500])
        if r.status_code >= 400:
            raise RegistryError(f"{method} {path}: {r.status_code} {r.text[:500]}")
        return r.json()

    async def claim(self, limit: int, changed_since: datetime | None = None, source_ids: list[str] | None = None,
                    kinds: list[str] | None = None) -> dict:
        """Due wiki work: documents and mails after `extract` with `classify` done or failed_permanent
        (AK-2, AK-3), images (skipped without LLM, AK-5); deleted sources come along (AK-29).
        `changed_since`: only work that became due since then (new before backlog, AK-33)."""
        body = {"limit": limit, "kinds": kinds or KINDS, "requires": ["extract"], "settled": ["classify"],
                "include_deleted": True}
        if changed_since is not None:
            body["changed_since"] = changed_since.isoformat()
        if source_ids:
            body["source_ids"] = source_ids
        return await self._call("POST", f"/stages/{STAGE}/claim", json_body=body)

    async def stage_ids(self, after: str | None = None, limit: int = 5000) -> list[str]:
        params = {"kind": ["document", "email"], "limit": limit}
        if after:
            params["after"] = after
        return (await self._call("GET", f"/stages/{STAGE}/ids", params=params))["ids"]

    async def read_document(self, source_id: str) -> dict:
        return await self._call("GET", f"/sources/{source_id}/document")

    async def get_source(self, source_id: str) -> dict:
        return await self._call("GET", f"/sources/{source_id}")

    def _stage(self, source_id: str, action: str) -> str:
        return f"/sources/{source_id}/stages/{STAGE}/{action}"

    async def done(self, source_id: str, token: str, skipped: bool = False) -> dict:
        return await self._call("POST", self._stage(source_id, "done"), json_body={"token": token, "skipped": skipped})

    async def fail(self, source_id: str, token: str, error: str) -> dict:
        return await self._call("POST", self._stage(source_id, "fail"), json_body={"token": token, "error": error})

    async def release(self, source_id: str, token: str, delay_seconds: int = 0) -> dict:
        return await self._call("POST", self._stage(source_id, "release"),
                                json_body={"token": token, "delay_seconds": delay_seconds})

    async def heartbeat(self, source_id: str, token: str) -> dict:
        return await self._call("POST", self._stage(source_id, "heartbeat"), json_body={"token": token})

    async def retry(self, source_id: str) -> dict:
        return await self._call("POST", self._stage(source_id, "retry"))

    async def event(self, source_id: str, event: str, message: str, level: str = "info") -> dict:
        return await self._call("POST", f"/sources/{source_id}/events",
                                json_body={"level": level, "event": event, "message": message[:3900]})

    # ---- wiki files
    async def tree(self) -> dict:
        return await self._call("GET", "/wiki/tree")

    async def read_files(self, paths: list[str]) -> dict[str, str | None]:
        out: dict[str, str | None] = {}
        for i in range(0, len(paths), 500):
            out.update((await self._call("POST", "/wiki/read", json_body={"paths": paths[i:i + 500]}))["files"])
        return out

    async def commit(self, files: dict[str, str | None], message: str, batch: bool = False, key: str = "wiki") -> dict:
        return await self._call("POST", "/wiki/commit",
                                json_body={"files": files, "message": message[:300], "batch": batch, "key": key})

    async def reset(self) -> dict:
        return await self._call("POST", "/wiki/reset")
