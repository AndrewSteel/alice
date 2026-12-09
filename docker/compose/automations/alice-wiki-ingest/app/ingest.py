"""One ingest: read the source, ask the LLM which pages change, check the answer against the rules, apply
the operations to fresh pages under the write lock, commit all pages in ONE commit (all or nothing).

Phase 1 (no lock, long): candidates → LLM per section of the source → operations checked and applied to
working copies. Phase 2 (write lock, short): refresh from the register (hand changes!), replay the recorded
operations onto the current pages, build the files, commit. So two ingests that touch the same page both
keep their statements (AK-45) and a page is never rewritten by the LLM (AK-19, AK-20).
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field

from . import pages as P
from .config import Settings
from .llm import ContextOverflow, InvalidAnswer, LlmClient
from .store import WikiStore

logger = logging.getLogger("alice-wiki-ingest")
ISIN = re.compile(r"\b[A-Z]{2}[A-Z0-9]{9}[0-9]\b")


class SchemaMissing(Exception):
    """SCHEMA.md is missing, empty or unreadable: the stage pauses (AK-56)."""


class BrokenPage(Exception):
    """An existing page with invalid frontmatter would have to change (AK-44)."""


class ContextTooLarge(Exception):
    """The request cannot be made small enough for the context window (AK-64): no failed attempt is counted."""


@dataclass
class SourceInput:
    id: str
    kind: str
    title: str
    frontmatter: dict
    content: str
    parents: list[dict] = field(default_factory=list)  # important parent mails: id, title, from, date, summary, content

    @property
    def parent_ids(self) -> list[str]:
        return [p["id"] for p in self.parents]


@dataclass
class Result:
    created: list[str] = field(default_factory=list)
    changed: list[str] = field(default_factory=list)
    commit: str | None = None
    sections: int = 1

    @property
    def empty(self) -> bool:
        return not self.created and not self.changed

    def message(self) -> str:
        if self.empty:
            return "keine wiki-relevanten Aussagen"
        parts = []
        if self.created:
            parts.append("angelegt: " + ", ".join(self.created))
        if self.changed:
            parts.append("geändert: " + ", ".join(self.changed))
        return "Wiki " + "; ".join(parts)


SYSTEM = """You maintain a household wiki (Markdown pages in a git repository) from source documents and mails.
You never write page files. You answer with ONE JSON object that lists operations; the service applies them.

Wiki language: {code} ({language}). Write all statements, section names and page titles in {language}, even if the
source is in another language (English, Chinese, ...). Proper names, contract names and security names stay in the
original; titles use Latin script (official Latin name, else pinyin/usual transliteration); the name in the original
script and other spellings go into "aliases". Quotes in the original script need a translation next to them.

Answer format:
{{"pages": [
  {{"page": "<id of an existing page, or null for a new page>",
    "ref": "<short local name of a NEW page, used in links as page:<ref>>",
    "type": "person|organization|contract|account|security|place|topic",   (required for new pages)
    "title": "<title>", "aliases": ["<other spellings>"],
    "identifiers": [{{"kind": "iban|account|depot|isin|wkn", "value": "<exactly as in the source>"}}],
    "operations": [
      {{"op": "add", "section": "<section name>", "text": "<one statement, one line>",
        "state": "fact|synthesis|interpretation|hypothesis|open_question|contradiction|outdated",
        "sources": ["<source id>", ...], "date": "<YYYY[-MM[-DD]] of the statement, optional>", "ref": "<local name, optional>"}},
      {{"op": "mark", "statement": "<statement id>", "state": "outdated|contradiction|...", "by": "<ref of the newer 'add' on this page, optional>"}},
      {{"op": "remove", "statement": "<statement id>"}},
      {{"op": "cite", "statement": "<statement id>"}}   (add the processed source to an existing statement it also supports)
    ]}}
]}}
An empty list {{"pages": []}} means: nothing in this source belongs into the wiki.

Rules the service enforces (an answer that breaks one is rejected completely):
- Every "add" has at least one source id. Allowed: the processed source, its parent mails listed in the request,
  and sources already cited on THAT page (needed for synthesis and contradiction). Never any other id.
