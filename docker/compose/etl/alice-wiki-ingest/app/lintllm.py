"""Nightly wiki lint, class 2 (PROJ-130): page groups, the request to the LLM and the checks of its answer.

The LLM never writes pages. It names contradictions, outdated statements and cross references; this module
checks every operation against the hard limits of the spec (independent of SCHEMA.md and of the answer) and
turns the valid ones into recorded changes that are replayed onto the current pages under the write lock.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from . import pages as P
from .lintmech import LINK, page_links

RELATED = {"de": "Verwandte Seiten", "en": "Related pages"}
PHRASE = {"de": {"contradiction": "Gegenaussage", "outdated": "Neuere Aussage"},
          "en": {"contradiction": "Counter-statement", "outdated": "Newer statement"}}
HUB_SOURCE = 200  # a source cited on more pages than this does not make pages neighbours

SYSTEM = """You check a group of pages of a household wiki (Markdown pages in a git repository) for problems that
span several pages. You never write page files and never decide anything about content: you only point out
(1) contradictions between pages, (2) statements that a newer, dated statement on another page has made obsolete,
(3) missing cross references between related pages. The service checks and applies what you answer.

Wiki language: {code} ({language}). Write the text of cross references in {language}.

Answer with ONE JSON object:
{{"pages": [
  {{"page": "<id of a page of the group>",
    "operations": [
      {{"op": "mark", "statement": "<statement id>", "state": "contradiction",
        "with": [{{"page": "<page id>", "statement": "<statement id>"}}]}},
      {{"op": "mark", "statement": "<id of the OLDER statement>", "state": "outdated",
        "with": [{{"page": "<page id>", "statement": "<id of the NEWER statement>"}}]}},
      {{"op": "add", "section": "{related}", "text": "<one line that links the other page as [Title](page:<id>)>",
        "sources": ["<source id that BOTH pages cite>"]}}
    ]}}
]}}
{{"pages": []}} means: nothing to report.

Rules the service enforces (an answer that breaks one is discarded for the whole group):
- Only pages and statements of this group. Never create pages, never change titles, aliases or identifiers.
- Never delete or reword a statement. Allowed are only: marking a statement as contradiction or outdated, and new
  cross reference statements.
- contradiction: statements on DIFFERENT pages say different things about the same matter. "with" lists the other
  statements; the service marks both sides. Do not report differences of period or of different items.
- outdated: both statements carry a date; the statement in "with" is the newer one and replaces the marked one.
- cross reference: only between two pages that cite at least one common source, and cite such a source. A page
  that no other page links (ORPHAN) should be linked from a page it shares a source with.
- Source links only to sources that are cited on a page of this group. Page links only to pages of this group.

