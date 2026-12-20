"""Nightly wiki lint, class 1 (PROJ-130): mechanical repairs without an LLM, and the findings that are only
reported (duplicate suspicions, orphans, broken pages).

`mechanical()` works on copies of the parsed pages of the store and returns the files to write; nothing is
decided about content: broken page links become plain text, source links to unknown or deleted sources go,
`sources` is computed again, empty pages are deleted, pages of the same type with the same hard identifier are
merged, the index pages follow the real set of pages. Pages that cannot be read safely (invalid frontmatter,
a statement without any source link) are never touched, only reported.
"""
from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass, field

from . import pages as P

LINK = P._LINK
YIELD_EVERY = 200  # the lint shares the event loop with the ingest and the health check
LEGAL_FORMS = {"gmbh", "ag", "kg", "ug", "se", "inc", "ltd", "co", "mbh", "eg", "kgaa", "sa", "bv", "llc", "plc",
               "ohg", "gbr", "ev", "und", "and", "the", "der", "die", "das", "von", "of"}
IDENT_KINDS = {"isin": "ISIN", "wkn": "WKN", "iban": "IBAN", "acct": "Kontonummer", "depot": "Depotnummer"}


@dataclass
class SourceInfo:
    deleted: bool = False
    title: str = ""
    created: float = 0.0  # seconds since the epoch: the age of a page is the age of its oldest source


@dataclass
class Fixes:
    page_links: dict[str, int] = field(default_factory=dict)  # page id → broken links made plain text
    rewritten_links: dict[str, int] = field(default_factory=dict)  # page id → links to merged pages rewritten
    source_links: dict[str, int] = field(default_factory=dict)  # page id → source links removed
    dropped_statements: dict[str, int] = field(default_factory=dict)  # page id → statements without source left
    sources_recomputed: list[str] = field(default_factory=list)
    deleted_pages: list[tuple[str, str]] = field(default_factory=list)  # (id, title)
    merges: list[dict] = field(default_factory=list)  # winner/loser id + title, ident kind
    index_fixes: list[str] = field(default_factory=list)  # paths

    @property
    def total(self) -> int:
        return (sum(self.page_links.values()) + sum(self.rewritten_links.values()) + sum(self.source_links.values())
                + sum(self.dropped_statements.values()) + len(self.sources_recomputed) + len(self.deleted_pages)
                + len(self.merges) + len(self.index_fixes))


@dataclass
class MechResult:
    files: dict[str, str | None]
    pages: dict[str, P.Page]  # changed pages, as they are written
    final: dict[str, P.Page]  # every page after the repairs
    fixes: Fixes
    sourceless: list[tuple[str, str, int]]  # (page id, title, statements without a source link)
    broken: list[tuple[str, str]]  # (path, reason)
    titles: dict[str, str]  # page id → title, also of pages that are gone now


async def _yield(n: int) -> None:
    if n % YIELD_EVERY == 0:
        await asyncio.sleep(0)


def referenced_sources(pages) -> set[str]:
    return {s for p in pages for st in p.statements() for s in st.sources} | {s for p in pages for s in p.declared or ()}


def ident_kind(ident: str) -> str:
    return IDENT_KINDS.get(ident.split(":", 1)[0], ident.split(":", 1)[0])


# ---------------------------------------------------------------- merge
def _new_statement_id(taken: set[str]) -> str:
    while True:
        sid = P.new_id()
        if sid not in taken:
            return sid