- Links to pages: [Title](page:<id or ref>) only to pages listed in the request or created in this answer. Never
  write source links in the text, they come from "sources".
- "remove" only for statements that cite the processed source; if other sources cite it too, only the link of the
  processed source is dropped. Statements of other sources are never removed: mark them "outdated" (a newer source
  changes the value; keep the old statement, add the new one with its date) or "contradiction" (sources disagree;
  add a statement that names both sources, mark both).
- Accounts, depots and securities: always list their identifiers (IBAN, account number, depot number, ISIN, WKN)
  in "identifiers"; the same identifier is always the same page, even if the name differs. Write IBAN, account
  and depot numbers in texts, titles and aliases only shortened to "…" followed by the ACTUAL last 4 digits of that number; the service
  shortens them anyway. A depot page links the securities in it and a security page links its depot(s)
  (the service adds these links when the source names both).
- The page title is in Latin script; a title without Latin letters is rejected. "by" of a "mark" points to the
  NEWER statement that replaces it, never to the marked statement itself.
- Prefer existing pages (check titles AND aliases) over new pages. No page for passing mentions.
- Statements that the processed source already made on a page are shown with their id; when you re-derive a
  changed source, statements of this source that are no longer true are simply not re-added.
- Do not compute anything (no sums or holdings), no bookings, no invented facts.

