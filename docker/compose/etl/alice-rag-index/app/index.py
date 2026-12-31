"""Weaviate access of the rag stage (REST + GraphQL over httpx). Only the three new collections are ever
read or written (AK-51); collections are never created here (scripts/init-weaviate-schema.sh does that).

Errors:
- `Unavailable`: Weaviate or its vectorizer not reachable (connection refused, 5xx without object result,
  vectorizer connection errors in object results) → the stage gives the work back without a failed attempt.
- `Rejected`: Weaviate rejected objects or a write timed out → the stage fails (backoff).
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Callable

import httpx

from .fold import fold_props
from .source import HEAD, Built

NAMESPACE = uuid.UUID("5b0c1f3e-27a1-4c6b-9d1e-127127127127")
DELETE_ROUNDS = 1000  # batch delete removes at most QUERY_MAXIMUM_RESULTS objects per call
_DOWN_WORDS = ("connection refused", "dial tcp", "no such host", "i/o timeout", "connection reset",
               "context deadline exceeded", "service unavailable", "server misbehaving", "eof")


class Unavailable(Exception):
    pass


class Rejected(Exception):
    pass


def chunk_id(collection: str, source_id: str, generation: str, index: int) -> str:
    """Stable id: same collection, source, state and position → same object (no duplicates)."""
    return str(uuid.uuid5(NAMESPACE, f"{collection}/{source_id}/{generation}/{index}"))


def _vectorizer_down(message: str) -> bool:
    msg = message.lower()
    return any(w in msg for w in _DOWN_WORDS)


def _where(*conds: tuple[str, str, str]) -> dict:
    parts = [{"path": [p], "operator": op, "valueText": v} for p, op, v in conds]
    return parts[0] if len(parts) == 1 else {"operator": "And", "operands": parts}


def _gql_str(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


class Index:
    def __init__(self, base_url: str, timeout: float = 60, client: httpx.AsyncClient | None = None,
                 vectorize: Callable[[list[str]], list[list[float]]] | None = None):
        self.http = client or httpx.AsyncClient(base_url=base_url.rstrip("/"), timeout=timeout)
        self.vectorize = vectorize  # tests only: Weaviate without vectorizer module
        self.known: set[str] = set()

    async def close(self) -> None:
        await self.http.aclose()

    async def _request(self, method: str, path: str, *, body=None, write: bool = False) -> httpx.Response:
        try:
            r = await self.http.request(method, path, **({"json": body} if body is not None else {}))
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.RemoteProtocolError) as exc:
            raise Unavailable(f"Weaviate nicht erreichbar: {exc.__class__.__name__}") from exc
        except httpx.TimeoutException as exc:
            if write:
                raise Rejected(f"Zeitüberschreitung beim Schreiben nach Weaviate ({exc.__class__.__name__})") from exc
            raise Unavailable(f"Weaviate antwortet nicht: {exc.__class__.__name__}") from exc
        except httpx.TransportError as exc:
            raise Unavailable(f"Weaviate nicht erreichbar: {exc.__class__.__name__}") from exc
        if r.status_code in (502, 503, 504):
            raise Unavailable(f"Weaviate antwortet {r.status_code}")
        if r.status_code >= 500 and _vectorizer_down(r.text):
            raise Unavailable(f"Vektorisierer nicht erreichbar: {r.text[:300]}")
        return r

    async def ping(self) -> None:
        r = await self._request("GET", "/v1/.well-known/ready")
        if r.status_code != 200:
            raise Unavailable(f"Weaviate nicht bereit (HTTP {r.status_code})")

    async def missing(self, collections) -> list[str]:
        """Collections that do not exist (never created here: Weaviate would guess a schema)."""
        wanted = [c for c in collections if c not in self.known]
        if not wanted:
            return []
        r = await self._request("GET", "/v1/schema")
        if r.status_code != 200:
            raise Unavailable(f"Schema nicht lesbar (HTTP {r.status_code})")
        present = {c.get("class") for c in r.json().get("classes") or []}
        self.known |= present & set(wanted)
        return [c for c in wanted if c not in present]

    async def _graphql(self, query: str) -> dict:
        r = await self._request("POST", "/v1/graphql", body={"query": query})
        if r.status_code != 200:
            raise Unavailable(f"GraphQL HTTP {r.status_code}: {r.text[:300]}")
        data = r.json()
        if data.get("errors"):
            msg = "; ".join(e.get("message", "") for e in data["errors"])
            raise (Unavailable if _vectorizer_down(msg) else Rejected)(f"GraphQL: {msg[:500]}")
        return data.get("data") or {}

    async def _groups(self, collection: str, prop: str, where: str = "") -> dict[str, int]:
        args = f'groupBy: ["{prop}"], limit: 100000000' + (f", where: {where}" if where else "")
        data = await self._graphql(f"{{ Aggregate {{ {collection}({args}) {{ groupedBy {{ value }} meta {{ count }} }} }} }}")
        out = {}
        for g in (data.get("Aggregate") or {}).get(collection) or []:
            value = (g.get("groupedBy") or {}).get("value")
            if value:
                out[value] = (g.get("meta") or {}).get("count") or 0
        return out

    async def generations(self, collection: str, source_id: str) -> dict[str, int]:
        """generation → chunk count of one source."""
        where = f'{{path: ["source_id"], operator: Equal, valueText: {_gql_str(source_id)}}}'
        return await self._groups(collection, "generation", where)

    async def sources(self, collection: str) -> tuple[dict[str, int], set[str]]:
        """(source id → chunk count, ids with a head chunk) of a whole collection (reconciliation)."""
        everything = await self._groups(collection, "source_id")
        heads = await self._groups(collection, "source_id", f'{{path: ["chunk_kind"], operator: Equal, valueText: "{HEAD}"}}')
        return everything, set(heads)

    async def write(self, collection: str, source_id: str, built: Built, chunks, now: datetime | None = None) -> None:
        """Write these chunks of `built` in one batch call; any rejected object fails the whole call."""
        gen = built.generation
        stamp = (now or datetime.now(timezone.utc)).isoformat()
        objects = []
        for c in chunks:
            props = {**built.metadata, "text": c.text, "source_id": source_id, "chunk_kind": c.kind,
                     "chunk_index": c.index, "page_type": c.page_type, "page": c.page, "page_number": c.page_number,
                     "indexed_at": stamp, "generation": gen}
            if built.kind == "image":
                props["section"] = c.section
            props.update(fold_props(props))  # PROJ-185: spelling rule for the searches (`<prop>_fold`)
            objects.append({"class": collection, "id": chunk_id(collection, source_id, gen, c.index),
                            "properties": {k: v for k, v in props.items() if v is not None}})
        if self.vectorize is not None:
            for obj, vec in zip(objects, self.vectorize([c.text for c in chunks])):
                obj["vector"] = vec
        r = await self._request("POST", "/v1/batch/objects", body={"objects": objects}, write=True)
        if r.status_code >= 400:
            if _vectorizer_down(r.text):
                raise Unavailable(f"Vektorisierer nicht erreichbar: {r.text[:300]}")
            raise Rejected(f"Weaviate hat das Schreiben abgelehnt (HTTP {r.status_code}): {r.text[:500]}")
        errors = []
        for res in r.json() or []:
            for e in ((res.get("result") or {}).get("errors") or {}).get("error") or []:
                errors.append(e.get("message", ""))
        if errors:
            if all(_vectorizer_down(e) for e in errors):
                raise Unavailable(f"Vektorisierer nicht erreichbar: {errors[0][:300]}")
            raise Rejected(f"Weaviate hat {len(errors)} Chunk(s) abgelehnt: {errors[0][:500]}")

    async def delete(self, collection: str, source_id: str, *, keep: str | None = None,
                     only: str | None = None) -> int:
        """Delete chunks of a source: all, all except generation `keep`, or only generation `only`."""
        conds = [("source_id", "Equal", source_id)]
        if keep is not None:
            conds.append(("generation", "NotEqual", keep))
        if only is not None:
            conds.append(("generation", "Equal", only))
        body = {"match": {"class": collection, "where": _where(*conds)}, "output": "minimal"}
        total = 0
        for _ in range(DELETE_ROUNDS):
            r = await self._request("DELETE", "/v1/batch/objects", body=body, write=True)
            if r.status_code >= 400:
                raise Rejected(f"Löschen in Weaviate abgelehnt (HTTP {r.status_code}): {r.text[:500]}")
            res = r.json().get("results") or {}
            if res.get("failed"):
                raise Rejected(f"Löschen in Weaviate: {res['failed']} Chunk(s) nicht gelöscht")
            n = res.get("successful") or 0
            total += n
            matches, limit = res.get("matches") or 0, res.get("limit") or 0
            if not n or not limit or matches <= limit:
                break  # everything matched was deleted
        return total
