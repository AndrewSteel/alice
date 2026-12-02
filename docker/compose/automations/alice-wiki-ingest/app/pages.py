"""Page model of the wiki: parse, render and change pages (format: templates/README.md).

The LLM never writes page files. It returns operations (add / mark / remove / cite) that this module checks
against the rules of the spec and applies to the parsed pages, so the rules (source links only on allowed
sources, nothing of other sources removed, no broken page links, nothing lost on big pages) hold regardless
of the content of SCHEMA.md or the quality of the answer.
"""
from __future__ import annotations

import hashlib
import re
import secrets
import unicodedata
from dataclasses import dataclass, field

import yaml

SCHEMA_VERSION = 1
ALNUM = "abcdefghijklmnopqrstuvwxyz0123456789"
PAGE_ID = re.compile(r"^p-[a-z0-9]{10}$")
SOURCE_ID = re.compile(r"^[a-z0-9]{12}$")
STMT_ID = re.compile(r"^[a-z0-9]{8}$")

# type → (folder, German label of the folder index)
TYPES = {
    "person": "persons",
    "organization": "organizations",
    "contract": "contracts",
    "account": "accounts",
    "security": "securities",
    "place": "places",
    "topic": "topics",
}
INDEX_TITLES = {
    "de": {"person": "Personen", "organization": "Organisationen", "contract": "Verträge",
           "account": "Konten und Depots", "security": "Wertpapiere", "place": "Orte", "topic": "Themen",
           "start": "Wiki"},
    "en": {"person": "People", "organization": "Organizations", "contract": "Contracts",
           "account": "Accounts and depots", "security": "Securities", "place": "Places", "topic": "Topics",
           "start": "Wiki"},
}
STATES = ["fact", "synthesis", "interpretation", "hypothesis", "open_question", "contradiction", "outdated"]
STATE_LABEL = {"synthesis": "Synthese", "interpretation": "Interpretation", "hypothesis": "Hypothese",
               "open_question": "Offene Frage", "contradiction": "Widerspruch", "outdated": "Veraltet"}
LABEL_STATE = {v: k for k, v in STATE_LABEL.items()}
FOREIGN_STATES = {"contradiction", "outdated"}  # the only marks allowed on statements of other sources

MAX_TEXT = 1200
MAX_SECTION = 80
MAX_TITLE = 200
MAX_ALIASES = 30

_STMT = re.compile(
    r"^- (?:\*\*(?P<label>[^*:]+):\*\* )?(?P<text>.*?)(?P<links>(?: \[Quelle\]\(src:[a-z0-9]{12}\))*)"
    r" <!-- s=(?P<id>[a-z0-9]{8}) state=(?P<state>[a-z_]+)(?: date=(?P<date>[0-9-]{4,10}))?"
    r"(?: by=(?P<by>[a-z0-9]{8}))? -->$")
_SRC_LINK = re.compile(r"\[Quelle\]\(src:([a-z0-9]{12})\)")
_LINK = re.compile(r"\[([^\]\n]*)\]\(([a-z]+):([^)\s]*)\)")
_DATE = re.compile(r"^[0-9]{4}(-[0-9]{2}(-[0-9]{2})?)?$")


class PageInvalid(Exception):
    """A page file cannot be read (invalid frontmatter, e.g. after a hand edit)."""


class Rejected(Exception):
    """The LLM answer violates a rule (AK-17, AK-61): nothing is written, the stage fails with this message."""


def new_id(prefix: str = "", length: int = 8) -> str:
    return prefix + "".join(secrets.choice(ALNUM) for _ in range(length))


def new_page_id() -> str:
    return new_id("p-", 10)


def norm(text: str) -> str:
    """Comparison form of a name: NFKC, casefolded, whitespace collapsed, punctuation at the ends dropped."""
    text = unicodedata.normalize("NFKC", text or "").casefold()
    text = re.sub(r"\s+", " ", text).strip(" \t.,;:-–—'\"()[]")
    return text


