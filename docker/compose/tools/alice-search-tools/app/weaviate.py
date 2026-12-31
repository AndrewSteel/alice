"""Read-only Weaviate client (GraphQL over httpx) for the chunk collections of PROJ-127.

Filters are plain tuples:  (path, operator, value)  |  ("or", [filters])  |  ("and", [filters]).
Any transport problem, timeout or GraphQL error becomes `Unavailable` (never an empty list, AK-44).
"""
from __future__ import annotations

import json
import re
import unicodedata

import httpx

from . import fold as F
from .errors import Unavailable

_DATE_VALUE = re.compile(r"^\d{4}-\d{2}-\d{2}T[\d:.]+(Z|[+-]\d{2}:\d{2})$")


def gql_str(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def where(node) -> str:
    kind, arg = node[0], node[1]
    if kind in ("and", "or"):
        ops = [where(n) for n in arg]
        if len(ops) == 1:
            return ops[0]
        return "{operator: %s, operands: [%s]}" % ("And" if kind == "and" else "Or", ", ".join(ops))
    path, op, value = node
    if isinstance(value, bool):
        field = f"valueBoolean: {'true' if value else 'false'}"
    elif isinstance(value, int):
        field = f"valueInt: {value}"
    elif isinstance(value, str) and _DATE_VALUE.match(value):
        field = f"valueDate: {gql_str(value)}"
    else:
        field = f"valueText: {gql_str(str(value))}"
    return "{path: [%s], operator: %s, %s}" % (gql_str(path), op, field)


def all_of(nodes: list):
    nodes = [n for n in nodes if n]
    if not nodes:
        return None
    return nodes[0] if len(nodes) == 1 else ("and", nodes)


def fold(text: str) -> str:
    """PROJ-151: lower case without accents/umlauts ("Café-Treffen" -> "cafe-treffen", "ß" -> "ss"), so a search
    term matches the same word written with or without accent."""
    text = text.lower().replace("ß", "ss")
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


_BACK = (("ae", "ä"), ("oe", "ö"), ("ue", "ü"), ("ss", "ß"))
_MAX_FORMS = 12


def word_forms(word: str) -> list[str]:
    """Spellings of one word that may appear in the indexed text (the index text is not folded): as typed, folded,
    umlaut/ß re-translated (ae->ä, ss->ß, ...) and e->é/è (all e, or one e at a time), capped."""
    low = word.lower()
    folded = fold(low)
    back = folded
    for plain, uml in _BACK:
        back = back.replace(plain, uml)
    # umlauts spelled out (Köhler -> koehler, as in mail addresses)
    spelled = low.replace("ä", "ae").replace("ö", "oe").replace("ü", "ue").replace("ß", "ss")
    out = [word, low, folded, spelled, back]
    for acc in ("é", "è"):
        out.append(folded.replace("e", acc))
        out += [folded[:i] + acc + folded[i + 1:] for i, c in enumerate(folded) if c == "e"]
    uniq: list[str] = []
    for v in out:
        if v and v not in uniq:
            uniq.append(v)
    return uniq[:_MAX_FORMS]


def query_variants(query: str) -> list[str]:
    """The query as typed plus accent variants in both directions (folded, ae/oe/ue/ss -> ä/ö/ü/ß, e -> é/è),
    without duplicates."""
    out = [query]
    for v in (fold(query), fold(query.lower().replace("ä", "ae").replace("ö", "oe").replace("ü", "ue"))):
        if v and v not in out:
            out.append(v)
    for form in word_forms(query):
        if form not in out:
            out.append(form)
    return out[:_MAX_FORMS]


def like_words(path: str, term: str, *, prefix: bool = False, legacy: bool = True):
    """Substring on a word-tokenized property: every word of `term` (split like the tokenizer does) as `*word*`,
    each word in every spelling of the rule (PROJ-185, fold.py) on the property `<path>_fold`.
    legacy=True additionally keeps the PROJ-151 spellings on the original property, so chunks the migration has
    not reached yet (no `_fold` property) are still found as before.
    prefix=True matches `word*` only: a leading wildcard scans the whole term dictionary (~0.5 s per form on the
    mail text, live 2026-12-22), a prefix is an index lookup."""
    words = F.words(term) or [term.strip().lower()]
    lead = "" if prefix else "*"
    nodes = []
    for w in words:
        likes = [(f"{path}_fold", "Like", f"{lead}{f}*") for f in F.forms(w)]
        if legacy:
            likes += [(path, "Like", f"{lead}{f.lower()}*") for f in word_forms(w)]
        likes = list(dict.fromkeys(likes))
        nodes.append(likes[0] if len(likes) == 1 else ("or", likes))
    return all_of(nodes)


class Weaviate:
    def __init__(self, base_url: str, timeout: float = 5.0, client: httpx.AsyncClient | None = None,
                 vectorize=None, alpha: float = 0.5):
        self.http = client or httpx.AsyncClient(base_url=base_url, timeout=timeout)
        self.timeout = timeout
        self.vectorize = vectorize  # tests: bag-of-words vector instead of text2vec-transformers
        self.alpha = alpha

    async def close(self) -> None:
        await self.http.aclose()

    async def ping(self) -> None:
        try:
            r = await self.http.get("/v1/.well-known/ready", timeout=self.timeout)
        except httpx.HTTPError as exc:
            raise Unavailable("Die Suche ist gerade nicht verfügbar (Weaviate nicht erreichbar).") from exc
        if r.status_code != 200:
            raise Unavailable("Die Suche ist gerade nicht verfügbar (Weaviate nicht bereit).")

    async def _graphql(self, query: str) -> dict:
        try:
            r = await self.http.post("/v1/graphql", json={"query": query}, timeout=self.timeout)
        except httpx.TimeoutException as exc:
            raise Unavailable("Die Suche ist gerade nicht verfügbar (Zeitüberschreitung).") from exc
        except httpx.HTTPError as exc:
            raise Unavailable("Die Suche ist gerade nicht verfügbar (Weaviate nicht erreichbar).") from exc
        if r.status_code != 200:
            raise Unavailable(f"Die Suche ist gerade nicht verfügbar (Weaviate HTTP {r.status_code}).")
        data = r.json()
        if data.get("errors"):
            msg = "; ".join(e.get("message", "") for e in data["errors"])[:300]
            raise Unavailable(f"Die Suche ist gerade nicht verfügbar (Weaviate: {msg}).")
        return data.get("data") or {}

    async def get(self, collection: str, props: list[str], *, flt=None, query: str | None = None,
                  sort: tuple[str, bool] | None = None, limit: int = 10, offset: int = 0,
                  search_props: tuple[str, ...] = ("text",)) -> list[dict]:
        """Chunks of `collection`. With `query`: hybrid search over `text` (+ `_score`), else filter only
        (optionally sorted: (property, descending))."""
        args = []
        if query:
            h = [f"query: {gql_str(query)}", f"alpha: {self.alpha}", "properties: [%s]" % ", ".join(gql_str(p) for p in search_props)]
            if self.vectorize is not None:
                h.append(f"vector: {json.dumps(self.vectorize([query])[0])}")
            args.append("hybrid: {%s}" % ", ".join(h))
        if flt:
            args.append(f"where: {where(flt)}")
        if sort and not query:
            args.append("sort: [{path: [%s], order: %s}]" % (gql_str(sort[0]), "desc" if sort[1] else "asc"))
        args.append(f"limit: {int(limit)}")
        if offset:
            args.append(f"offset: {int(offset)}")
        extra = " _additional { score }" if query else ""
        q = "{ Get { %s(%s) { %s%s } } }" % (collection, ", ".join(args), " ".join(props), extra)
        data = await self._graphql(q)
        rows = (data.get("Get") or {}).get(collection)
        if rows is None:
            raise Unavailable(f"Die Suche ist gerade nicht verfügbar (Collection {collection} fehlt).")
        for row in rows:
            add = row.pop("_additional", None) or {}
            try:
                row["_score"] = float(add.get("score")) if add.get("score") is not None else 0.0
            except (TypeError, ValueError):
                row["_score"] = 0.0
        return rows

    async def count(self, collection: str, flt=None) -> int:
        """Exact number of objects matching `flt` (use with a head-chunk filter = number of sources)."""
        arg = f"(where: {where(flt)})" if flt else ""
        data = await self._graphql("{ Aggregate { %s%s { meta { count } } } }" % (collection, arg))
        rows = (data.get("Aggregate") or {}).get(collection)
        if rows is None:
            raise Unavailable(f"Die Suche ist gerade nicht verfügbar (Collection {collection} fehlt).")
        return int((rows[0].get("meta") or {}).get("count") or 0) if rows else 0