The rules of the wiki follow (SCHEMA.md, maintained by the household):
=====
{schema}
=====
"""


class Discarded(Exception):
    """The answer breaks a rule or is unusable: nothing is written for this group (AK-24, AK-26, AK-27)."""


def system_prompt(code: str, language_name: str, schema: str) -> str:
    return SYSTEM.format(code=code, language=language_name, related=RELATED.get(code, RELATED["en"]),
                         schema=schema.strip())


# ---------------------------------------------------------------- the graph and the groups
class Graph:
    """Links between pages (both directions, from the statements) and the sources they share. Reads the live
    pages of the store; `update` follows pages that were rewritten."""

    def __init__(self, store):
        self.store = store
        self.out: dict[str, set[str]] = {}
        self.inc: dict[str, set[str]] = {}
        for pid in store.pages:
            self.out[pid] = self._links(pid)
            for t in self.out[pid]:
                self.inc.setdefault(t, set()).add(pid)

    @property
    def pages(self) -> dict[str, P.Page]:
        return self.store.pages

    def _links(self, pid: str) -> set[str]:
        found = set()
        for text in page_links(self.pages[pid]):
            for m in LINK.finditer(text):
                if m.group(2) == "page" and m.group(3) in self.pages and m.group(3) != pid:
                    found.add(m.group(3))
        return found

    def update(self, pids) -> None:
        for pid in pids:
            for t in self.out.get(pid, ()):
                self.inc.get(t, set()).discard(pid)
            self.out[pid] = self._links(pid) if pid in self.pages else set()
            for t in self.out[pid]:
                self.inc.setdefault(t, set()).add(pid)

    def linked(self, pid: str) -> set[str]:
        return {q for q in self.out.get(pid, set()) | self.inc.get(pid, set()) if q in self.pages}

    def shared(self, a: str, b: str) -> list[str]:
        return sorted(set(self.pages[a].sources) & set(self.pages[b].sources))

    def neighbours(self, pid: str) -> set[str]:
        out = self.linked(pid)
        for s in self.pages[pid].sources:
            ids = self.store.by_source.get(s, ())
            if len(ids) <= HUB_SOURCE:
                out |= {q for q in ids if q in self.pages}
        out.discard(pid)
        return out

    def is_orphan(self, pid: str) -> bool:
        return not any(q in self.pages for q in self.inc.get(pid, ()))

    def group(self, seed: str, limit: int) -> list[str]:
        """The seed, then the pages linked with it, then the pages that share sources with it (most shared first)."""
        linked = sorted(self.linked(seed), key=lambda q: (-len(self.shared(seed, q)), q))
        others = sorted(self.neighbours(seed) - set(linked), key=lambda q: (-len(self.shared(seed, q)), q))
        return [seed, *linked, *others][:limit]


# ---------------------------------------------------------------- the request
def render_group(group: list[str], graph: Graph, max_statements: int) -> str:
    pages = graph.pages
    orphans = {p for p in group if graph.is_orphan(p)}
    out = ["GROUP OF PAGES"]
    for pid in group:
        page = pages[pid]
        out.append(f"PAGE {pid} [{page.type}] {page.title}" + ("  (ORPHAN: no page links it)" if pid in orphans else ""))
        if page.aliases:
            out.append("  aliases: " + "; ".join(page.aliases))
        out.append("  sources on this page: " + (", ".join(page.sources) or "-"))
        linked = sorted(graph.linked(pid) & set(group))
        if linked:
            out.append("  linked with: " + ", ".join(linked))
        shown = 0
        for sec in page.sections:
            lines = [s for s in sec.items if isinstance(s, P.Statement)]
            if not lines:
                continue
            out.append(f"  ## {sec.name}")
            for s in lines:
                if shown >= max_statements:
                    break
                shown += 1
                d = f" date={s.date}" if s.date else ""
                out.append(f"  - [{s.id}] ({s.state}{d}; sources {','.join(s.sources)}) {s.text}")
        total = len(list(page.statements()))
        if total > shown:
            out.append(f"  ({total - shown} more statements not shown)")
    out.append("")
    out.append("SHARED SOURCES")
    any_shared = False
    for i, a in enumerate(group):
        for b in group[i + 1:]:
            sh = graph.shared(a, b)
            if sh:
                any_shared = True
                out.append(f"  {a} & {b}: {', '.join(sh)}")
    if not any_shared:
        out.append("  none")
    return "\n".join(out)


# ---------------------------------------------------------------- checking the answer
def _ref(group: dict[str, P.Page], pid, sid, what: str) -> tuple[P.Page, P.Statement]:
    page = group.get(str(pid))
    if page is None:
        raise Discarded(f"{what}: Seite {pid} gehört nicht zur Seitengruppe")
    st = page.stmt(str(sid))
    if st is None:
        raise Discarded(f"{what}: Aussage {sid} gibt es auf der Seite „{page.title}“ nicht")
    return page, st


def check_answer(answer: dict, group: dict[str, P.Page], language: str) -> list[dict]:
    """Validate the answer and return the recorded changes (see `apply_change`). Raises Discarded."""
    entries = answer.get("pages")
    if not isinstance(entries, list):
        raise Discarded("Antwort ohne Liste „pages“")
    group_sources = {s for p in group.values() for s in p.sources}
    related = RELATED.get(language, RELATED["en"])
    changes: list[dict] = []

    def mark(page_id: str, sid: str, state: str, with_page: str, extra_sources=()) -> None:
        changes.append({"kind": "mark", "page": page_id, "stmt": sid, "state": state, "with": with_page,
                        "sources": sorted(extra_sources)})

    for e in entries:
        if not isinstance(e, dict):
            raise Discarded("Seiteneintrag ist kein Objekt")
        pid = e.get("page")
        if not pid:
            raise Discarded("Neue Seiten sind nicht erlaubt")
        page = group.get(str(pid))
        if page is None:
            raise Discarded(f"Seite {pid} gehört nicht zur Seitengruppe")
        if e.get("type") not in (None, "", page.type):
            raise Discarded(f"Der Typ der Seite „{page.title}“ darf nicht geändert werden")
        if e.get("title") not in (None, "") and P.norm(str(e["title"])) != P.norm(page.title):
            raise Discarded(f"Der Titel der Seite „{page.title}“ darf nicht geändert werden")
        if e.get("aliases") not in (None, [], "") and (
                not isinstance(e["aliases"], list) or {P.norm(str(a)) for a in e["aliases"]} != {P.norm(a) for a in page.aliases}):
            raise Discarded(f"Die Aliase der Seite „{page.title}“ dürfen nicht geändert werden")
        if e.get("identifiers") not in (None, [], "") or e.get("idents") not in (None, [], ""):
            raise Discarded(f"Die Kennungen der Seite „{page.title}“ dürfen nicht geändert werden")
        ops = e.get("operations") or []
        if not isinstance(ops, list):
            raise Discarded("„operations“ ist keine Liste")
        for op in ops:
            if not isinstance(op, dict):
                raise Discarded("Operation ist kein Objekt")
            kind = op.get("op")
            if kind == "mark":
                _, st = _ref(group, pid, op.get("statement"), "mark")
                state = op.get("state")
                if state not in ("contradiction", "outdated"):
                    raise Discarded(f"Aussage {st.id} auf „{page.title}“: erlaubt ist nur Widerspruch oder Veraltet "
                                    f"(nicht {state!r})")
                if op.get("text") not in (None, "") and P.norm(str(op["text"])) != P.norm(st.text):
                    raise Discarded(f"Aussage {st.id} auf „{page.title}“ darf nicht umformuliert werden")
                extra = op.get("sources") or []
                if not isinstance(extra, list) or any(not isinstance(s, str) for s in extra):
                    raise Discarded("„sources“ ist keine Liste von Quell-IDs")
                bad = sorted({s for s in extra if s not in group_sources})
                if bad:
                    raise Discarded(f"Quellenlink auf eine Quelle, die auf keiner Seite der Gruppe belegt ist: {', '.join(bad)}")
                partners = op.get("with")
                if not isinstance(partners, list) or not partners:
                    raise Discarded(f"Aussage {st.id} auf „{page.title}“: „with“ fehlt")
                for w in partners:
                    if not isinstance(w, dict):
                        raise Discarded("„with“ enthält ein Nicht-Objekt")
                    opage, ost = _ref(group, w.get("page"), w.get("statement"), "with")
                    if opage.id == page.id:
                        raise Discarded(f"Aussage {st.id}: Widerspruch bzw. Veraltet nur zwischen verschiedenen Seiten")
                    if state == "outdated":
                        if not st.date or not ost.date or not ost.date > st.date:
                            raise Discarded(f"Aussage {st.id} auf „{page.title}“: Veraltet nur, wenn beide Aussagen "
                                            "datiert sind und die andere neuer ist")
                        mark(page.id, st.id, "outdated", opage.id, [*extra, *ost.sources])
                    else:
                        mark(page.id, st.id, "contradiction", opage.id, [*extra, *ost.sources])
                        mark(opage.id, ost.id, "contradiction", page.id, st.sources)
            elif kind == "add":
                text = P.clean_text(op.get("text") or "", set(group), {})
                if not text:
                    raise Discarded("Querverweis ohne Text")
                if len(text) > P.MAX_TEXT:
                    raise Discarded("Querverweis ist zu lang")
                targets = sorted({m.group(3) for m in LINK.finditer(text) if m.group(2) == "page" and m.group(3) in group
                                  and m.group(3) != page.id})
                if not targets:
                    raise Discarded(f"Querverweis auf „{page.title}“ ohne Seitenlink auf eine andere Seite der Gruppe")
                common = set(page.sources)
                for t in targets:
                    common &= set(group[t].sources)
                    if not set(page.sources) & set(group[t].sources):
                        raise Discarded(f"Querverweis von „{page.title}“ auf „{group[t].title}“ ohne gemeinsame Quelle")
                cited = op.get("sources")
                if cited in (None, []):
                    cited = sorted(common)[:1]
                if not isinstance(cited, list) or not cited or any(not isinstance(s, str) for s in cited):
                    raise Discarded("Querverweis ohne Quellenlink")
                bad = sorted({s for s in cited if s not in common})
                if bad:
                    raise Discarded(f"Querverweis von „{page.title}“ belegt mit einer Quelle, die nicht auf beiden "
                                    f"Seiten steht: {', '.join(bad)}")
                changes.append({"kind": "add", "page": page.id, "section": related, "text": text, "targets": targets,
                                "sources": sorted(set(cited)), "id": P.new_id()})
            else:
                raise Discarded(f"Operation {kind!r} ist nicht erlaubt (nur mark und add)")
    return changes


# ---------------------------------------------------------------- applying (also onto fresh pages)
@dataclass
class Applied:
    marked: list[dict] = field(default_factory=list)
    crossrefs: list[dict] = field(default_factory=list)
    dropped: int = 0  # changes that no longer fit (the page changed meanwhile, AK-38)


def apply_changes(changes: list[dict], pages: dict[str, P.Page], titles: dict[str, str], language: str) -> Applied:
    """Apply the recorded changes to `pages` (copies). Changes that do not fit any more are dropped. Changes
    that are already in place (marked earlier, link exists) change nothing and are not reported (AK-28)."""
    res = Applied()
    phrase = PHRASE.get(language, PHRASE["en"])
    for ch in changes:
        page = pages.get(ch["page"])
        if page is None:
            res.dropped += 1
            continue
        if ch["kind"] == "mark":
            st = page.stmt(ch["stmt"])
            other = pages.get(ch["with"])
            if st is None or other is None:
                res.dropped += 1
                continue
            changed = False
            if st.state not in P.FOREIGN_STATES:
                st.state, changed = ch["state"], True
            merged = sorted({*st.sources, *[s for s in ch["sources"] if s]})
            if merged != sorted(st.sources):
                st.sources, changed = merged, True
            if f"(page:{other.id})" not in st.text:
                st.text = f"{st.text} {phrase[ch['state']]}: [{other.title}](page:{other.id})"
                changed = True
            if changed:
                res.marked.append({"page": page.id, "statement": st.id, "state": st.state, "with": other.id,
                                   "text": st.text, "sources": list(st.sources)})
        else:
            targets = [pages.get(t) for t in ch["targets"]]
            if any(t is None for t in targets) or not set(ch["sources"]) <= set(page.sources).intersection(
                    *[set(t.sources) for t in targets]):
                res.dropped += 1
                continue
            if all(any(f"(page:{t.id})" in st.text for st in page.statements()) for t in targets):
                continue
            page.section(ch["section"]).items.append(P.Statement(ch["id"], ch["text"], list(ch["sources"]), "fact"))
            res.crossrefs.append({"page": page.id, "targets": [t.id for t in targets], "sources": list(ch["sources"])})
    return res