def merge_pages(win: P.Page, lose: P.Page) -> None:
    """Everything of `lose` moves to `win`: statements (equal ones are combined, all source links stay),
    free lines, aliases, the title as an alias, identifiers and the merged ids (AK-13, AK-16, EC-3)."""
    taken = {s.id for s in win.statements()} | {s.id for s in lose.statements()}
    by_text = {(P.norm(s.text), s.state, s.date or ""): s for s in win.statements()}
    remap: dict[str, str] = {}
    moved: list[P.Statement] = []
    for sec in lose.sections:
        if not sec.items:
            continue
        target = win.section(sec.name)
        for it in sec.items:
            if isinstance(it, P.Statement):
                key = (P.norm(it.text), it.state, it.date or "")
                same = by_text.get(key)
                if same is not None:
                    same.sources = sorted({*same.sources, *it.sources})
                    remap[it.id] = same.id
                    continue
                st = P.Statement(it.id, it.text, list(it.sources), it.state, it.date, it.by)
                if any(s.id == st.id for s in win.statements()):
                    st.id = _new_statement_id(taken)
                    taken.add(st.id)
                    remap[it.id] = st.id
                target.items.append(st)
                by_text[key] = st
                moved.append(st)
            elif it not in target.items:
                target.items.append(it)
    for st in moved:
        if st.by in remap:
            st.by = remap[st.by]
    have = {P.norm(n) for n in win.names()}
    for name in [*lose.aliases, lose.title]:
        if P.norm(name) not in have:
            win.aliases.append(name)
            have.add(P.norm(name))
    P.add_idents(win, lose.idents)
    merged = {*(win.extra.get("merged_ids") or []), *(lose.extra.get("merged_ids") or []), lose.id}
    merged.discard(win.id)
    win.extra["merged_ids"] = sorted(merged)


def _rank(page: P.Page, sources: dict[str, SourceInfo]):
    """Most sources first, then the older page (age of its oldest source), then the id (deterministic)."""
    created = min((sources[s].created for s in page.sources if s in sources), default=float("inf"))
    return (-len(page.sources), created, page.id)


def duplicate_groups(pages: dict[str, P.Page]) -> list[list[str]]:
    """Pages of the same type that share at least one identifier (transitively)."""
    parent: dict[str, str] = {}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    owner: dict[tuple[str, str], str] = {}
    for pid, page in pages.items():
        parent.setdefault(pid, pid)
        for ident in page.idents:
            key = (page.type, ident)
            if key in owner:
                parent[find(pid)] = find(owner[key])
            else:
                owner[key] = pid
    groups: dict[str, list[str]] = {}
    for pid in parent:
        groups.setdefault(find(pid), []).append(pid)
    return [sorted(g) for g in groups.values() if len(g) > 1]


# ---------------------------------------------------------------- links
def fix_links(text: str, own_id: str, known: set[str], merged: dict[str, str]) -> tuple[str, int, int]:
    """(new text, broken links made plain text, links rewritten to the page that took over)."""
    counts = [0, 0]

    def repl(m):
        label, scheme, target = m.group(1), m.group(2), m.group(3)
        if scheme != "page":
            return m.group(0)
        if target in known:
            return m.group(0)
        new = merged.get(target)
        if new is None:
            counts[0] += 1
            return label
        counts[1] += 1
        return label if new == own_id else f"[{label}](page:{new})"
    return LINK.sub(repl, text), counts[0], counts[1]


def page_links(page: P.Page):
    for sec in page.sections:
        for it in sec.items:
            yield it.text if isinstance(it, P.Statement) else it


