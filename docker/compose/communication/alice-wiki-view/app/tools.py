"""Agent tools wiki_search and wiki_read_page (PROJ-132).

Same wiki snapshot, same search and same page resolution as the view (PROJ-131, app/wiki.py): nothing is
implemented twice. Read-only, no LLM. Called by alice-agent (or a later agent) over the Docker network:
POST /internal/tools/<name> with {"user_id": ..., "arguments": {...}}. Failures are explicit error results, never an
empty list.
"""
from __future__ import annotations

import logging
import re

import asyncpg

from . import fit
from . import wiki as W

logger = logging.getLogger("alice-wiki-view.tools")

ROLES = frozenset({"admin", "haushalt"})
SEARCH_LIMIT_DEFAULT, SEARCH_LIMIT_MAX = 10, 50
LIST_LIMIT = 50  # page links and "linked from" of one page
MAX_ALIASES = 5
MIN_QUERY = 2

TYPE_NAMES = {t: t for t in W.TYPES}
TYPE_NAMES.update({label.lower(): t for t, label in W.LABELS.items()})
TYPE_NAMES.update({"person": "person", "personen": "person", "vertrag": "contract", "konto": "account",
                   "depot": "account", "wertpapier": "security", "ort": "place", "thema": "topic",
                   "organisation": "organization"})

BACKLOG_SQL = (
    "SELECT count(*) FROM alice.source_stages st JOIN alice.sources s ON s.id = st.source_id "
    "WHERE st.stage = 'wiki' AND st.state IN ('pending', 'running', 'failed') AND NOT s.deleted")

_MD_LINK = re.compile(r"\[([^\]\n]*)\]\([^)\s]*\)")
_SRC = re.compile(r"\]\(src:([^)\s]*)\)")
_STAR = re.compile(r"\*\*|__")


def err(code: str, message: str, **extra) -> dict:
    return {"error": code, "message": message, **extra}


def invalid(param: str, value, why: str, **extra) -> dict:
    shown = value if isinstance(value, (int, float, bool)) or value is None else str(value)[:80]
    return err("invalid_parameter", f"Parameter '{param}' (Wert: {shown!r}) ist ungültig: {why}",
               parameter=param, value=shown, **extra)


def clean(text: str) -> str:
    """Statement text without Markdown link syntax: link text stays, source links disappear."""
    out = _MD_LINK.sub(lambda m: "" if m.group(1) == "Quelle" else m.group(1), text)
    return re.sub(r"\s+", " ", _STAR.sub("", out)).strip()


def _loose_items(text: str) -> list[dict]:
    """Text outside of machine-readable statements: a list item without a usable comment is a statement of state
    `fact` (as in PROJ-131); everything else is plain section text, split at paragraph boundaries."""
    out: list[dict] = []
    para: list[str] = []

    def flush():
        joined = clean("\n".join(para))
        if joined:
            out.append({"text": joined})
        para.clear()

    for line in text.splitlines():
        if line.startswith("- "):
            flush()
            body = line[2:]
            if clean(body):
                srcs = [x for x in dict.fromkeys(_SRC.findall(body)) if W.SOURCE_ID.match(x)]
                out.append({"state": "fact", "text": clean(body), "sources": srcs})
        elif not line.strip():
            flush()
        else:
            para.append(line)
    flush()
    return out


def _readable_idents(idents: list[str]) -> list[str]:
    """Identifiers that are not stored as a hash (PROJ-129: IBAN, account and depot numbers are hashes)."""
    return [i for i in idents if not re.fullmatch(r"[0-9a-f]{16}", i.split(":", 1)[-1])]


def _url(pid: str) -> str:
    return f"/wiki/{pid}"


