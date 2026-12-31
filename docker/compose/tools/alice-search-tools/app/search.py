"""Document, mail and image search over the RAG index (PROJ-128).

One hit per source with up to N passages (page included), exact total without a search term, deleted sources
and spam never in the hits, `more_available` when more sources match than `limit`.
"""
from __future__ import annotations

import re
import time
from datetime import date

from . import fit
from . import fold as F
from . import params as P
from .weaviate import all_of, like_words, query_variants

HEAD_LABELS = ("Typ:", "Absender:", "Empfänger:", "Von:", "Kategorie:", "Ort:")
COMMON = ["source_id", "chunk_kind", "chunk_index", "page_type", "page", "page_number", "text", "title", "parents"]
PROPS = {
    "document": COMMON + ["doc_type", "document_date", "sender", "recipient", "tags", "classification_uncertain"],
    "email": COMMON + ["from_name", "from_address", "to_names", "to_addresses", "cc_names", "cc_addresses",
                       "date", "category", "has_attachments"],
    "image": COMMON + ["taken", "city", "district", "country", "camera_make", "camera_model", "section"],
}
DATE_PROP = {"document": "document_date", "email": "date", "image": "taken"}
PREVIEW_TO = 3
MATCHED_MAX = 10
SPAM_TTL = 60.0
DESCRIPTION_CHARS = 300


def backlog_note(n: int, what: str = "Index unvollständig") -> dict | None:
    if n <= 0:
        return None
    return {"count": n, "message": f"{what}, {n} Quellen ausstehend. Bei leerem oder kleinem Ergebnis dem "
                                   "Nutzer sagen, dass noch nicht alles durchsuchbar ist."}


def day_of(value) -> str | None:
    return str(value)[:10] if value else None


def summary_of(head_text: str | None, title: str | None) -> str | None:
    """The head chunk is: title, summary, labelled lines (type, sender, ...)."""
    if not head_text:
        return None
    lines = [ln for ln in head_text.split("\n")]
    if lines and title and lines[0].strip() == title.strip():
        lines = lines[1:]
    lines = [ln for ln in lines if not ln.startswith(HEAD_LABELS)]
    text = "\n".join(lines).strip()
    return text or None