The rules of the wiki follow (SCHEMA.md, maintained by the household):
=====
{schema}
=====
"""


def system_prompt(settings: Settings, schema: str) -> str:
    return SYSTEM.format(code=settings.language, language=settings.language_name, schema=schema.strip())


def split_sections(text: str, limit: int) -> list[str]:
    """Cut at paragraph (else line, else hard) boundaries; nothing is left out (AK-39)."""
    if len(text) <= limit:
        return [text]
    out, cur = [], ""
    for para in re.split(r"(?<=\n\n)", text):
        while len(para) > limit:
            cut = para.rfind("\n", 0, limit)
            cut = cut if cut > limit // 2 else limit
            if cur:
                out.append(cur)
                cur = ""
            out.append(para[:cut])
            para = para[cut:]
        if len(cur) + len(para) > limit and cur:
            out.append(cur)
            cur = ""
        cur += para
    if cur:
        out.append(cur)
    return out


def _meta_lines(src: SourceInput) -> list[str]:
    fm = src.frontmatter or {}
    lines = [f"id: {src.id}", f"kind: {src.kind}", f"title: {src.title or fm.get('title') or ''}"]
    if fm.get("language"):
        lines.append(f"language: {fm['language']}")
    if fm.get("type"):
        lines.append(f"document type: {fm['type']}")
    fields = fm.get("fields") if isinstance(fm.get("fields"), dict) else {}
    for k in ("document_date", "sender", "recipient"):
        if fields.get(k):
            lines.append(f"{k}: {fields[k]}")
    if src.kind == "email":
        frm = fm.get("from") or {}
        lines.append(f"from: {frm.get('name') or ''} <{frm.get('address') or ''}>")
        lines.append("to: " + ", ".join(f"{t.get('name') or ''} <{t.get('address') or ''}>" for t in fm.get("to") or []))
        if fm.get("date"):
            lines.append(f"date: {fm['date']}")
        if fm.get("category"):
            lines.append(f"category: {fm['category']}")
    if fm.get("captured"):
        lines.append(f"captured: {fm['captured']}")
    if fm.get("summary"):
        lines.append(f"summary: {fm['summary']}")
    return lines


def render_candidate(page: P.Page, source_id: str, max_statements: int) -> str:
    stmts = list(page.statements())
    shown = stmts
    if len(stmts) > max_statements:  # keep what this source said, then the newest
        mine = [s for s in stmts if source_id in s.sources]
        rest = [s for s in stmts if source_id not in s.sources][-max(0, max_statements - len(mine)):]
        keep = {s.id for s in mine + rest}
        shown = [s for s in stmts if s.id in keep]
    out = [f"PAGE {page.id} [{page.type}] {page.title}"]
    if page.aliases:
        out.append("  aliases: " + "; ".join(page.aliases))
    out.append("  sources on this page: " + (", ".join(page.sources) or "-"))
    for sec in page.sections:
        lines = [s for s in sec.items if isinstance(s, P.Statement) and s in shown]
        if not lines:
            continue
        out.append(f"  ## {sec.name}")
        for s in lines:
            d = f" date={s.date}" if s.date else ""
            out.append(f"  - [{s.id}] ({s.state}{d}; sources {','.join(s.sources)}) {s.text}")
    if len(shown) < len(stmts):
        out.append(f"  ({len(stmts) - len(shown)} older statements of other sources not shown)")
    return "\n".join(out)


class Ingest:
    def __init__(self, settings: Settings, store: WikiStore, llm: LlmClient, registry):
        self.s, self.store, self.llm, self.registry = settings, store, llm, registry

    # ---------------------------------------------------------------- candidates
    def candidates(self, src: SourceInput, text: str) -> list[str]:
        store = self.store
        haystack = P.norm(" ".join([src.title or "", json.dumps(src.frontmatter or {}, ensure_ascii=False), text]))
        scored: dict[str, float] = {}
        for pid in store.by_source.get(src.id, ()):
            scored[pid] = scored.get(pid, 0) + 1000  # pages that already cite this source
        for par in src.parent_ids:
            for pid in store.by_source.get(par, ()):
                scored[pid] = scored.get(pid, 0) + 100
        for name, ids in store.names.items():
            if len(name) < 3 or name not in haystack:
                continue
            for pid in ids:
                scored[pid] = scored.get(pid, 0) + 10 + min(len(name), 40) / 10
        for isin in set(ISIN.findall(text)):
            for pid in store.names.get(P.norm(isin), ()):
                scored[pid] = scored.get(pid, 0) + 50
        for ident in self.source_idents(src, text):  # same identifier = same page, whatever the name (AK-16)
            for pid in store.idents.get(ident, ()):
                scored[pid] = scored.get(pid, 0) + 60
        ranked = sorted(scored, key=lambda p: (-scored[p], p))
        return ranked[: max(self.s.max_candidates, len(store.by_source.get(src.id, ())) )]

    @staticmethod
    def source_idents(src: SourceInput, text: str) -> set[str]:
        return P.extract_idents(" ".join([src.title or "", json.dumps(src.frontmatter or {}, ensure_ascii=False),
                                          text]))

    @staticmethod
    def source_alnum(src: SourceInput, text: str) -> str:
        parts = [src.title or "", text, *[str(p.get("content") or "") for p in src.parents]]
        return P._alnum(" ".join(parts))

    @staticmethod
    def entry_idents(e: dict, alnum: str, src_pairs: list | None = None, typ: str | None = None) -> set[str]:
        """Identifiers of one page entry: named by the LLM or found in its title, aliases and statements. Only
        what really stands in the source counts (no invented identifiers)."""
        pairs = []
        for item in e.get("identifiers") or []:
            if isinstance(item, dict):
                c = P.classify_identifier(item.get("kind"), item.get("value"))
            elif isinstance(item, (str, int)):
                c = P.classify_identifier("", item)
            else:
                c = None
            if c:
                pairs.append(c)
        texts = [str(e.get("title") or ""), *[str(a) for a in e.get("aliases") or [] if isinstance(a, (str, int))]]
        texts += [str(o.get("text") or "") for o in e.get("operations") or [] if isinstance(o, dict)]
        for t in texts:
            pairs += P.scan_identifiers(t)
        out: set[str] = set()
        for kind, raw in pairs:
            digits = re.sub(r"\D", "", raw).lstrip("0")
            probe = P._alnum(raw) if kind in ("iban", "isin", "wkn") else digits
            if probe and probe in alnum:
                out.update(P.to_ident(kind, raw))
        if not out and src_pairs:  # the LLM named none: a source with exactly one fitting identifier gives it
            fit = [(k, r) for k, r in src_pairs if k == "isin"] if typ == "security" else \
                  [(k, r) for k, r in src_pairs if k in ("iban", "depot", "account")] if typ == "account" else []
            if len({tuple(P.to_ident(k, r)) for k, r in fit}) == 1:
                out.update(P.to_ident(*fit[0]))
        return out

    def check_broken(self, src: SourceInput, text: str) -> None:
        hay = P.norm(" ".join([src.title or "", text]))
        for b in self.store.broken.values():
            if src.id in b.sources or (len(b.title) >= 4 and b.title in hay):
                raise BrokenPage(f"Wiki-Seite {b.path} hat ein ungültiges Frontmatter ({b.reason}); sie wird nicht "
                                 "überschrieben und keine zweite Seite zur selben Entität angelegt")

    # ---------------------------------------------------------------- phase 1
    def estimate(self, *texts: str) -> int:
        """Safe (high) estimate of the tokens of the texts."""
        return int(sum(len(x) for x in texts) / self.s.chars_per_token) + 1

    def _fit(self, system: str, src: SourceInput, part: str, n: int, total: int, shown: list[P.Page],
             limit: int) -> str | None:
        """The request for this part that fits `limit` tokens together with the reserved answer (AK-62):
        first fewer statements per candidate page (EC-12), then fewer candidates, then shorter parent texts.
        None: not even without candidates it fits → the caller makes the part smaller."""
        room = limit - self.s.max_tokens - self.estimate(system)
        full = self.s.max_statements
        for parent_chars in (3000, 500):
            for stm in dict.fromkeys([full, full // 2, full // 4, 10]):
                stm = max(3, min(stm, full))
                req = self._request(src, part, n, total, shown, stm, parent_chars)
                if self.estimate(req) <= room:
                    return req
            for keep in range(len(shown) - 1, -1, -1):
                req = self._request(src, part, n, total, shown[:keep], 3, parent_chars)
                if self.estimate(req) <= room:
                    return req
        return None

    async def _ask_part(self, system: str, src: SourceInput, part: str, n: int, total: int,
                        shown: list[P.Page], limit: int) -> tuple[dict | None, list[str], int]:
        """One LLM call for a part. Returns (answer, rest, limit): `rest` are smaller pieces the part had to be
        cut into (answer None, EC-13), or [] when the answer is there. A gateway overflow shrinks the limit (AK-64)."""
        for _ in range(8):
            req = self._fit(system, src, part, n, total, shown, limit)
            if req is None:
                if len(part) < 400:
                    raise ContextTooLarge("zu groß für das Kontextfenster (Steuerdatei, Quelle und Antwortreserve)")
                return None, split_sections(part, max(200, len(part) // 2)), limit
            try:
                return await self.llm.ask(system, req), [], limit
            except ContextOverflow as exc:
                limit = int(limit * 0.8)
                logger.warning("Context overflow for %s (part %d); request made smaller (limit now %d tokens): %s",
                               src.id, n, limit, exc)
        raise ContextTooLarge("zu groß für das Kontextfenster (das Gateway lehnt auch verkleinerte Anfragen ab)")

    def _request(self, src: SourceInput, part: str, n: int, total: int, shown: list[P.Page],
                 max_statements: int | None = None, parent_chars: int = 3000) -> str:
        out = ["SOURCE (processed)", *_meta_lines(src), ""]
        if src.parents:
            out.append("PARENT MAILS (this source is an attachment of them; may be cited, ids below)")
            for p in src.parents:
                out += [f"- id: {p['id']}  title: {p.get('title')}  from: {p.get('from')}  date: {p.get('date')}",
                        f"  summary: {p.get('summary') or ''}", f"  text: {(p.get('content') or '')[:parent_chars]}"]
            out.append("")
        out.append("CITABLE SOURCE IDS: " + ", ".join([src.id, *src.parent_ids]))
        out.append("")
        out.append("EXISTING PAGES (candidates)" if shown else "EXISTING PAGES: none matched")
        for page in shown:
            out.append(render_candidate(page, src.id, max_statements or self.s.max_statements))
        out += ["", f"SOURCE TEXT (part {n} of {total})", "-----", part, "-----"]
        return "\n".join(out)

    def _resolve(self, answer: dict, work: dict[str, P.Page], created: dict[str, dict], alnum: str = "", src_pairs: list | None = None) -> list[tuple]:
        entries = answer.get("pages")
        if not isinstance(entries, list):
            raise P.Rejected("Antwort ohne Liste „pages“")
        store, plan, local = self.store, [], {}
        for e in entries:
            if not isinstance(e, dict):
                raise P.Rejected("Seiteneintrag ist kein Objekt")
            pid, ref = e.get("page"), e.get("ref")
            ops = e.get("operations") or []
            if not isinstance(ops, list):
                raise P.Rejected("„operations“ ist keine Liste")
            for op in ops:
                if isinstance(op, dict):
                    op.pop("id", None)
            idents = self.entry_idents(e, alnum, src_pairs, store.pages[str(pid)].type
                                       if pid and str(pid) in store.pages else e.get("type"))  # from the raw answer, before numbers are shortened
            title_raw = str(e.get("title") or "").strip()
            aliases_raw = [str(a).strip() for a in (e.get("aliases") or [])
                           if isinstance(a, (str, int, float)) and str(a).strip()]
            if title_raw:
                title_raw, aliases_raw = P.latin_title(title_raw, aliases_raw)
            strict = (store.pages[str(pid)].type if pid and str(pid) in store.pages else e.get("type")) == "account"
            e["title"] = P.mask_numbers(title_raw, strict)
            e["aliases"] = [P.mask_numbers(a, strict) for a in aliases_raw]
            e["_idents"] = sorted(idents)
            if pid:
                pid = str(pid)
                if pid in created or pid in store.pages:
                    pass
                elif any(pid in b.ids for b in store.broken.values()):
                    raise BrokenPage(f"Wiki-Seite {pid} hat ein ungültiges Frontmatter und wird nicht überschrieben")
                else:
                    raise P.Rejected(f"Seite {pid} gibt es nicht")
            else:
                typ, title = e.get("type"), str(e.get("title") or "").strip()
                if typ not in P.TYPES or not title:
                    raise P.Rejected("Neue Seite ohne gültigen Typ oder Titel")
                key = P.norm(title)
                by_ident = sorted({i for x in idents for i in store.idents.get(x, ()) if store.pages[i].type == typ} |
                                  {i for i, c in created.items() if c["type"] == typ and idents & set(c.get("idents", ()))})
                hit = [i for i in store.names.get(key, ()) if store.pages[i].type == typ] + \
                      [i for i, c in created.items() if c["type"] == typ and P.norm(c["title"]) == key]
                if by_ident:
                    pid = by_ident[0]  # same identifier = same page, the new name becomes an alias (AK-16, AK-22)
                    e["aliases"] = [title, *e["aliases"]]
                    e["title"] = ""
                elif hit:
                    pid = sorted(hit)[0]  # same entity: extend instead of a second page (AK-16)
                else:
                    for b in store.broken.values():
                        if b.title == P.norm(P.slug(title).replace("-", " ")) or key in b.title:
                            raise BrokenPage(f"Wiki-Seite {b.path} hat ein ungültiges Frontmatter; keine zweite "
                                             "Seite zur selben Entität")
                    pid = P.new_page_id()
                    created[pid] = {"type": typ, "title": title[:P.MAX_TITLE], "aliases": [], "idents": []}
            if pid in created:
                created[pid]["idents"] = sorted({*created[pid].get("idents", ()), *idents})
            if ref:
                local[str(ref)] = pid
            plan.append((pid, e, ops))
        return plan

    def _page(self, pid: str, work: dict[str, P.Page], created: dict) -> P.Page:
        if pid not in work:
            if pid in created:
                c = created[pid]
                work[pid] = P.Page(pid, c["type"], c["title"], [], [], "")
            else:
                work[pid] = self.store.pages[pid].copy()
        return work[pid]

    def _apply(self, answer, work, created, log, ctx, alnum: str = "", src_pairs: list | None = None) -> int:
        plan = self._resolve(answer, work, created, alnum, src_pairs)
        local = {}
        for pid, e, _ in plan:
            if e.get("ref"):
                local[str(e["ref"])] = pid
        known = set(self.store.pages) | set(created)
        changes = 0
        for pid, e, ops in plan:
            page = self._page(pid, work, created)
            title = str(e.get("title") or "").strip()
            alias_add = [str(a).strip() for a in (e.get("aliases") or []) if isinstance(a, (str, int, float)) and str(a).strip()]
            n = P.apply_page_ops(page, ops, ctx, known, local)
            if pid in created and not n:
                continue
            idents = e.get("_idents") or []
            n += self._names(page, title, alias_add) + P.add_idents(page, idents)
            changes += n
            log.append({"page": pid, "title": title, "aliases": alias_add, "idents": idents, "ops": ops,
                        "local": local})
        for pid in [p for p in created if p in work and not list(work[p].statements())]:
            work.pop(pid)  # a new page without any statement is not created
            created.pop(pid)
        return changes

    @staticmethod
    def _names(page: P.Page, title: str, aliases: list[str]) -> int:
        n = 0
        have = {P.norm(x) for x in page.names()}
        if title and P.norm(title) != P.norm(page.title) and page.path:
            page.aliases.append(page.title)
            page.title = title[:P.MAX_TITLE]
            have.add(P.norm(title))
            n += 1
        for a in aliases:
            if P.norm(a) not in have and len(page.aliases) < P.MAX_ALIASES:
                page.aliases.append(a[:P.MAX_TITLE])
                have.add(P.norm(a))
                n += 1
        return n

    # ---------------------------------------------------------------- depot ↔ security links
    def _link_depots(self, src: SourceInput, text: str, work, created, log, ctx) -> None:
        """AK-22, AK-24: a security page cited by this source links the depot page(s) whose depot number the
        source names, and the depot page links the securities. Done by the service, not left to the LLM."""
        store = self.store
        depots_in_source = {i for i in self.source_idents(src, text) if i.startswith("depot:")}
        if not depots_in_source:
            return
        depots = []
        for pid in dict.fromkeys([*store.pages, *created]):
            page = work.get(pid) or store.pages.get(pid)
            idents = page.idents if page else created[pid].get("idents", ())
            ctype = page.type if page else created[pid]["type"]
            if ctype == "account" and depots_in_source & set(idents):
                depots.append(pid)
        secs = [pid for pid, pg in work.items() if pg.type == "security" and src.id in pg.sources]
        if not depots or not secs:
            return
        de = self.s.language == "de"
        held, holds = ("Gehalten im Depot", "Enthält Wertpapier") if de else ("Held in depot", "Holds security")
        known = set(store.pages) | set(created)
        for d in sorted(depots):
            dpage = self._page(d, work, created)
            for s_id in sorted(secs):
                spage = work[s_id]
                for page, target, label, section in ((spage, dpage, held, "Depots" if de else "Depots"),
                                                     (dpage, spage, holds, "Wertpapiere" if de else "Securities")):
                    ops = []
                    existing = next((st for st in page.statements() if f"(page:{target.id})" in st.text), None)
                    if existing:
                        ops.append({"op": "cite", "statement": existing.id})
                    else:
                        ops.append({"op": "add", "section": section, "state": "fact", "sources": [src.id],
                                    "text": f"{label} [{target.title}](page:{target.id})"})
                    if P.apply_page_ops(page, ops, ctx, known, {}):
                        log.append({"page": page.id, "title": "", "aliases": [], "idents": [], "ops": ops,
                                    "local": {}})

    async def plan(self, src: SourceInput) -> dict:
        """Phase 1: everything the LLM contributes. Returns the recorded plan for the replay."""
        schema = self.store.schema()
        if schema is None:
            raise SchemaMissing("SCHEMA.md fehlt, ist leer oder nicht lesbar")
        async with self.store.lock:
            await self.store.refresh()
        text = src.content or ""
        self.check_broken(src, text)
        sections = split_sections(text, self.s.source_chars)
        ctx = P.Context(src.id, src.parent_ids)
        work: dict[str, P.Page] = {}
        created: dict[str, dict] = {}
        log: list[dict] = []
        for pid in self.store.by_source.get(src.id, ()):  # the changed source is re-derived (AK-28)
            work[pid] = self.store.pages[pid].copy()
        P.strip_source(work, src.id)
        shown_ids = self.candidates(src, text)
        system = system_prompt(self.s, schema)
        alnum = self.source_alnum(src, text)
        src_pairs = P.scan_identifiers(" ".join([src.title or "", text]))
        limit = self.s.context_tokens
        parts, i = list(sections), 0
        while i < len(parts):
            shown = [self._page(pid, work, created) for pid in dict.fromkeys([*shown_ids, *created])
                     if pid in work or pid in self.store.pages or pid in created]
            answer, rest, limit = await self._ask_part(system, src, parts[i], i + 1, len(parts), shown, limit)
            if answer is None:  # only this part is made smaller, the others stay as they are (EC-13)
                parts[i:i + 1] = rest
                continue
            self._apply(answer, work, created, log, ctx, alnum, src_pairs)
            i += 1
        self._link_depots(src, text, work, created, log, ctx)
        return {"created": created, "log": log, "sections": len(parts), "stripped": sorted(work)}

    # ---------------------------------------------------------------- phase 2
    async def commit(self, src: SourceInput, plan: dict | None, batch: bool) -> Result:
        """Replay onto the current pages and commit (all pages in one commit)."""
        store = self.store
        async with store.lock:
            await store.refresh()
            fresh: dict[str, P.Page] = {}
            before: dict[str, str] = {}
            for pid in store.by_source.get(src.id, ()):
                fresh[pid] = store.pages[pid].copy()
                before[pid] = store.pages[pid].render()
            changed_ids = set(P.strip_source(fresh, src.id))
            new_ids: set[str] = set()
            if plan:
                for pid, c in plan["created"].items():
                    if pid not in store.pages:
                        fresh[pid] = P.Page(pid, c["type"], c["title"], [], [], "")
                        new_ids.add(pid)
                ctx = P.Context(src.id, src.parent_ids, strict=False)
                known = set(store.pages) | set(plan["created"])
                for entry in plan["log"]:
                    pid = entry["page"]
                    if pid not in store.pages and pid not in fresh and pid not in plan["created"]:
                        pid = store.merged_target(pid) or pid  # merged by the lint meanwhile (PROJ-130)
                    if pid not in fresh:
                        if pid not in store.pages:
                            logger.warning("Page %s vanished before the commit of %s; its changes are skipped", pid, src.id)
                            continue
                        fresh[pid] = store.pages[pid].copy()
                        before[pid] = store.pages[pid].render()
                    page = fresh[pid]
                    n = P.apply_page_ops(page, entry["ops"], ctx, known, entry["local"])
                    n += self._names(page, entry["title"], entry["aliases"]) + P.add_idents(page, entry.get("idents", ()))
                    if n:
                        changed_ids.add(pid)
            files: dict[str, str | None] = {}
            result = Result(sections=(plan or {}).get("sections", 1))
            out_pages: dict[str, P.Page] = {}
            touched_types = set()
            for pid, page in fresh.items():
                is_new = pid in new_ids
                if is_new and not list(page.statements()):
                    continue
                if not is_new and (pid not in changed_ids or page.render() == before.get(pid)):
                    continue
                new_path = P.file_path(page)
                if page.path and page.path != new_path:
                    files[page.path] = None
                page.path = new_path
                files[new_path] = page.render()
                out_pages[pid] = page
                touched_types.add(page.type)
                (result.created if is_new else result.changed).append(page.title)
            if not files:
                return result
            merged = {**store.pages, **out_pages}
            for kind in sorted(touched_types):
                path, text = P.render_index(kind, list(merged.values()), self.s.language)
                files[path] = text
            title = re.sub(r"\s+", " ", src.title or "").strip()[:120]
            reply = await self.registry.commit(files, f"wiki: {src.id} {title}", batch=batch, key=src.id)
            result.commit = reply.get("commit")
            store.apply_written(files, out_pages)
            return result

    async def remove(self, src_id: str, title: str, batch: bool) -> Result:
        """Deleted source or mail that is no longer `important`: its contributions go, no LLM (AK-29, AK-31)."""
        probe = SourceInput(src_id, "document", title, {}, "")
        async with self.store.lock:
            await self.store.refresh()
            if not self.store.by_source.get(src_id):
                return Result()
        return await self.commit(probe, None, batch)

    async def run(self, src: SourceInput, batch: bool) -> Result:
        plan = await self.plan(src)
        return await self.commit(src, plan, batch)