def slug(title: str, limit: int = 50) -> str:
    text = unicodedata.normalize("NFKD", title or "").encode("ascii", "ignore").decode()
    text = text.replace("ß", "ss")
    text = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:limit].strip("-")
    return text or "seite"


def one_line(text: str) -> str:
    text = re.sub(r"<!--|-->", " ", str(text))
    return re.sub(r"\s+", " ", text).strip()


# ---------------------------------------------------------------- identifiers, masking, Latin titles
IBAN_RE = re.compile(r"\b[A-Za-z]{2}\d{2}(?: ?[A-Za-z0-9]{4}){2,7}(?: ?[A-Za-z0-9]{1,3})?\b")
ISIN_RE = re.compile(r"\b[A-Z]{2}[A-Z0-9]{9}[0-9]\b")
WKN_RE = re.compile(r"\bWKN\b[:\s#]*([A-Z0-9]{6})\b", re.I)
LABELED_NUMBER = re.compile(
    r"(?P<label>(?P<kind>depot|konto|account)\w*(?:[\s-]*(?:nr|no|number)\b\.?)?[\s:#]*)(?P<num>\d[\d ./-]{3,24}\d)", re.I)
LONG_NUMBER = re.compile(r"\b\d{8,}\b")


def _alnum(text: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(text).upper())


def iban_valid(raw: str) -> bool:
    iban = _alnum(raw)
    if not 15 <= len(iban) <= 34 or not iban[:2].isalpha() or not iban[2:4].isdigit():
        return False
    num = "".join(str(int(c, 36)) for c in iban[4:] + iban[:4])
    return int(num) % 97 == 1


def to_ident(kind: str, raw: str) -> list[str]:
    """Normalized identifiers of one raw value. IBAN, account and depot numbers are stored hashed (the page
    must not carry them in clear text), ISIN and WKN are public and stored normalized."""
    def h(k, v):
        return f"{k}:" + hashlib.sha256(v.encode()).hexdigest()[:16]
    value = _alnum(raw)
    if kind == "iban" and iban_valid(value):
        out = [h("iban", value)]
        if value.startswith("DE") and len(value) == 22:  # the account number of a German IBAN is its last 10 digits
            out.append(h("acct", value[-10:].lstrip("0")))
        return out
    if kind in ("depot", "account", "acct"):
        digits = re.sub(r"\D", "", str(raw)).lstrip("0")
        return [h("depot" if kind == "depot" else "acct", digits)] if len(digits) >= 4 else []
    if kind == "isin" and ISIN_RE.fullmatch(value):
        return [f"isin:{value}"]
    if kind == "wkn" and re.fullmatch(r"[A-Z0-9]{6}", value):
        return [f"wkn:{value}"]
    return []


def scan_identifiers(text: str) -> list[tuple[str, str]]:
    """(kind, raw value) of every identifier found in a text."""
    text = str(text or "")
    out = [("iban", m.group(0)) for m in IBAN_RE.finditer(text) if iban_valid(m.group(0))]
    out += [("isin", m.group(0)) for m in ISIN_RE.finditer(text)]
    out += [("wkn", m.group(1)) for m in WKN_RE.finditer(text)]
    for m in LABELED_NUMBER.finditer(text):
        out.append(("depot" if m["kind"].lower() == "depot" else "account", m["num"]))
    return out


def extract_idents(text: str) -> set[str]:
    return {i for kind, raw in scan_identifiers(text) for i in to_ident(kind, raw)}


def classify_identifier(kind, raw) -> tuple[str, str] | None:
    """An identifier named by the LLM: (kind, value) or None if it cannot be classified."""
    raw = str(raw or "").strip()
    kind = str(kind or "").strip().lower()
    if kind in ("iban", "isin", "wkn", "depot", "account", "acct"):
        return kind, raw
    if iban_valid(raw):
        return "iban", raw
    if ISIN_RE.fullmatch(_alnum(raw)):
        return "isin", raw
    return None