# ---------------------------------------------------------------- the repairs
async def mechanical(store, sources: dict[str, SourceInfo], language: str) -> MechResult:
    fixes = Fixes()
    pages = {pid: p.copy() for pid, p in store.pages.items()}
    titles = {pid: p.title for pid, p in pages.items()}
    touched: set[str] = set()
    sourceless = []
    for n, (pid, page) in enumerate(sorted(pages.items())):
        count = sum(1 for st in page.statements() if not st.sources)
        if count:
            sourceless.append((pid, page.title, count))
        await _yield(n)
    protected = {pid for pid, _, _ in sourceless}  # never touched (AK-19)

    # source links to unknown or deleted sources, statements left without a source, `sources`
    for n, (pid, page) in enumerate(pages.items()):
        await _yield(n)
        if pid in protected:
            continue
        removed = dropped = 0
        for sec in page.sections:
            keep = []
            for it in sec.items:
                if isinstance(it, P.Statement):
                    bad = [s for s in it.sources if s not in sources or sources[s].deleted]
                    if bad:
                        removed += len(bad)
                        it.sources = [s for s in it.sources if s not in bad]
                        if not it.sources:
                            dropped += 1
                            continue
                keep.append(it)
            sec.items = keep
        if dropped:
            live = {s.id for s in page.statements()}
            for st in page.statements():
                if st.by and st.by not in live:
                    st.by = None
        if removed:
            fixes.source_links[pid] = removed
            touched.add(pid)
        if dropped:
            fixes.dropped_statements[pid] = dropped
        if page.declared is not None and page.declared != page.sources:
            fixes.sources_recomputed.append(pid)
            touched.add(pid)

    # empty pages (also pages that lost all statements above, EC-2)
    for pid in [p for p, pg in pages.items() if p not in protected and not list(pg.statements())]:
        fixes.deleted_pages.append((pid, pages[pid].title))
        pages.pop(pid)
        touched.discard(pid)
        fixes.source_links.pop(pid, None)
        fixes.dropped_statements.pop(pid, None)
        if pid in fixes.sources_recomputed:
            fixes.sources_recomputed.remove(pid)

    # same hard identifier and same type → one page (AK-13 … AK-17)
    deleted_paths = {store.pages[pid].path: None for pid, _ in fixes.deleted_pages}
    mergeable = {pid: pg for pid, pg in pages.items() if pid not in protected}
    for group in duplicate_groups(mergeable):
        ranked = sorted(group, key=lambda pid: _rank(pages[pid], sources))
        win = pages[ranked[0]]
        for lid in ranked[1:]:
            lose = pages.pop(lid)
            shared = sorted(set(win.idents) & set(lose.idents))
            fixes.merges.append({"winner": win.id, "winner_title": win.title, "loser": lid,
                                 "loser_title": lose.title, "ident": ident_kind(shared[0]) if shared else "?"})
            merge_pages(win, lose)
            titles[lid] = lose.title
            deleted_paths[store.pages[lid].path] = None
            touched.discard(lid)
            touched.add(win.id)

    # links: broken ones become plain text, links to merged pages follow the page that took over (AK-8, AK-17)
    known = set(pages) | {i for b in store.broken.values() for i in b.ids} | {f"idx-{t}" for t in ("start", *P.TYPES)}
    merged_map: dict[str, str] = {}
    for pid, page in pages.items():
        for mid in page.extra.get("merged_ids") or ():
            if mid not in known:
                merged_map[str(mid)] = pid
    for n, (pid, page) in enumerate(pages.items()):
        await _yield(n)
        if pid in protected:
            continue
        broken = rewritten = 0
        for sec in page.sections:
            for i, it in enumerate(sec.items):
                if isinstance(it, P.Statement):
                    new, b, r = fix_links(it.text, pid, known, merged_map)
                    it.text = new
                else:
                    new, b, r = fix_links(it, pid, known, merged_map)
                    sec.items[i] = new
                broken, rewritten = broken + b, rewritten + r
        if broken:
            fixes.page_links[pid] = broken
            touched.add(pid)
        if rewritten:
            fixes.rewritten_links[pid] = rewritten
            touched.add(pid)

    files: dict[str, str | None] = dict(deleted_paths)
    out_pages: dict[str, P.Page] = {}
    for pid in sorted(touched):
        page = pages[pid]
        files[page.path] = page.render()
        out_pages[pid] = page

    # index pages and start page follow the real set of pages (AK-11)
    for kind in ("start", *P.TYPES):
        path, text = P.render_index(kind, list(pages.values()), language)
        if store.texts.get(path) != text:
            files[path] = text
            fixes.index_fixes.append(path)
    broken_pages = [(path, b.reason) for path, b in sorted(store.broken.items())]
    return MechResult(files, out_pages, pages, fixes, sorted(sourceless, key=lambda x: x[1]), broken_pages, titles)