class Searcher:
    def __init__(self, settings, weaviate, store):
        self.s = settings
        self.w = weaviate
        self.store = store
        self._spam: tuple[float, set[str]] | None = None

    # ------------------------------------------------------------ helpers
    async def spam_ids(self) -> set[str]:
        """Source ids of mails of category `spam` (cached briefly)."""
        now = time.monotonic()
        if self._spam and now - self._spam[0] < SPAM_TTL:
            return self._spam[1]
        rows = await self.w.get(self.s.collections["email"], ["source_id"],
                                flt=all_of([("chunk_kind", "Equal", "head"), ("category", "Equal", "spam")]),
                                limit=10000)
        ids = {r["source_id"] for r in rows}
        self._spam = (now, ids)
        return ids

    async def _keep(self, kind: str, groups: list[dict], *, include_spam: bool) -> list[dict]:
        """Drop deleted/unknown sources and attachments whose parents are all spam."""
        states = await self.store.source_states([g["source_id"] for g in groups])
        out = [g for g in groups if g["source_id"] in states and not states[g["source_id"]]["deleted"]]
        if kind == "document" and not include_spam and any(g.get("parents") for g in out):
            spam = await self.spam_ids()
            out = [g for g in out if not (g.get("parents") and all(p in spam for p in g["parents"]))]
        return out

    @staticmethod
    def _group(rows: list[dict]) -> list[dict]:
        """Chunks → sources in order of their best score, each with its chunks."""
        by: dict[str, dict] = {}
        for r in rows:
            g = by.setdefault(r["source_id"], {"source_id": r["source_id"], "score": r["_score"], "chunks": []})
            g["score"] = max(g["score"], r["_score"])
            g["chunks"].append(r)
            g.update({k: v for k, v in r.items() if k not in ("text", "chunk_kind", "chunk_index", "_score",
                                                              "page", "page_type", "page_number", "section")
                      and v is not None and k not in g})
        return sorted(by.values(), key=lambda g: -g["score"])

    def _passages(self, g: dict) -> list[dict]:
        texts = sorted((c for c in g["chunks"] if c.get("chunk_kind") == "text"), key=lambda c: -c["_score"])
        out = []
        for c in texts[: self.s.passages]:
            p = {"text": c["text"]}
            if c.get("page"):
                p["page"] = c["page"]
                p["page_type"] = c.get("page_type")
            if c.get("section"):
                p["section"] = c["section"]
            out.append(p)
        return out

    def _like(self, path: str, term: str, *, prefix: bool = False):
        return like_words(path, term, prefix=prefix, legacy=self.s.accent_legacy)

    async def _heads(self, kind: str, ids: list[str]) -> dict[str, dict]:
        """Head chunk and first text chunk of the hit sources (summary, description)."""
        if not ids:
            return {}
        flt = all_of([("or", [("source_id", "Equal", i) for i in ids]), ("chunk_index", "LessThanEqual", 1)])
        rows = await self.w.get(self.s.collections[kind], PROPS[kind], flt=flt, limit=len(ids) * 2 + 2)
        out: dict[str, dict] = {}
        for r in rows:
            e = out.setdefault(r["source_id"], {})
            e["head" if r.get("chunk_kind") == "head" else "first"] = r
        return out

    async def _rows(self, kind: str, flt, query: str, window: int) -> list[dict]:
        """PROJ-151: hybrid search with the query as typed and with its accent-folded spelling; one chunk keeps
        its best score. A single variant (no accents in the query) costs one request as before."""
        merged: dict[tuple, dict] = {}
        # PROJ-185: BM25 over `text` and the folded `text_fold` with the folded words appended; until the migration
        # has reached every chunk the PROJ-151 spellings still run as extra requests (accent_legacy)
        variants = [F.query_text(query)]
        if self.s.accent_legacy:
            variants += [v for v in query_variants(query) if v not in variants]
        for variant in variants:
            rows = await self.w.get(self.s.collections[kind], PROPS[kind], flt=flt, query=variant, limit=window,
                                    search_props=("text", "text_fold"))
            for r in rows:
                key = (r["source_id"], r.get("chunk_kind"), r.get("chunk_index"))
                if key not in merged or r["_score"] > merged[key]["_score"]:
                    merged[key] = r
        for r in merged.values():  # AK-7: of otherwise equal texts the one with the typed spelling comes first
            r["_score"] += 0.01 * F.typed_boost(query, r.get("text"))
        return sorted(merged.values(), key=lambda r: -r["_score"])[:window]

    async def _grouped(self, kind: str, flt, query: str, limit: int, include_spam: bool) -> tuple[list[dict], bool]:
        window = max(60, limit * self.s.passages * 4)
        for _ in range(3):
            rows = await self._rows(kind, flt, query, window)
            groups = await self._keep(kind, self._group(rows), include_spam=include_spam)
            if len(groups) > limit:
                return groups, True
            if len(rows) < window:
                return groups, False
            window = min(window * 3, 5000)
        return groups, False

    @staticmethod
    def _by_date(groups: list[dict], prop: str) -> list[dict]:
        dated = sorted((g for g in groups if g.get(prop)), key=lambda g: g[prop], reverse=True)
        return dated + [g for g in groups if not g.get(prop)]

    # ------------------------------------------------------------ documents
    async def documents(self, user_id: str, args: dict) -> dict:
        query = P.text(args, "query")
        dtype = P.doc_type(args)
        d_from, d_to = P.day_range(args)
        sender, recipient = P.text(args, "sender"), P.text(args, "recipient")
        tags = P.tags(args)
        limit = P.limit(args, self.s.search_limit)
        sort = P.sort_mode(args)
        backlog = backlog_note(await self.store.backlog("rag", ["document"]))
        if not query:
            return await self._documents_list(dtype, d_from, d_to, sender, recipient, tags, limit, backlog)

        flt = all_of([
            ("doc_type", "Equal", dtype) if dtype else None,
            ("document_date", "GreaterThanEqual", P.utc(d_from)) if d_from else None,
            ("document_date", "LessThan", P.utc_next(d_to)) if d_to else None,
            self._like("sender", sender) if sender else None,
            self._like("recipient", recipient) if recipient else None,
            *[self._like("tags", t) for t in tags],
        ])
        groups, more = await self._grouped("document", flt, query, limit, include_spam=False)
        if sort == "recency":
            groups = self._by_date(groups, "document_date")
        groups = groups[:limit]
        heads = await self._heads("document", [g["source_id"] for g in groups])
        results = []
        for g in groups:
            head = (heads.get(g["source_id"]) or {}).get("head")
            summary = summary_of(head and head.get("text"), g.get("title"))
            passages = self._passages(g)
            if not passages and summary:  # hit only in the head chunk (EC-3)
                passages = [{"text": summary}]
            results.append({
                "source_id": g["source_id"], "kind": "document", "title": g.get("title"), "doc_type": g.get("doc_type"),
                "document_date": day_of(g.get("document_date")), "sender": g.get("sender"),
                "recipient": g.get("recipient"), "tags": g.get("tags") or [], "summary": summary,
                "classification_uncertain": bool(g.get("classification_uncertain")),
                "mail_ids": g.get("parents") or [], "passages": passages,
                "page": next((p["page"] for p in passages if p.get("page")), None),
                "page_type": next((p.get("page_type") for p in passages if p.get("page")), None),
            })
        return self._result("document", results, more, None, backlog)

    async def _documents_list(self, dtype, d_from, d_to, sender, recipient, tags, limit, backlog) -> dict:
        """No search term: exact list and total from PostgreSQL (newest first)."""
        spam = sorted(await self.spam_ids())
        conds, vals = ["NOT s.deleted"], [spam]

        def add(sql, *v):
            conds.append(sql.format(*[f"${len(vals) + i + 1}" for i in range(len(v))]))
            vals.extend(v)

        if dtype:
            add("d.type = {}", dtype)
        if d_from:
            add("d.document_date >= {}", d_from)
        if d_to:
            add("d.document_date <= {}", d_to)
        if sender:
            add("alice.fold_search(d.sender) LIKE ANY({}::text[])", _fold_patterns(sender))
        if recipient:
            add("alice.fold_search(d.recipient) LIKE ANY({}::text[])", _fold_patterns(recipient))
        for t in tags:
            add("EXISTS (SELECT 1 FROM unnest(d.tags) x WHERE alice.fold_search(x) LIKE ANY({}::text[]))",
                _fold_patterns(t))
        base = ("FROM alice.doc_documents d JOIN alice.sources s ON s.id = d.id WHERE " + " AND ".join(conds) +
                " AND (NOT EXISTS (SELECT 1 FROM alice.source_parents p WHERE p.source_id = d.id) OR EXISTS "
                "(SELECT 1 FROM alice.source_parents p WHERE p.source_id = d.id AND NOT (p.parent_id = ANY($1::text[]))))")
        total = await self.store.fetchval("SELECT count(*) " + base, *vals)
        rows = await self.store.fetch(
            "SELECT d.id, d.title, d.type, d.summary, d.tags, d.document_date, d.sender, d.recipient, "
            "d.classification_uncertain, COALESCE((SELECT array_agg(p.parent_id ORDER BY p.parent_id) FROM "
            "alice.source_parents p WHERE p.source_id = d.id), '{}') AS parents " + base +
            f" ORDER BY d.document_date DESC NULLS LAST, d.id LIMIT {limit + 1}", *vals)
        results = [{
            "source_id": r["id"], "kind": "document", "title": r["title"], "doc_type": r["type"],
            "document_date": r["document_date"].isoformat() if r["document_date"] else None,
            "sender": r["sender"], "recipient": r["recipient"], "tags": list(r["tags"] or []),
            "summary": r["summary"], "classification_uncertain": bool(r["classification_uncertain"]),
            "mail_ids": list(r["parents"] or []), "passages": [], "page": None, "page_type": None,
        } for r in rows[:limit]]
        return self._result("document", results, len(rows) > limit, int(total), backlog)

    # ------------------------------------------------------------ mails
    async def emails(self, user_id: str, args: dict) -> dict:
        query = P.text(args, "query")
        d_from, d_to = P.day_range(args)
        sender, recipient = P.text(args, "sender"), P.text(args, "recipient")
        category = P.text(args, "category")
        has_att = P.boolean(args, "has_attachments")
        limit = P.limit(args, self.s.search_limit)
        sort = P.sort_mode(args)
        backlog = backlog_note(await self.store.backlog("rag", ["email"]))
        include_spam = category is not None and category.lower() == "spam"
        # no category = not categorised yet: included (AK-18)
        cat = ("category", "Equal", category.lower()) if category else ("category", "NotEqual", "spam")
        flt = [
            cat,
            ("date", "GreaterThanEqual", P.utc(d_from)) if d_from else None,
            ("date", "LessThan", P.utc_next(d_to)) if d_to else None,
            _sender_filter(self._like, sender) if sender else None,
            ("or", [self._like(p, recipient) for p in ("to_names", "to_addresses", "cc_names", "cc_addresses")])
            if recipient else None,
            ("has_attachments", "Equal", has_att) if has_att is not None else None,
        ]
        if query:
            groups, more = await self._grouped("email", all_of(flt), query, limit, include_spam=include_spam)
            if sort == "recency":
                groups = self._by_date(groups, "date")
            total = None
        else:
            groups, more, total = await self._list("email", flt, "date", limit)
        groups = groups[:limit]
        heads = await self._heads("email", [g["source_id"] for g in groups])
        results = []
        for g in groups:
            head = (heads.get(g["source_id"]) or {}).get("head") or {}
            summary = summary_of(head.get("text"), g.get("title") or head.get("title"))
            passages = self._passages(g)
            if not passages and summary and query:
                passages = [{"text": summary}]
            results.append({
                "source_id": g["source_id"], "kind": "email", "title": g.get("title") or head.get("title"),
                "from_name": g.get("from_name") or head.get("from_name"),
                "from_address": g.get("from_address") or head.get("from_address"),
                **_recipients(g, head, recipient),
                "date": g.get("date") or head.get("date"), "category": g.get("category") or head.get("category"),
                "summary": summary, "has_attachments": bool(g.get("has_attachments") or head.get("has_attachments")),
                "passages": passages,
            })
        return self._result("email", results, more, total, backlog)

    # ------------------------------------------------------------ images
    async def images(self, user_id: str, args: dict) -> dict:
        query = P.text(args, "query")
        location = P.text(args, "location")
        d_from, d_to = P.day_range(args)
        default = await self.store.image_default(user_id) or self.s.search_limit
        limit = P.limit(args, default)
        sort = P.sort_mode(args)
        backlog = backlog_note(await self.store.backlog("rag", ["image"]))
        flt = [
            ("or", [self._like(p, location) for p in ("city", "district", "country")]) if location else None,
            ("taken", "GreaterThanEqual", P.utc(d_from)) if d_from else None,
            ("taken", "LessThan", P.utc_next(d_to)) if d_to else None,
        ]
        if query:
            groups, more = await self._grouped("image", all_of(flt), query, limit, include_spam=True)
            if sort == "recency":
                groups = self._by_date(groups, "taken")
            total = None
        else:
            groups, more, total = await self._list("image", flt, "taken", limit)
        groups = groups[:limit]
        heads = await self._heads("image", [g["source_id"] for g in groups])
        results = []
        for g in groups:
            e = heads.get(g["source_id"]) or {}
            head, first = e.get("head") or {}, e.get("first") or {}
            description = first.get("text") if first.get("section") != "Text im Bild" else None
            if description and len(description) > DESCRIPTION_CHARS:
                description = description[:DESCRIPTION_CHARS].rstrip() + "…"
            meta = {**head, **{k: v for k, v in g.items() if v is not None}}
            cam = " ".join(x for x in (meta.get("camera_make"), meta.get("camera_model")) if x) or None
            results.append({
                "source_id": g["source_id"], "kind": "image", "title": meta.get("title"),
                "description": description, "taken": meta.get("taken"), "city": meta.get("city"),
                "district": meta.get("district"), "country": meta.get("country"), "camera": cam,
                "passages": [p for p in self._passages(g) if query],
            })
        return self._result("image", results, more, total, backlog)

    # ------------------------------------------------------------ filter-only list
    async def _list(self, kind: str, flt: list, date_prop: str, limit: int) -> tuple[list[dict], bool, int]:
        """No search term: head chunks sorted by date (newest first, undated last) and the exact total."""
        base = all_of([("chunk_kind", "Equal", "head"), *flt])
        col = self.s.collections[kind]
        total = await self.w.count(col, base)
        fetch = limit + 1 + 10  # a few spare ones for sources the register has already deleted
        rows = await self.w.get(col, PROPS[kind], flt=base, sort=(date_prop, True), limit=fetch)  # undated sort last
        groups = await self._keep(kind, [{**r, "chunks": [r]} for r in rows], include_spam=True)
        return groups, len(groups) > limit, total

    # ------------------------------------------------------------ result
    def _result(self, kind: str, results: list[dict], more: bool, total: int | None, backlog: dict | None) -> dict:
        out = {"kind": kind, "results": results, "count": len(results), "more_available": bool(more)}
        if total is not None:
            out["total"] = total
        if backlog:
            out["index_backlog"] = backlog
        # PROJ-183: stay within the result limit; the full hit list stays available for the result cards (_meta)
        secondary = "description" if kind == "image" else "summary"
        return fit.fit_list(out, self.s.result_max_chars, "results",
                            [fit.passage_step(), fit.field_step(secondary)], keep_full=True)