def mask_numbers(text: str, strict: bool = False) -> str:
    """Account numbers are only written shortened (last 4 digits): IBAN, numbers after Konto/Depot/account.
    `strict` (account pages) also shortens any run of 8 or more digits. The service enforces this regardless
    of SCHEMA.md; the page is still found again through its hashed identifiers."""
    def iban(m):
        return "…" + _alnum(m.group(0))[-4:] if iban_valid(m.group(0)) else m.group(0)

    def labeled(m):
        digits = re.sub(r"\D", "", m["num"])
        return m["label"] + "…" + digits[-4:]
    text = IBAN_RE.sub(iban, str(text))
    text = LABELED_NUMBER.sub(labeled, text)
    if strict:
        text = LONG_NUMBER.sub(lambda m: "…" + m.group(0)[-4:], text)
    return text


def has_latin(text: str) -> bool:
    return any(c.isalpha() and unicodedata.name(c, "").startswith("LATIN") for c in text)


def latin_title(title: str, aliases: list[str]) -> tuple[str, list[str]]:
    """The title is written in Latin script (spec: language). A title without Latin letters is replaced by the
    first alias that has some (the old title becomes an alias); without such an alias the answer is rejected."""
    if has_latin(title):
        return title, aliases
    for a in aliases:
        if has_latin(a):
            return a, [title, *[x for x in aliases if x != a]]
    raise Rejected(f"Seitentitel „{title[:60]}“ hat keine lateinischen Buchstaben und kein Alias in lateinischer Schrift")


def add_idents(page: "Page", idents) -> int:
    new = [i for i in sorted(set(idents)) if i not in page.idents]
    page.idents.extend(new)
    return len(new)


@dataclass
class Statement:
    id: str
    text: str
    sources: list[str]
    state: str = "fact"
    date: str | None = None
    by: str | None = None

    def render(self) -> str:
        label = f"**{STATE_LABEL[self.state]}:** " if self.state in STATE_LABEL else ""
        links = "".join(f" [Quelle](src:{s})" for s in sorted(self.sources))
        meta = f"s={self.id} state={self.state}"
        if self.date:
            meta += f" date={self.date}"
        if self.by:
            meta += f" by={self.by}"
        return f"- {label}{self.text}{links} <!-- {meta} -->"


@dataclass
class Section:
    name: str
    items: list = field(default_factory=list)  # Statement or str (free text lines kept as they are)


@dataclass
class Page:
    id: str
    type: str
    title: str
    aliases: list[str] = field(default_factory=list)
    sections: list[Section] = field(default_factory=list)
    path: str = ""
    blob: str = ""
    extra: dict = field(default_factory=dict)  # unknown frontmatter keys survive
    idents: list[str] = field(default_factory=list)  # normalized identifiers (see `to_ident`), never in clear text
    declared: list[str] | None = None  # `sources` as written in the file (the lint compares it with the links)

    def statements(self):
        for sec in self.sections:
            for it in sec.items:
                if isinstance(it, Statement):
                    yield it

    @property
    def sources(self) -> list[str]:
        return sorted({s for st in self.statements() for s in st.sources})

    def stmt(self, sid: str) -> Statement | None:
        return next((s for s in self.statements() if s.id == sid), None)

    def names(self) -> list[str]:
        return [self.title, *self.aliases]

    def copy(self) -> "Page":
        sections = [Section(s.name, [Statement(i.id, i.text, list(i.sources), i.state, i.date, i.by)
                                     if isinstance(i, Statement) else i for i in s.items]) for s in self.sections]
        return Page(self.id, self.type, self.title, list(self.aliases), sections, self.path, self.blob,
                    dict(self.extra), list(self.idents), self.declared)

    def render(self) -> str:
        fm = {"type": self.type, "id": self.id, "title": self.title, "aliases": self.aliases}
        if self.idents:
            fm["idents"] = sorted(self.idents)
        fm.update({"sources": self.sources, **self.extra, "schema": SCHEMA_VERSION})
        head = yaml.safe_dump(fm, allow_unicode=True, sort_keys=False, default_flow_style=False, width=10_000)
        out = [f"---\n{head}---\n", f"# {self.title}\n"]
        for sec in self.sections:
            if not sec.items:
                continue
            out.append(f"\n## {sec.name}\n")
            for it in sec.items:
                out.append(it.render() if isinstance(it, Statement) else it)
        return "\n".join(out).rstrip("\n") + "\n"

    def section(self, name: str) -> Section:
        for sec in self.sections:
            if norm(sec.name) == norm(name):
                return sec
        sec = Section(name)
        self.sections.append(sec)
        return sec