# ---------------------------------------------------------------- only reported
def orphans(pages: dict[str, P.Page]) -> list[str]:
    """Pages that no other page links (index pages do not count): ids, sorted by title."""
    linked: set[str] = set()
    for pid, page in pages.items():
        for text in page_links(page):
            for m in LINK.finditer(text):
                if m.group(2) == "page" and m.group(3) != pid:
                    linked.add(m.group(3))
    return sorted((p for p in pages if p not in linked), key=lambda p: (P.norm(pages[p].title), p))


def _tokens(name: str) -> tuple[str, ...]:
    return tuple(t for t in re.findall(r"\w+", P.norm(name)) if t not in LEGAL_FORMS)


def _acronym(short: str, tokens: tuple[str, ...]) -> bool:
    """`swm` for ('stadtwerke', 'musterstadt'): first letter of the first and last word, the rest in between."""
    if not 2 <= len(short) <= 6 or not short.isalpha() or len(tokens) < 2:
        return False
    if short[0] != tokens[0][0] or short[-1] != tokens[-1][0]:
        return False
    rest = "".join(tokens)
    pos = 0
    for ch in short[1:-1]:
        pos = rest.find(ch, pos + 1)
        if pos < 0:
            return False
    return True


def duplicate_suspects(pages: dict[str, P.Page], limit: int) -> tuple[list[tuple[str, str]], int]:
    """Pages of the same type with similar names or aliases and no common identifier (report only, AK-31).
    Two pages that both carry identifiers, but none in common, are different things (two accounts of a bank).
    Returns (pairs, number of pairs left out because of the limit)."""
    names: dict[str, list[tuple[str, ...]]] = {}
    by_token: dict[tuple[str, str], set[str]] = {}
    by_edge: dict[tuple[str, str, str], set[str]] = {}
    for pid, page in pages.items():
        toks = [t for t in (_tokens(n) for n in page.names()) if t]
        names[pid] = toks
        for t in toks:
            for w in t:
                if len(w) >= 4:
                    by_token.setdefault((page.type, w), set()).add(pid)
            if len(t) >= 2:
                by_edge.setdefault((page.type, t[0][0], t[-1][0]), set()).add(pid)
    pairs: set[tuple[str, str]] = set()

    def consider(a: str, b: str) -> None:
        if a == b:
            return
        pa, pb = pages[a], pages[b]
        if pa.type != pb.type or (set(pa.idents) & set(pb.idents)) or (pa.idents and pb.idents):
            return
        for ta in names[a]:
            for tb in names[b]:
                sa, sb = set(ta), set(tb)
                small, big = (sa, sb) if len(sa) <= len(sb) else (sb, sa)
                if small <= big and (len(small) >= 2 or max(len(w) for w in small) >= 4):
                    pairs.add((min(a, b), max(a, b)))
                    return

    for ids in by_token.values():
        if 1 < len(ids) <= 40:  # a word that half of the wiki contains does not tell anything
            ordered = sorted(ids)
            for i, a in enumerate(ordered):
                for b in ordered[i + 1:]:
                    consider(a, b)
    for pid, page in pages.items():  # abbreviations
        for t in names[pid]:
            if len(t) == 1:
                for key, ids in by_edge.items():
                    if key[0] == page.type and key[1] == t[0][0]:
                        for other in ids:
                            if other != pid and pages[other].type == page.type and not (pages[other].idents and page.idents) \
                                    and any(_acronym(t[0], tok) for tok in names[other]):
                                pairs.add((min(pid, other), max(pid, other)))
    ordered_pairs = sorted(pairs, key=lambda ab: (pages[ab[0]].type, P.norm(pages[ab[0]].title), ab))
    return ordered_pairs[:limit], max(0, len(ordered_pairs) - limit)
