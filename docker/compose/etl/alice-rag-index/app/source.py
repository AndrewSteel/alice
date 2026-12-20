"""Source markdown → chunks with metadata (PROJ-127). Pure functions, no I/O.

The register hands over the frontmatter and the content part without the generated `# title` heading.
Removed from the content part: links to the original (`- Original: …`), the section „Anhänge“ of mails,
the placeholder of documents without extracted text. Images: the description and, separately, the
transcription „Text im Bild“. Metadata come 1:1 from the frontmatter; an invalid value stays empty and
is reported (field, value), nothing is guessed (AK-24).
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timezone

from .chunking import chunk_text, clean

KINDS = ("document", "email", "image")
HEAD, TEXT = "head", "text"
DESCRIPTION, TEXT_IN_IMAGE = "Beschreibung", "Text im Bild"
TYPE_LABELS = {"Invoice": "Rechnung", "BankStatement": "Kontoauszug", "SecuritySettlement": "Wertpapierabrechnung",
               "Contract": "Vertrag", "Document": "Dokument"}
NO_TEXT = "Kein Text extrahiert."
_ORIGINAL = re.compile(r"^- Original: .*$\n?", re.MULTILINE)
_ATTACHMENTS = "## Anhänge"
_TEXT_IN_IMAGE = re.compile(r"^## Text im Bild[ \t]*$", re.MULTILINE)
_FENCE = re.compile(r"^(`{3,})[^\n`]*\n(.*?)\n?\1[ \t]*$", re.DOTALL | re.MULTILINE)
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


@dataclass
class Settings:
    size: int = 500
    overlap: int = 50
    min_len: int = 80
    metadata_max: int = 2000


@dataclass
class Chunk:
    index: int
    kind: str                  # head / text
    text: str
    page_type: str | None = None
    page: str | None = None
    page_number: int | None = None
    section: str | None = None  # images only


@dataclass
class Built:
    kind: str
    chunks: list[Chunk]
    metadata: dict             # same for all chunks of the source
    problems: list[str] = field(default_factory=list)  # invalid metadata: "field = value (reason)"

    @property
    def generation(self) -> str:
        """Checksum of the indexed state: same markdown → same chunk ids (no duplicates, AK-30)."""
        data = json.dumps([self.metadata, [c.__dict__ for c in self.chunks]], sort_keys=True, ensure_ascii=False,
                          default=str)
        return hashlib.sha256(data.encode()).hexdigest()[:16]


# ---------------------------------------------------------------- values
class _Meta:
    def __init__(self, max_len: int):
        self.max_len = max_len
        self.problems: list[str] = []

    def bad(self, name: str, value, reason: str) -> None:
        shown = repr(value)
        self.problems.append(f"{name} = {shown[:200] + '…' if len(shown) > 200 else shown} ({reason})")

    def text(self, name: str, value) -> str | None:
        if value is None:
            return None
        if isinstance(value, bool) or not isinstance(value, (str, int, float)):
            self.bad(name, value, "kein Text")
            return None
        value = clean(str(value)).strip()
        return value[:self.max_len] if value else None  # very long values are shortened (EC-8)

    def texts(self, name: str, value) -> list[str] | None:
        if value is None:
            return None
        if not isinstance(value, list):
            self.bad(name, value, "keine Liste")
            return None
        out = [self.text(f"{name}[{i}]", v) for i, v in enumerate(value)]
        return [v for v in out if v]

    def number(self, name: str, value) -> float | None:
        if value is None:
            return None
        if isinstance(value, bool) or not isinstance(value, (int, float, str)):
            self.bad(name, value, "keine Zahl")
            return None
        try:
            return float(value)
        except ValueError:
            self.bad(name, value, "keine Zahl")
            return None

    def boolean(self, name: str, value) -> bool | None:
        if value is None or isinstance(value, bool):
            return value
        self.bad(name, value, "kein Wahrheitswert")
        return None

    def day(self, name: str, value) -> str | None:
        """YYYY-MM-DD → RFC 3339 at midnight UTC (filter by range, sort)."""
        if value is None:
            return None
        if isinstance(value, date) and not isinstance(value, datetime):
            value = value.isoformat()
        if isinstance(value, str) and _DATE.match(value.strip()):
            try:
                return date.fromisoformat(value.strip()).isoformat() + "T00:00:00Z"
            except ValueError:
                pass
        self.bad(name, value, "kein gültiges Datum, erwartet JJJJ-MM-TT")
        return None

    def moment(self, name: str, value) -> str | None:
        """ISO time → RFC 3339. Without offset (camera clock) the wall clock time is kept as UTC."""
        if value is None:
            return None
        if isinstance(value, datetime):
            dt = value
        elif isinstance(value, date):
            dt = datetime(value.year, value.month, value.day)
        elif isinstance(value, str) and value.strip():
            try:
                dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
            except ValueError:
                self.bad(name, value, "kein gültiger Zeitpunkt")
                return None
        else:
            self.bad(name, value, "kein gültiger Zeitpunkt")
            return None
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.isoformat()

    def block(self, name: str, value) -> dict:
        if value is None:
            return {}
        if not isinstance(value, dict):
            self.bad(name, value, "kein Block (Schlüssel: Wert)")
            return {}
        return value


def _person(m: _Meta, name: str, value) -> tuple[str | None, str | None]:
    if value is None:
        return None, None
    if isinstance(value, str):
        return None, m.text(name, value)
    if not isinstance(value, dict):
        m.bad(name, value, "keine Person (name, address)")
        return None, None
    return m.text(f"{name}.name", value.get("name")), m.text(f"{name}.address", value.get("address"))


def _people(m: _Meta, name: str, value) -> tuple[list[str] | None, list[str] | None]:
    if value is None:
        return None, None
    if isinstance(value, dict):
        value = [value]
    if not isinstance(value, list):
        m.bad(name, value, "keine Liste von Personen")
        return None, None
    names, addresses = [], []
    for i, p in enumerate(value):
        n, a = _person(m, f"{name}[{i}]", p)
        if n:
            names.append(n)
        if a:
            addresses.append(a)
    return names, addresses


# ---------------------------------------------------------------- content part
def strip_links(content: str) -> str:
    return _ORIGINAL.sub("", content or "")


def mail_text(content: str) -> str:
    """Mail text incl. quoted history, without the section „Anhänge“ (always the last part)."""
    text = (content or "").replace("\r\n", "\n")
    if text.startswith(_ATTACHMENTS + "\n") or text.strip() == _ATTACHMENTS:
        return ""
    marker = "\n" + _ATTACHMENTS + "\n"
    if marker in text + "\n":
        text = (text + "\n").split(marker, 1)[0]
    return strip_links(text)


def image_sections(content: str) -> list[tuple[str, str]]:
    """[(Beschreibung, text), (Text im Bild, transcription)] — the transcription without its code fence."""
    content = strip_links(content)
    m = _TEXT_IN_IMAGE.search(content)
    if not m:
        return [(DESCRIPTION, content)]
    desc, rest = content[:m.start()], content[m.end():]
    fence = _FENCE.search(rest)
    tib = fence.group(2) if fence else rest
    return [(DESCRIPTION, desc), (TEXT_IN_IMAGE, tib)]


# ---------------------------------------------------------------- whole source
def _head(lines: list[tuple[str, str | None]]) -> str:
    out = []
    for label, value in lines:
        if value:
            out.append(f"{label}: {value}" if label else value)
    return "\n".join(out)


def build(kind: str, fm: dict, content: str, s: Settings, fallback_title: str | None = None) -> Built:
    m = _Meta(s.metadata_max)
    full = _Meta(10 ** 9).text  # head chunk values are never shortened (EC-8); problems reported by `m`
    title = m.text("title", fm.get("title")) or (fallback_title or "").strip() or None
    head_title = full("title", fm.get("title")) or title
    summary = full("summary", fm.get("summary"))
    meta: dict = {"title": title, "language": m.text("language", fm.get("language")),
                  "parents": m.texts("parents", fm.get("parents")) or []}
    sections: list[tuple[str | None, str]] = []

    if kind == "document":
        fields = m.block("fields", fm.get("fields"))
        classification = m.block("classification", fm.get("classification"))
        doc_type = m.text("type", fm.get("type"))
        meta.update(doc_type=doc_type,
                    document_date=m.day("fields.document_date", fields.get("document_date")),
                    sender=m.text("fields.sender", fields.get("sender")),
                    recipient=m.text("fields.recipient", fields.get("recipient")),
                    tags=m.texts("fields.tags", fields.get("tags")),
                    classification_uncertain=m.boolean("classification.uncertain", classification.get("uncertain")))
        label = f"{TYPE_LABELS[doc_type]} ({doc_type})" if doc_type in TYPE_LABELS else doc_type
        head = _head([(None, head_title), (None, summary), ("Typ", label),
                      ("Absender", full("", fields.get("sender"))), ("Empfänger", full("", fields.get("recipient")))])
        extraction = fm.get("extraction") if isinstance(fm.get("extraction"), dict) else {}
        text = strip_links(content)
        if extraction.get("empty") or text.strip() == NO_TEXT:
            text = ""  # document without text: only the head chunk (AK-15)
        sections.append((None, text))
    elif kind == "email":
        from_name, from_address = _person(m, "from", fm.get("from"))
        to_names, to_addresses = _people(m, "to", fm.get("to"))
        cc_names, cc_addresses = _people(m, "cc", fm.get("cc"))
        attachments = fm.get("attachments")
        meta.update(from_name=from_name, from_address=from_address, to_names=to_names, to_addresses=to_addresses,
                    cc_names=cc_names, cc_addresses=cc_addresses, date=m.moment("date", fm.get("date")),
                    category=m.text("category", fm.get("category")),
                    has_attachments=bool(attachments) if isinstance(attachments, list) else False,
                    message_id=m.text("message_id", fm.get("message_id")),
                    in_reply_to=m.text("in_reply_to", fm.get("in_reply_to")))
        head = _head([(None, head_title), (None, summary), ("Von", from_name or from_address),
                      ("Kategorie", meta["category"])])
        sections.append((None, mail_text(content)))
    elif kind == "image":
        loc = m.block("location", fm.get("location"))
        cam = m.block("camera", fm.get("camera"))
        gps = m.block("gps", fm.get("gps"))
        meta.update(taken=m.moment("taken", fm.get("taken")), city=m.text("location.city", loc.get("city")),
                    district=m.text("location.district", loc.get("district")),
                    country=m.text("location.country", loc.get("country")),
                    country_code=m.text("location.country_code", loc.get("country_code")),
                    camera_make=m.text("camera.make", cam.get("make")),
                    camera_model=m.text("camera.model", cam.get("model")),
                    latitude=m.number("gps.latitude", gps.get("latitude")),
                    longitude=m.number("gps.longitude", gps.get("longitude")))
        place = ", ".join(v for v in (meta["city"], meta["country"]) if v)
        head = _head([(None, head_title), (None, summary), ("Ort", place)])
        sections.extend(image_sections(content))
    else:
        raise ValueError(f"kind {kind} is not indexed")

    chunks = [Chunk(0, HEAD, head or head_title or "(ohne Titel)")]
    for section, text in sections:
        for piece in chunk_text(text, s.size, s.overlap, s.min_len):
            chunks.append(Chunk(len(chunks), TEXT, piece.text, piece.page.type, piece.page.value, piece.page.number,
                                section))
    return Built(kind, chunks, meta, m.problems)