FORWARD_WORDS = ("fwd", "fw", "wg", "weitergeleitet", "forwarded")


def _sender_filter(like, sender: str):
    """PROJ-151: a forwarded mail has the forwarding person as sender. So the sender also matches mails whose
    subject marks a forward (Fwd:/Fw:/WG:) and whose text names the original sender."""
    # `_fold` covers the spellings; the mail text only by word prefix (an infix Like on the
    # text took seconds per spelling and ran into the Weaviate timeout, live 2026-12-22)
    return ("or", [like("from_name", sender), like("from_address", sender),
                   ("and", [("or", [like("title", w) for w in FORWARD_WORDS]),
                            like("text", sender, prefix=True)])])


def _recipients(g: dict, head: dict, recipient: str | None) -> dict:
    """PROJ-160: instead of the full To list only count + preview of the first PREVIEW_TO To recipients; with a
    recipient filter additionally the matching To/CC recipients (at most MATCHED_MAX, plus the total)."""
    def pick(key):
        return g.get(key) or head.get(key)
    to = _zip(pick("to_names"), pick("to_addresses"))
    out = {"to_count": len(to), "to_preview": to[:PREVIEW_TO]}
    if len(to) > PREVIEW_TO:
        out["to_note"] = "Full recipient list available via get_source_details."
    if recipient:
        words = [F.forms(w) for w in F.words(recipient) or [recipient.strip().lower()]]
        cc = [dict(x, cc=True) for x in _zip(pick("cc_names"), pick("cc_addresses")) if x not in to]  # EC-2
        matched = [r for r in to + cc
                   if all(any(f in have for f in w)
                          for have in [F.index_text(f"{r['name'] or ''} {r['address'] or ''}")] for w in words)]
        out["to_matched"] = matched[:MATCHED_MAX]
        out["to_matched_total"] = len(matched)
    return out


def _zip(names, addresses) -> list[dict]:
    names, addresses = names or [], addresses or []
    n = max(len(names), len(addresses))
    return [{"name": names[i] if i < len(names) else None, "address": addresses[i] if i < len(addresses) else None}
            for i in range(n)]


def _esc(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _fold_patterns(term: str) -> list[str]:
    """PROJ-185: LIKE patterns of every spelling of `term` (rule in fold.py), matched against alice.fold_search()."""
    return [f"%{_esc(f)}%" for f in F.forms(term)] or [f"%{_esc(term)}%"]