def split_frontmatter(text: str) -> tuple[dict, str]:
    if not text.startswith("---\n"):
        raise PageInvalid("Frontmatter fehlt")
    end = text.find("\n---\n", 3)
    if end < 0:
        if text.rstrip().endswith("\n---"):
            end = text.rstrip().rfind("\n---")
        else:
            raise PageInvalid("Frontmatter nicht abgeschlossen")
    try:
        fm = yaml.safe_load(text[4:end + 1])
    except yaml.YAMLError as exc:
        raise PageInvalid(f"Frontmatter ist kein gültiges YAML: {str(exc)[:100]}") from None
    if not isinstance(fm, dict):
        raise PageInvalid("Frontmatter ist kein Objekt")
    return fm, text[end + 5:]


def parse(text: str, path: str = "") -> Page:
    """Parse a page file. Raises PageInvalid if the frontmatter is unusable."""
    fm, body = split_frontmatter(text)
    pid, typ, title = fm.get("id"), fm.get("type"), fm.get("title")
    if not isinstance(pid, str) or not PAGE_ID.match(pid):
        raise PageInvalid("Seiten-ID fehlt oder ist ungültig")
    if typ not in TYPES:
        raise PageInvalid(f"Seitentyp {typ!r} ist ungültig")
    if not isinstance(title, str) or not title.strip():
        raise PageInvalid("Titel fehlt")
    aliases = fm.get("aliases") or []
    if not isinstance(aliases, list) or any(not isinstance(a, (str, int, float)) for a in aliases):
        raise PageInvalid("aliases ist keine Liste von Texten")
    sources = fm.get("sources") or []
    if not isinstance(sources, list) or any(not isinstance(s, str) or not SOURCE_ID.match(s) for s in sources):
        raise PageInvalid("sources ist keine Liste von Quell-IDs")
    extra = {k: v for k, v in fm.items() if k not in ("type", "id", "title", "aliases", "sources", "schema", "idents")}
    idents = fm.get("idents") or []
    if not isinstance(idents, list):
        raise PageInvalid("idents ist keine Liste von Texten")
    page = Page(pid, typ, title.strip(), [str(a) for a in aliases], [], path, "", extra,
                [str(i) for i in idents if isinstance(i, (str, int))], declared=sorted(set(sources)))
    section = None
    for line in body.splitlines():
        if line.startswith("# ") and section is None and not page.sections:
            continue
        if line.startswith("## "):
            section = Section(line[3:].strip())
            page.sections.append(section)
            continue
        if not line.strip():
            continue
        if section is None:
            section = Section("Allgemein")
            page.sections.append(section)
        m = _STMT.match(line)
        if m and m["state"] in STATES:
            links = _SRC_LINK.findall(m["links"])
            section.items.append(Statement(m["id"], m["text"], links, m["state"], m["date"], m["by"]))
        else:
            section.items.append(line.rstrip())
    return page


def file_path(page: Page) -> str:
    return f"wiki/{TYPES[page.type]}/{slug(page.title)}-{page.id[2:]}.md"


