"""The wiki as the view sees it (PROJ-131): files below wiki/ read through the register (read-only), parsed into
entries, a tree, a search index and page views. Format: wiki/README.md (PROJ-129/130).

Nothing here writes. The URL never becomes a path: pages are looked up by their id in the parsed files, and only
paths the register listed (and that match its wiki pattern) are ever read.
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import re
import time
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import yaml

from . import fold as F

logger = logging.getLogger("alice-wiki-view")
_Loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)

# page type → folder below wiki/
TYPES = {
    "person": "persons", "organization": "organizations", "contract": "contracts", "account": "accounts",
    "security": "securities", "place": "places", "topic": "topics",
}
FOLDER_TYPE = {v: k for k, v in TYPES.items()}
STATES = ("fact", "synthesis", "interpretation", "hypothesis", "open_question", "contradiction", "outdated")
STATE_LABELS = {"Synthese": "synthesis", "Interpretation": "interpretation", "Hypothese": "hypothesis",
                "Offene Frage": "open_question", "Widerspruch": "contradiction", "Veraltet": "outdated",
                "Synthesis": "synthesis", "Hypothesis": "hypothesis", "Open question": "open_question",
                "Contradiction": "contradiction", "Outdated": "outdated"}
HIDDEN = {"wiki/SCHEMA.md", "wiki/README.md", "wiki/LINT.md"}
LINT_PATH = "wiki/LINT.md"
START_PATH = "wiki/index.md"
START_ID = "idx-start"
# the register only reads paths of this shape (alice-source-registry/app/wiki.py)
PATH = re.compile(r"^wiki/[A-Za-z0-9._ \-/]+\.md$")
PAGE_ID = re.compile(r"^p-[a-z0-9]{10}$")
SOURCE_ID = re.compile(r"^[a-z0-9]{12}$")
URL_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")

_COMMENT = re.compile(r"<!--.*?-->", re.S)
_STMT = re.compile(r"^- (?P<text>.*?)\s*<!--\s*(?P<meta>[^>]*?)\s*-->\s*$")
_LABEL = re.compile(r"^\*\*(?P<label>[^*:]{1,30}):\*\*\s*")
_PAGE_LINK = re.compile(r"\]\(page:([^)\s]*)\)")
_SRC_LINK = re.compile(r"\]\(src:([^)\s]*)\)")
_ANY_LINK = re.compile(r"\[([^\]\n]*)\]\([^)\s]*\)")
_FILENAME_ID = re.compile(r"-([a-z0-9]{10})\.md$")
_LINT_TIME = re.compile(r"^- (?:Zeitpunkt|Time): (\d{4}-\d{2}-\d{2} \d{2}:\d{2}) \(([^)]+)\)", re.M)
_DATE = re.compile(r"^[0-9]{4}(-[0-9]{2}(-[0-9]{2})?)?$")


class Unavailable(Exception):
    """The register (or its repo) cannot be reached."""


# ---------------------------------------------------------------- spelling rule (PROJ-185)
class Spell:
    """A searchable text in the two spellings of the rule (fold.py): `b` (umlauts as a/o/u) and `x` (ae/oe/ue).
    A query word is looked up in its own spellings (`F.forms`), so Müller = Mueller = Muller, Mueller <> Muller."""
    __slots__ = ("b", "x")

    def __init__(self, text: str):
        n = norm(text)
        self.b, self.x = F.base(n), F.expanded(n)

    def has(self, forms) -> bool:
        return any(f in self.b or f in self.x for f in forms)

    def eq(self, forms) -> bool:
        return any(f == self.b or f == self.x for f in forms)

    def starts(self, forms) -> bool:
        return any(self.b.startswith(f) or self.x.startswith(f) for f in forms)


def _fold_map(text: str, expand: bool) -> tuple[str, list[int]]:
    """`text` in one spelling of the rule plus, per output character, the offset of the original character."""
    out: list[str] = []
    where: list[int] = []
    for i, c in enumerate(text):
        piece = F.expanded(c) if expand else F.base(c)
        if unicodedata.combining(c):
            piece = ""
        out.append(piece)
        where.extend([i] * len(piece))
    return "".join(out), where


def locate(plain: str, term: str) -> tuple[int, int] | None:
    """Offsets (start, end) of the first place in `plain` where `term` occurs in any spelling of the rule,
    counted in the original text (so the highlight shows the original spelling)."""
    best = None
    for expand in (False, True):
        folded, where = _fold_map(plain, expand)
        for f in F.forms(norm(term)):
            pos = folded.find(f)
            if pos >= 0 and (best is None or where[pos] < best[0]):
                end = where[pos + len(f) - 1] + 1
                while end < len(plain) and unicodedata.combining(plain[end]):  # accent written as its own mark
                    end += 1
                best = (where[pos], end)
    return best


def norm(text) -> str:
    """Comparison form: NFKC, casefolded, whitespace collapsed (Latin and original scripts alike)."""
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", str(text or "")).casefold()).strip()


# ---------------------------------------------------------------- identifiers (as in PROJ-129)
def _alnum(text: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(text).upper())


def iban_valid(raw: str) -> bool:
    iban = _alnum(raw)
    if not 15 <= len(iban) <= 34 or not iban[:2].isalpha() or not iban[2:4].isdigit():
        return False
    return int("".join(str(int(c, 36)) for c in iban[4:] + iban[:4])) % 97 == 1


def _h(kind: str, value: str) -> str:
    return f"{kind}:" + hashlib.sha256(value.encode()).hexdigest()[:16]


def ident_candidates(query: str) -> set[str]:
    """What a search input could be as a stored identifier: IBAN (and the account number of a German IBAN),
    ISIN, WKN, account/depot number. Hashed kinds are only ever compared as a whole (spaces in IBANs don't matter)."""
    out: set[str] = set()
    value = _alnum(query)
    if len(value) < 4:
        return out
    if iban_valid(value):
        out.add(_h("iban", value))
        if value.startswith("DE") and len(value) == 22:
            out.add(_h("acct", value[-10:].lstrip("0")))
    if re.fullmatch(r"[A-Z]{2}[A-Z0-9]{9}[0-9]", value):
        out.add(f"isin:{value}")
    if re.fullmatch(r"[A-Z0-9]{6}", value):
        out.add(f"wkn:{value}")
    digits = re.sub(r"\D", "", query).lstrip("0")
    if len(digits) >= 4 and re.fullmatch(r"[\d ./-]+", query.strip()):
        out.add(_h("acct", digits))
        out.add(_h("depot", digits))
    return out


# ---------------------------------------------------------------- entries
@dataclass
class Entry:
    path: str
    blob: str
    id: str
    type: str  # person … topic | index
    title: str
    aliases: list[str] = field(default_factory=list)
    idents: list[str] = field(default_factory=list)
    sources: list[str] = field(default_factory=list)
    merged_ids: list[str] = field(default_factory=list)
    body: str = ""
    broken: str | None = None  # reason (invalid frontmatter)
    links: set[str] = field(default_factory=set)  # ids of pages this page links to
    _plain: str | None = None
    _nplain: str | None = None
    ntitle: str = ""
    _stitle: Spell | None = None
    _salias: list | None = None
    _splain: Spell | None = None
    naliases: list[str] = field(default_factory=list)
    nidents: set[str] = field(default_factory=set)
    plain_idents: list[str] = field(default_factory=list)  # lowercase, public kinds only (isin:/wkn:)

    @property
    def plain(self) -> str:
        if self._plain is None:
            self._plain = plain_text(self.body)
        return self._plain

    @property
    def stitle(self) -> Spell:
        if self._stitle is None:
            self._stitle = Spell(self.ntitle)
        return self._stitle

    @property
    def salias(self) -> list[Spell]:
        if self._salias is None:
            self._salias = [Spell(a) for a in self.naliases]
        return self._salias

    @property
    def splain(self) -> Spell:
        if self._splain is None:
            self._splain = Spell(self.plain)
        return self._splain

    @property
    def nplain(self) -> str:
        if self._nplain is None:
            self._nplain = norm(self.plain)
        return self._nplain


def plain_text(body: str) -> str:
    text = _COMMENT.sub(" ", body)
    text = _ANY_LINK.sub(lambda m: "" if m.group(1) == "Quelle" else m.group(1), text)
    text = re.sub(r"[*_`#>]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def split_frontmatter(text: str) -> tuple[dict, str]:
    if not text.startswith("---\n"):
        raise ValueError("Frontmatter fehlt")
    end = text.find("\n---\n", 3)
    if end < 0:
        if text.rstrip().endswith("\n---"):
            end = text.rstrip().rfind("\n---")
        else:
            raise ValueError("Frontmatter nicht abgeschlossen")
    try:
        fm = yaml.load(text[4:end + 1], Loader=_Loader)
    except yaml.YAMLError as exc:
        raise ValueError(f"Frontmatter ist kein gültiges YAML: {str(exc)[:100]}") from None
    if not isinstance(fm, dict):
        raise ValueError("Frontmatter ist kein Objekt")
    return fm, text[end + 5:]


def _strlist(value, what: str) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list) or any(not isinstance(v, (str, int, float)) for v in value):
        raise ValueError(f"{what} ist keine Liste von Texten")
    return [str(v) for v in value]


def _index_id(path: str) -> str | None:
    if path == START_PATH:
        return START_ID
    parts = path.split("/")
    if len(parts) == 3 and parts[2] == "index.md" and parts[1] in FOLDER_TYPE:
        return f"idx-{FOLDER_TYPE[parts[1]]}"
    return None


def parse_entry(path: str, blob: str, text: str) -> Entry:
    """Parse one file. A file with an unusable frontmatter becomes a `broken` entry that keeps its place
    (folder by location, id from the file name) and its text."""
    index_id = _index_id(path)
    try:
        fm, body = split_frontmatter(text)
        pid, typ, title = fm.get("id"), fm.get("type"), fm.get("title")
        if index_id:
            if typ != "index":
                raise ValueError(f"Seitentyp {typ!r} ist für eine Index-Seite ungültig")
            pid = pid if isinstance(pid, str) and URL_ID.match(pid) else index_id
        else:
            if not isinstance(pid, str) or not PAGE_ID.match(pid):
                raise ValueError("Seiten-ID fehlt oder ist ungültig")
            if typ not in TYPES:
                raise ValueError(f"Seitentyp {typ!r} ist ungültig")
        if not isinstance(title, str) or not title.strip():
            raise ValueError("Titel fehlt")
        aliases = _strlist(fm.get("aliases"), "aliases")
        idents = _strlist(fm.get("idents"), "idents")
        sources = _strlist(fm.get("sources"), "sources")
        if any(not SOURCE_ID.match(s) for s in sources):
            raise ValueError("sources ist keine Liste von Quell-IDs")
        merged = [m for m in _strlist(fm.get("merged_ids"), "merged_ids") if PAGE_ID.match(m)]
    except ValueError as exc:
        folder = path.split("/")[1] if path.count("/") >= 2 else ""
        m = _FILENAME_ID.search(path)
        pid = index_id or (f"p-{m.group(1)}" if m else "x-" + hashlib.sha1(path.encode()).hexdigest()[:10])
        stem = path.rsplit("/", 1)[-1].removesuffix(".md")
        stem = _FILENAME_ID.sub("", path.rsplit("/", 1)[-1]) if m else stem
        title = stem.replace("-", " ").strip() or stem
        e = Entry(path, blob, pid, FOLDER_TYPE.get(folder, "index" if index_id else "topic"), title, body=text,
                  broken=str(exc), ntitle=norm(title))
        e.links = {t for t in _PAGE_LINK.findall(text)}
        return e
    e = Entry(path, blob, pid, "index" if index_id else typ, title.strip(), aliases, idents, sources, merged, body)
    e.ntitle = norm(e.title)
    e.naliases = [n for n in (norm(a) for a in aliases) if n]
    e.nidents = set(idents)
    e.plain_idents = [i.lower() for i in idents if i.split(":", 1)[0] in ("isin", "wkn")]
    e.links = set(_PAGE_LINK.findall(body))
    return e


# ---------------------------------------------------------------- body → sections
def parse_state(meta: str) -> dict:
    out = {}
    for part in meta.split():
        if "=" in part:
            k, v = part.split("=", 1)
            out[k] = v
    return out


def parse_body(body: str) -> list[dict]:
    """Sections with items: {kind: statement, id, state, date, by, text} or {kind: md, text}. The machine-readable
    comment is never part of the output; a statement without a usable one counts as a fact."""
    sections: list[dict] = []
    cur: dict | None = None
    md: list[str] = []

    def flush():
        nonlocal md
        text = "\n".join(md).strip("\n")
        if text.strip() and cur is not None:
            cur["items"].append({"kind": "md", "text": text})
        md = []

    def section(name: str | None) -> dict:
        s = {"name": name, "anchor": f"sec-{len(sections)}", "items": []}
        sections.append(s)
        return s

    first_h1 = True
    for line in body.splitlines():
        if line.startswith("# ") and first_h1 and not sections:
            first_h1 = False
            continue
        if line.startswith("## "):
            flush()
            cur = section(_COMMENT.sub("", line[3:]).strip())
            continue
        if cur is None:
            if not line.strip():
                continue
            cur = section(None)
        m = _STMT.match(line)
        meta = parse_state(m.group("meta")) if m else {}
        if m and meta.get("state") in STATES:
            flush()
            text = m.group("text")
            lm = _LABEL.match(text)
            if lm and STATE_LABELS.get(lm.group("label")) == meta["state"]:
                text = text[lm.end():]
            date = meta.get("date") if _DATE.match(meta.get("date") or "") else None
            sid = meta.get("s") if re.fullmatch(r"[a-z0-9]{8}", meta.get("s") or "") else None
            by = meta.get("by") if re.fullmatch(r"[a-z0-9]{8}", meta.get("by") or "") else None
            cur["items"].append({"kind": "statement", "id": sid, "state": meta["state"], "date": date, "by": by,
                                 "text": _COMMENT.sub("", text).strip()})
        else:
            md.append(_COMMENT.sub("", line))
    flush()
    return sections


def source_ids_of(body: str) -> list[str]:
    seen: dict[str, None] = {}
    for s in _SRC_LINK.findall(body):
        if SOURCE_ID.match(s):
            seen[s] = None
    return list(seen)


# ---------------------------------------------------------------- snapshot
class Snapshot:
    def __init__(self, entries: dict[str, Entry], lint: str | None, built: float):
        self.entries = entries  # id → entry
        self.lint = lint
        self.built = built
        self.merged: dict[str, str] = {}  # merged id → remaining page id
        for e in entries.values():
            for m in e.merged_ids:
                if m not in entries:
                    self.merged[m] = e.id
        self._tree: dict | None = None
        self._backlinks: dict[str, set[str]] | None = None

    def resolve(self, pid: str) -> str | None:
        """Page id after merges, or None if there is no such page."""
        if pid in self.entries:
            return pid
        return self.merged.get(pid)

    # ---- tree
    def tree(self) -> dict:
        if self._tree is None:
            folders = {t: [] for t in TYPES}
            other = []
            for e in self.entries.values():
                if e.type == "index":
                    continue
                item = {"id": e.id, "title": e.title, "broken": bool(e.broken)}
                folders.get(e.type, other).append((e.ntitle, e.id, item))
            out = []
            for t in TYPES:
                items = [i for _, _, i in sorted(folders[t], key=lambda x: (x[0], x[1]))]
                out.append({"type": t, "index_id": f"idx-{t}", "count": len(items), "pages": items})
            self._tree = {"folders": out, "total": sum(f["count"] for f in out) + len(other),
                          "other": [i for _, _, i in sorted(other, key=lambda x: (x[0], x[1]))]}
        return self._tree

    # ---- backlinks
    def backlinks(self, pid: str) -> list[dict]:
        if self._backlinks is None:
            back: dict[str, set[str]] = {}
            for e in self.entries.values():
                if e.type == "index" or e.broken:
                    continue
                for t in e.links:
                    target = self.resolve(t)
                    if target and target != e.id:
                        back.setdefault(target, set()).add(e.id)
            self._backlinks = back
        groups: dict[str, list[dict]] = {}
        for sid in self._backlinks.get(pid, ()):
            e = self.entries[sid]
            groups.setdefault(e.type, []).append({"id": e.id, "title": e.title, "_k": e.ntitle})
        out = []
        for t in TYPES:
            if t in groups:
                items = sorted(groups[t], key=lambda x: (x["_k"], x["id"]))
                out.append({"type": t, "pages": [{"id": i["id"], "title": i["title"]} for i in items]})
        return out

    # ---- search
    def ranked(self, query: str, page_type: str | None = None) -> tuple[list[tuple[Entry, str, list[str]]], bool]:
        """All hits in display order as ([(entry, where, missing words)], partial).
        Shared by the view (PROJ-131) and the agent tool wiki_search (PROJ-132): one implementation.

        Several words: a page hits when every word occurs (any order, spread over title, alias, identifier and full
        text). Order: exact phrase in title/identifier/alias, all words in title/alias/identifier, full text.
        Only if no page has all words, partial hits (at least half of the words) follow, most words first
        (partial=True, `missing` lists the absent words). An identifier typed with spaces (IBAN) is never split."""
        q = norm(query)
        if len(q) < 2:
            return [], False
        cands = ident_candidates(query)
        entries = [e for e in self.entries.values() if e.type != "index" and not (page_type and e.type != page_type)]
        words = list(dict.fromkeys(q.split(" ")))
        if len(words) > 1 and cands and any(cands & e.nidents for e in entries):
            words = [q]
        multi = len(words) > 1
        word_cands = {w: ident_candidates(w) for w in words} if multi else {}
        # PROJ-185: every word (and the whole query) in all spellings of the rule
        qf = F.forms(q)
        wf = {w: F.forms(w) for w in words}
        hits: list[tuple[tuple, Entry, str]] = []
        partial: list[tuple[int, str, str, Entry, list[str]]] = []
        for e in entries:
            rank = None
            where = "text"
            if e.stitle.eq(qf):
                rank, where = (0, 0), "title"
            elif e.stitle.has(qf):
                rank, where = (0, 1 if e.stitle.starts(qf) else 2), "title"
            elif cands & e.nidents or (len(q) >= 4 and any(q in i for i in e.plain_idents)):
                rank, where = (1, 0), "ident"
            elif any(a.has(qf) for a in e.salias):
                rank, where = (2, 0 if any(a.eq(qf) for a in e.salias) else 1), "alias"
            if rank is None and multi:
                in_head, in_any = [], []
                for w in words:
                    head = (e.stitle.has(wf[w]) or any(a.has(wf[w]) for a in e.salias) or word_cands[w] & e.nidents
                            or (len(w) >= 4 and any(w in i for i in e.plain_idents)))
                    if head:
                        in_head.append(w)
                    if head or e.splain.has(wf[w]):
                        in_any.append(w)
                if len(in_any) == len(words):
                    rank, where = ((2, 2), "title") if len(in_head) == len(words) else ((3, 0 if e.splain.has(qf) else 1), "text")
                elif 2 * len(in_any) >= len(words) and in_any:
                    partial.append((-len(in_any), e.ntitle, e.id, e, [w for w in words if w not in in_any]))
            elif rank is None:
                if e.splain.has(qf):
                    rank, where = (3, 0), "text"
            if rank is not None:
                # AK-12: on the same rank the page that contains the typed spelling comes first
                typed = 0 if _typed(e, q, words) else 1
                hits.append(((rank, typed, e.ntitle, e.id), e, where))
        if hits:
            hits.sort(key=lambda h: h[0])
            return [(e, where, []) for _, e, where in hits], False
        partial.sort(key=lambda p: p[:3])
        return [(e, "partial", missing) for _, _, _, e, missing in partial], bool(partial)

    def search(self, query: str, limit: int) -> dict:
        q = norm(query)
        found, partial = self.ranked(query)
        return {"partial": partial,
                "results": [{"id": e.id, "type": e.type, "title": e.title, "match": where, "broken": bool(e.broken),
                             "missing": missing, "snippet": snippet(e.plain, hit_term(e, q, missing))}
                            for e, where, missing in found[:limit]]}


def _typed(e: Entry, q: str, words: list[str]) -> bool:
    """True if the page contains the query exactly as typed (case-insensitive, accents kept): whole or every word."""
    if q in e.ntitle or any(q in a for a in e.naliases) or q in e.nplain:
        return True
    return all(w in e.ntitle or any(w in a for a in e.naliases) or w in e.nplain for w in words)


def hit_term(e: Entry, q: str, missing: list[str]) -> str:
    """The text to highlight: the whole query if it occurs in the text (in any spelling), else its first word that does."""
    if e.splain.has(F.forms(q)):
        return q
    for w in q.split(" "):
        if w not in missing and e.splain.has(F.forms(w)):
            return w
    return q


def snippet(plain: str, q: str, width: int = 70) -> dict:
    """A short excerpt around the first hit (or the start of the text) with the hit's offsets. The hit may be written
    in another spelling than `q` (PROJ-185); offsets and text are the original ones."""
    found = locate(plain, q)
    if found is None:
        text = plain[:2 * width]
        return {"text": text + ("…" if len(plain) > len(text) else ""), "start": None, "end": None}
    pos, end = found
    a = max(0, pos - width)
    b = min(len(plain), end + width)
    pre = "…" if a > 0 else ""
    text = pre + plain[a:b] + ("…" if b < len(plain) else "")
    s = len(pre) + pos - a
    return {"text": text, "start": s, "end": s + (end - pos)}


# ---------------------------------------------------------------- cache
class WikiCache:
    """Files read through the register, re-read in the background and (at the latest) when older than max_age,
    so a new commit is visible within a minute. Only changed files (blob id) are read again."""

    def __init__(self, registry, max_age: float = 55):
        self.registry = registry
        self.max_age = max_age
        self.snapshot: Snapshot | None = None
        self.blobs: dict[str, str] = {}
        self.entries: dict[str, Entry] = {}  # path → entry
        self.texts: dict[str, str] = {}
        self.lock = asyncio.Lock()

    async def get(self) -> Snapshot:
        s = self.snapshot
        if s is None or time.monotonic() - s.built > self.max_age:
            await self.refresh()
            s = self.snapshot
        return s

    async def refresh(self) -> None:
        async with self.lock:
            s = self.snapshot
            if s is not None and time.monotonic() - s.built < min(self.max_age, 1.0):
                return  # a request that queued behind another refresh
            tree = (await self.registry.tree())["files"]
            tree = {p: b for p, b in tree.items() if PATH.match(p) and ".." not in p.split("/")}
            changed = [p for p, b in tree.items() if self.blobs.get(p) != b]
            gone = [p for p in self.blobs if p not in tree]
            texts = await self.registry.read_files(changed) if changed else {}
            await asyncio.to_thread(self._apply, tree, changed, gone, texts)

    def _apply(self, tree: dict, changed: list[str], gone: list[str], texts: dict) -> None:
        for p in gone:
            self.entries.pop(p, None)
            self.texts.pop(p, None)
            self.blobs.pop(p, None)
        for p in changed:
            self.entries.pop(p, None)
            self.texts.pop(p, None)
            text = texts.get(p)
            if text is None:
                self.blobs.pop(p, None)
                continue
            self.blobs[p] = tree[p]
            if p == LINT_PATH:
                self.texts[p] = text
            elif p in HIDDEN:
                continue
            else:
                self.entries[p] = parse_entry(p, tree[p], text)
        by_id: dict[str, Entry] = {}
        for p in sorted(self.entries):
            e = self.entries[p]
            if e.id in by_id:
                logger.warning("Wiki page id %s exists twice (%s, %s)", e.id, by_id[e.id].path, p)
                continue
            by_id[e.id] = e
        self.snapshot = Snapshot(by_id, self.texts.get(LINT_PATH), time.monotonic())


# ---------------------------------------------------------------- views
def lint_info(text: str | None, stale_hours: float, now: datetime | None = None) -> dict:
    if text is None:
        return {"exists": False, "run_at": None, "stale": False}
    m = _LINT_TIME.search(text)
    run_at = None
    stale = False
    if m:
        try:
            try:
                zone = ZoneInfo(m.group(2))
            except Exception:
                zone = timezone.utc
            dt = datetime.strptime(m.group(1), "%Y-%m-%d %H:%M").replace(tzinfo=zone)
            run_at = dt.isoformat()
            stale = (now or datetime.now(timezone.utc)) - dt > timedelta(hours=stale_hours)
        except ValueError:
            pass
    return {"exists": True, "run_at": run_at, "stale": stale}


def targets_of(body: str) -> list[str]:
    seen: dict[str, None] = {}
    for t in _PAGE_LINK.findall(body):
        seen[t] = None
    return list(seen)


def link_table(snap: Snapshot, body: str) -> dict:
    """page link target → {exists, target (after merges), title}: broken links are shown as plain text."""
    out = {}
    for t in targets_of(body):
        target = snap.resolve(t) if URL_ID.match(t) else None
        if target is None and t.startswith("idx-"):  # synthesized index pages exist even without a file
            target = t if t == START_ID or t[4:] in TYPES else None
        out[t] = {"exists": target is not None, "target": target,
                  "title": snap.entries[target].title if target in snap.entries else None}
    return out


LABELS = {"person": "Personen", "organization": "Organisationen", "contract": "Verträge",
          "account": "Konten und Depots", "security": "Wertpapiere", "place": "Orte", "topic": "Themen"}


def synthesized_index(snap: Snapshot, pid: str) -> dict | None:
    """The start page or a folder index when its file is missing: built from the pages themselves."""
    tree = snap.tree()
    if pid == START_ID:
        lines = [f"- [{LABELS[f['type']]}](page:{f['index_id']})" for f in tree["folders"]]
        return {"title": "Wiki", "type": "index", "lines": lines, "start": True}
    if pid.startswith("idx-") and pid[4:] in TYPES:
        f = next(f for f in tree["folders"] if f["type"] == pid[4:])
        return {"title": LABELS[f["type"]], "type": "index",
                "lines": [f"- [{p['title']}](page:{p['id']})" for p in f["pages"]], "start": False}
    return None