class WikiTools:
    def __init__(self, cache, pool, max_chars: int = 8000, result_max: int = 12000):
        self.result_max = result_max
        self.cache = cache
        self.pool = pool
        self.max_chars = max_chars
        self.handlers = {"wiki_search": self.search, "wiki_read_page": self.read_page}

    # ------------------------------------------------------------ dispatch
    async def allowed(self, user_id: str) -> bool:
        """Role fresh from the user table (not from the JWT); every failure denies."""
        try:
            row = await self.pool.fetchrow(
                "SELECT id::text AS id, username, role, is_active FROM alice.users WHERE id = $1::uuid", user_id)
        except Exception as exc:
            logger.warning("Wiki access lookup failed: %s", exc.__class__.__name__)
            return False
        return bool(row and row["is_active"] and row["role"] in ROLES)

    async def call(self, tool: str, user_id: str, args) -> dict:
        handler = self.handlers.get(tool)
        if handler is None:
            return err("unknown_tool", f"Unbekanntes Tool: {tool}")
        if not isinstance(args, dict):
            return invalid("arguments", args, "Objekt erwartet")
        if not user_id or not await self.allowed(user_id):
            return err("access_denied", "Keine Berechtigung für das Wiki. "
                                        "Lehne die Anfrage freundlich ab, ohne Inhalte zu nennen.")
        try:
            snap = await self.cache.get()
        except W.Unavailable:
            return err("wiki_unavailable", "Das Wiki ist gerade nicht verfügbar. Sage dem Nutzer, dass das Wiki "
                                           "gerade nicht erreichbar ist; behaupte nicht, es gäbe nichts.")
        try:
            return await handler(snap, args)
        except Exception:
            logger.exception("Tool %s failed", tool)
            return err("wiki_unavailable", "Das Wiki ist gerade nicht verfügbar (interner Fehler).")

    # ------------------------------------------------------------ wiki_search
    async def _status(self, snap: W.Snapshot) -> dict:
        out: dict = {}
        try:
            n = int(await self.pool.fetchval(BACKLOG_SQL) or 0)
        except (asyncpg.PostgresError, OSError, AttributeError, TypeError, ValueError):
            out["backlog_unknown"] = "Rückstand unbekannt: Das Register ist gerade nicht erreichbar."
        else:
            if n > 0:
                out["wiki_backlog"] = {"count": n, "message": f"Wiki unvollständig, {n} Quellen ausstehend."}
        if not any(e.type != "index" for e in snap.entries.values()):
            out["wiki_empty"] = "Wiki wird noch aufgebaut."
        return out

    async def search(self, snap: W.Snapshot, args: dict) -> dict:
        query = args.get("query")
        if query is not None and not isinstance(query, str):
            return invalid("query", query, "Text erwartet")
        query = (query or "").strip()
        raw_type = args.get("type")
        page_type = None
        if raw_type not in (None, ""):
            page_type = TYPE_NAMES.get(str(raw_type).strip().lower())
            if page_type is None:
                return invalid("type", raw_type, "unbekannter Seitentyp, erlaubt: " + ", ".join(W.TYPES))
        limit = args.get("limit", SEARCH_LIMIT_DEFAULT)
        if limit is None:
            limit = SEARCH_LIMIT_DEFAULT
        if isinstance(limit, bool) or not isinstance(limit, int):
            if isinstance(limit, str) and limit.strip().isdigit():
                limit = int(limit)
            else:
                return invalid("limit", limit, "ganze Zahl von 1 bis 50 erwartet")
        if not 1 <= limit <= SEARCH_LIMIT_MAX:
            return invalid("limit", limit, "erlaubt sind 1 bis 50")
        if not query and not page_type:
            return err("invalid_parameter", "Mindestens 'query' (Suchbegriff) oder 'type' (Seitentyp) ist nötig.",
                       parameter="query")
        if query and len(W.norm(query)) < MIN_QUERY:
            return invalid("query", query, f"mindestens {MIN_QUERY} Zeichen")

        if query:
            q = W.norm(query)
            found, partial = snap.ranked(query, page_type)
            hits = [(e, where, W.snippet(e.plain, W.hit_term(e, q, missing))["text"], missing)
                    for e, where, missing in found]
        else:
            pages = sorted((e for e in snap.entries.values() if e.type == page_type), key=lambda e: (e.ntitle, e.id))
            hits = [(e, "type", e.plain[:140] + ("…" if len(e.plain) > 140 else ""), []) for e in pages]
            partial = False
        results = []
        for e, where, text, missing in hits[:limit]:
            item = {"id": e.id, "type": e.type, "title": e.title, "aliases": e.aliases[:MAX_ALIASES],
                    "source_count": len(e.sources), "match": where, "snippet": text, "url": _url(e.id)}
            if partial:
                item["missing_words"] = missing
            if e.broken:
                item["warning"] = "Seite fehlerhaft, wird im Prüfbericht gemeldet"
            results.append(item)
        out = {"kind": "wiki", "results": results, "total": len(hits), "more_available": len(hits) > limit}
        if partial:
            out["partial_matches"] = ("Keine Seite enthält alle Suchwörter. Die Treffer sind Teiltreffer "
                                      "(missing_words = fehlende Wörter); prüfe sie mit wiki_read_page, bevor du sie nutzt.")
        out.update(await self._status(snap))
        # PROJ-183: snippets and aliases first, then whole hits (id, type and title always stay)
        return fit.fit_list(out, self.result_max, "results",
                            [fit.field_step("snippet"), fit.count_step("aliases")], reserve=fit.REF_RESERVE)

    # ------------------------------------------------------------ wiki_read_page
    async def read_page(self, snap: W.Snapshot, args: dict) -> dict:
        page_id = args.get("page_id")
        if not isinstance(page_id, str) or not page_id.strip():
            return invalid("page_id", page_id, "Seiten-ID erwartet (aus wiki_search)")
        page_id = page_id.strip()
        section = args.get("section")
        if section is not None and not isinstance(section, str):
            return invalid("section", section, "Text erwartet")
        not_found = err("not_found", f"Seite '{page_id[:80]}' nicht gefunden.", page_id=page_id[:80])
        if not W.URL_ID.match(page_id):
            return not_found
        target = snap.resolve(page_id)
        merged_from = page_id if target and target != page_id else None
        if target is None:
            synth = W.synthesized_index(snap, page_id)
            if synth is None:
                return not_found
            body = "\n".join(["## ", *synth["lines"]]) if synth["lines"] else ""
            return self._page(snap, page_id, "index", synth["title"], body, [], [], [], None, None, section)
        e = snap.entries[target]
        if e.broken:
            raw = e.body[:self.max_chars]
            return {"kind": "wiki_page", "id": e.id, "type": e.type, "title": e.title, "url": _url(e.id),
                    "broken": True, "message": "Seite fehlerhaft, wird im Prüfbericht gemeldet. Die Zustände der "
                                               "Aussagen sind unbekannt; nichts davon als Fakt behandeln.",
                    "raw_text": raw, "truncated": len(e.body) > len(raw)}
        return self._page(snap, e.id, e.type, e.title, e.body, e.aliases, e.idents, e.sources, merged_from,
                          snap.backlinks(e.id), section)

    def _page(self, snap, pid, typ, title, body, aliases, idents, sources, merged_from, backlinks, section) -> dict:
        """PROJ-183: the page text keeps its usual budget, the link lists are cut first; only if that is not enough
        the text budget shrinks (cut at statement boundaries, offered via 'section' as before)."""
        budget = self.max_chars
        for _ in range(6):
            out = self._page_once(snap, pid, typ, title, body, aliases, idents, sources, merged_from, backlinks,
                                  section, budget)
            if "error" in out:
                return out
            over = fit.size(out) - self.result_max
            if over <= 0:
                return out
            budget = max(500, budget - over - 100)
        return out

    def _page_once(self, snap, pid, typ, title, body, aliases, idents, sources, merged_from, backlinks, section,
                   budget) -> dict:
        sections = W.parse_body(body)
        blocks = []  # per section: {name, items}
        for sec in sections:
            items = []
            for it in sec["items"]:
                if it["kind"] == "statement":
                    entry = {"state": it["state"], "text": clean(it["text"]), "sources": []}
                    entry["sources"] = [s for s in dict.fromkeys(_SRC.findall(it["text"])) if W.SOURCE_ID.match(s)]
                    entry["_id"], entry["_by"], entry["_date"] = it["id"], it["by"], it["date"]
                    items.append(entry)
                else:
                    items.extend(_loose_items(it["text"]))
            if items or sec["name"]:
                blocks.append({"name": sec["name"] or "", "items": items})
        by_id = {i["_id"]: i for b in blocks for i in b["items"] if i.get("_id")}
        for b in blocks:
            for i in b["items"]:
                sid, by, date = i.pop("_id", None), i.pop("_by", None), i.pop("_date", None)
                if "state" not in i:
                    continue
                if date:
                    i["date"] = date
                if i["state"] == "outdated" and by:
                    newer = by_id.get(by)
                    i["superseded_by"] = newer["text"] if newer else None
                    i["superseded_by_id"] = by
        overview = [{"section": b["name"] or "(Einleitung)", "statements": len(b["items"])} for b in blocks]

        if section is not None and section.strip():
            wanted = W.norm(section)
            chosen = [b for b in blocks if W.norm(b["name"] or "(Einleitung)") == wanted]
            if not chosen:
                return invalid("section", section, "unbekannter Abschnitt", sections=[o["section"] for o in overview])
            work = chosen[:1]
        else:
            work = blocks

        # cut at statement boundaries, never inside a statement; once something does not fit, the rest is only listed
        delivered, left, used, cut = [], [], 0, False
        for b in work:
            name = b["name"] or "(Einleitung)"
            take = []
            if not cut:
                used += len(name) + 8
                for i in b["items"]:
                    cost = (len(i["text"]) + sum(len(s) + 4 for s in i.get("sources", [])) + 30
                            + len(i.get("superseded_by") or ""))
                    if used + cost > budget:
                        cut = True
                        break
                    used += cost
                    take.append(i)
                if take or not b["items"]:
                    delivered.append({"section": name, "statements": take})
            if len(take) < len(b["items"]):
                left.append({"section": name, "statements_missing": len(b["items"]) - len(take),
                             "statements": len(b["items"])})

        table = W.link_table(snap, body)
        links = []
        for t, info in table.items():
            row = {"target_id": info["target"] or t, "title": info["title"]}
            if not info["exists"]:
                row = {"target_id": t, "broken": True, "title": None}
            elif info["target"] != t:
                row["resolved_from"] = t
            if info["exists"] and info["title"] is None and (info["target"] or "").startswith("idx-"):
                row["title"] = W.LABELS.get((info["target"] or "")[4:], "Wiki")
            links.append(row)
        back = []
        for g in backlinks or []:
            back += [{"id": p["id"], "type": g["type"], "title": p["title"]} for p in g["pages"]]

        out = {"kind": "wiki_page", "id": pid, "type": typ, "title": title, "url": _url(pid),
               "aliases": aliases, "idents": _readable_idents(idents), "source_count": len(set(sources)),
               "sections": overview, "content": delivered}
        if merged_from:
            out["merged_note"] = (f"Die angefragte Seite {merged_from} wurde mit dieser Seite zusammengeführt; "
                                  f"die verbleibende Seite ist {pid}.")
            out["merged_from"] = merged_from
        if left:
            out["truncated"] = True
            out["not_delivered"] = left
            out["truncated_note"] = (f"Gekürzt auf {budget} Zeichen. Nicht (vollständig) geliefert: "
                                     + ", ".join(f"{l['section']} ({l['statements_missing']} Aussagen fehlen)"
                                                 for l in left)
                                     + ". Mit dem Parameter 'section' gezielt nachladen.")
        out["page_links"] = links[:LIST_LIMIT]
        out["page_links_more_available"] = len(links) > LIST_LIMIT
        out["linked_from"] = back[:LIST_LIMIT]
        out["linked_from_more_available"] = len(back) > LIST_LIMIT
        out["more_available"] = out["page_links_more_available"] or out["linked_from_more_available"]
        self._fit_links(out, links[:LIST_LIMIT], back[:LIST_LIMIT])
        return out

    def _fit_links(self, out: dict, links: list, back: list) -> None:
        """Cut the two link lists (equally) until the result fits; the page text is not touched."""
        if fit.size(out) <= self.result_max:
            return

        more_links, more_back = out["page_links_more_available"], out["linked_from_more_available"]
        out["page_links_more_available"] = out["linked_from_more_available"] = True  # room for the final values
        out["page_links_total"], out["linked_from_total"] = len(links), len(back)
        out["links_shortened"] = ("Die Listen page_links und linked_from sind gekürzt (Größenlimit). Der Seitentext "
                                  "ist davon nicht betroffen.")

        def apply(n: int) -> None:
            out["page_links"], out["linked_from"] = links[:n], back[:n]
        lo, hi = 0, max(len(links), len(back))
        while lo < hi:
            mid = (lo + hi + 1) // 2
            apply(mid)
            if fit.size(out) <= self.result_max:
                lo = mid
            else:
                hi = mid - 1
        apply(lo)
        out["page_links_more_available"] = more_links or len(links) > len(out["page_links"])
        out["linked_from_more_available"] = more_back or len(back) > len(out["linked_from"])
        out["more_available"] = out["page_links_more_available"] or out["linked_from_more_available"]