def render_index(kind: str, pages: list[Page], language: str) -> tuple[str, str]:
    """(path, text) of the folder index of a page type or ('wiki/index.md', start page) for kind 'start'."""
    titles = INDEX_TITLES.get(language, INDEX_TITLES["en"])
    if kind == "start":
        lines = [f"- [{titles[t]}](page:idx-{t})" for t in TYPES]
        pid, path, title = "idx-start", "wiki/index.md", titles["start"]
    else:
        lines = [f"- [{p.title}](page:{p.id})" for p in sorted(pages, key=lambda p: (norm(p.title), p.id))
                 if p.type == kind]
        pid, path, title = f"idx-{kind}", f"wiki/{TYPES[kind]}/index.md", titles[kind]
    fm = yaml.safe_dump({"type": "index", "id": pid, "title": title, "schema": SCHEMA_VERSION},
                        allow_unicode=True, sort_keys=False)
    body = "\n".join(lines)
    return path, f"---\n{fm}---\n# {title}\n\n{body}\n" if body else f"---\n{fm}---\n# {title}\n"


# ---------------------------------------------------------------- operations
@dataclass
class Context:
    """What one ingest may do."""
    source_id: str
    parents: list[str] = field(default_factory=list)
    strict: bool = True  # False when replaying onto fresh pages: statements gone meanwhile are skipped

    @property
    def allowed(self) -> set[str]:
        return {self.source_id, *self.parents}


def strip_source(pages: dict[str, Page], source_id: str) -> list[str]:
    """Remove every contribution of a source: its links, and statements without any remaining source
    (AK-28, AK-29). Returns the ids of the changed pages."""
    changed = []
    for page in pages.values():
        hit = False
        for sec in page.sections:
            keep = []
            for it in sec.items:
                if isinstance(it, Statement) and source_id in it.sources:
                    hit = True
                    it.sources = [s for s in it.sources if s != source_id]
                    if not it.sources:
                        continue
                keep.append(it)
            sec.items = keep
        if hit:
            gone = {s for s in _ids(page)}
            for st in page.statements():
                if st.by and st.by not in gone:
                    st.by = None
            changed.append(page.id)
    return changed


def _ids(page: Page) -> set[str]:
    return {s.id for s in page.statements()}


def clean_text(text, known_pages: set[str], local_refs: dict[str, str], strict_mask: bool = False) -> str:
    """Statement text: one line; links to pages that exist (or are created in this ingest) stay, all other
    links are written as plain text (AK-18); source links come only from the `sources` list."""
    def link(m):
        label, scheme, target = m.group(1), m.group(2), m.group(3)
        if scheme == "page":
            target = local_refs.get(target, target)
            if target in known_pages:
                return f"[{label}](page:{target})"
        elif scheme in ("http", "https", "mailto"):
            return m.group(0)
        return label
    return mask_numbers(_LINK.sub(link, one_line(text)), strict_mask)


def _check_date(value) -> str | None:
    if value in (None, ""):
        return None
    value = str(value).strip()
    if not _DATE.match(value):
        raise Rejected(f"Ungültiges Datum {value!r} (erwartet JJJJ, JJJJ-MM oder JJJJ-MM-TT)")
    return value


def apply_page_ops(page: Page, ops: list[dict], ctx: Context, known_pages: set[str],
                   local_refs: dict[str, str]) -> int:
    """Apply the operations of one page. Returns the number of changes. Rules:
    - add: at least one source link; only the processed source, its parent mails, or sources already on
      this page (AK-17, AK-60); state one of the seven (AK-58)
    - mark: other sources' statements may only become contradiction or outdated (AK-59, AK-61)
    - remove: only contributions of the processed source (AK-61); with other sources left only the link goes
    - cite: add the processed source to an existing statement"""
    changes = 0
    refs: dict[str, str] = {}
    allowed_here = ctx.allowed | set(page.sources)
    pending: dict[str, str] = {}  # ref of an 'add' of this page → its statement id (also for marks written before it)
    for op in ops:
        if isinstance(op, dict) and op.get("op") == "add" and op.get("ref"):
            if not (op.get("id") and STMT_ID.match(str(op["id"]))):
                op["id"] = new_id()
            pending[str(op["ref"])] = str(op["id"])
    for n, op in enumerate(ops, 1):
        if not isinstance(op, dict):
            raise Rejected(f"Operation {n} ist kein Objekt")
        kind = op.get("op")
        if kind == "add":
            text = clean_text(op.get("text") or "", known_pages, local_refs, page.type == "account")
            if not text:
                raise Rejected(f"Aussage {n} ohne Text")
            if len(text) > MAX_TEXT:
                raise Rejected(f"Aussage {n} ist zu lang ({len(text)} Zeichen)")
            state = op.get("state") or "fact"
            if state not in STATES:
                raise Rejected(f"Aussage {n}: unbekannter Zustand {state!r}")
            sources = op.get("sources")
            if not isinstance(sources, list) or not sources or any(not isinstance(s, str) for s in sources):
                raise Rejected(f"Aussage ohne Quellenlink: „{text[:80]}“")
            bad = sorted({s for s in sources if s not in allowed_here})
            if bad:
                raise Rejected(f"Aussage „{text[:80]}“ verlinkt eine nicht erlaubte Quelle: {', '.join(bad)}")
            section = one_line(op.get("section") or "") or "Allgemein"
            if len(section) > MAX_SECTION:
                raise Rejected(f"Abschnittsname zu lang: {section[:40]}…")
            stmt = Statement(new_id(), text, sorted(set(sources)), state, _check_date(op.get("date")))
            if op.get("id") and STMT_ID.match(str(op["id"])):  # replay keeps the id chosen at the first check
                stmt.id = str(op["id"])
            if any(s.id == stmt.id for s in page.statements()):
                continue  # replayed twice
            page.section(section).items.append(stmt)
            op["id"] = stmt.id  # remembered for the replay
            if op.get("ref"):
                refs[str(op["ref"])] = stmt.id
            changes += 1
        elif kind in ("mark", "remove", "cite"):
            sid = str(op.get("statement") or "")
            stmt = page.stmt(sid)
            if stmt is None:
                if ctx.strict:
                    raise Rejected(f"Operation {kind}: Aussage {sid or '?'} gibt es auf der Seite „{page.title}“ nicht")
                continue
            if kind == "cite":
                if ctx.source_id not in stmt.sources:
                    stmt.sources = sorted({*stmt.sources, ctx.source_id})
                    changes += 1
            elif kind == "remove":
                if ctx.source_id not in stmt.sources:
                    raise Rejected(f"Aussage {sid} auf „{page.title}“ stammt nicht aus der verarbeiteten Quelle "
                                   "und darf nicht entfernt werden")
                if len(stmt.sources) > 1:
                    stmt.sources = [s for s in stmt.sources if s != ctx.source_id]
                else:
                    for sec in page.sections:
                        sec.items = [i for i in sec.items if i is not stmt]
                changes += 1
            else:
                state = op.get("state")
                if state not in STATES:
                    raise Rejected(f"Operation mark: unbekannter Zustand {state!r}")
                own = stmt.sources == [ctx.source_id]
                if not own and state not in FOREIGN_STATES and stmt.state != state:
                    raise Rejected(f"Aussage {sid} auf „{page.title}“ stammt von anderen Quellen: erlaubt ist nur "
                                   "die Markierung als Widerspruch oder Veraltet")
                stmt.state = state
                by = op.get("by")
                if by:
                    by_id = pending.get(str(by), str(by))
                    if by_id == sid:
                        raise Rejected(f"Aussage {sid} auf „{page.title}“ verweist mit by auf sich selbst; "
                                       "by muss auf die neuere Aussage zeigen, die sie ablöst")
                    stmt.by = by_id if (page.stmt(by_id) or by_id in pending.values()) else None
                changes += 1
        else:
            raise Rejected(f"Unbekannte Operation {kind!r}")
    return changes
