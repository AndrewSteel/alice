"""Content part and frontmatter of a recognised sheet music document (PROJ-181).

Deterministic: the same answer, the same original and the same pages give the same text, so a repeated run
produces no commit (AK-17).
"""
from __future__ import annotations

import posixpath
import re
from dataclasses import dataclass

from .readable import is_readable

LABELS = (("title", "Titel"), ("composer", "Komponist"), ("lyricist", "Textdichter"), ("arranger", "Bearbeiter"),
          ("performer", "Interpret"), ("first_line", "Erste Liedzeile"))
_PAGE = re.compile(r"^## Seite (\d+)[ \t]*$", re.M)
_PREFIX = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}\.\d{2}\.\d{2}(?= |$)")
HEADING = "## Erkannte Angaben (Notenblatt)"
_BLOCK = re.compile(re.escape(HEADING) + r"\n\n(?:- .*(?:\n|\Z))+")
_ORIGINAL = re.compile(r"^- Original: (?:\[(.*)\]\(<.*>\)|(.*))$", re.M)


@dataclass
class Part:
    heading: str | None  # `Seite 2`; None: text without page mark
    body: str
    ocr: bool


def parts_from_sections(sections, method: str | None, ocr_pages: list[int]) -> list[Part]:
    """Page marks name the OCR pages; text without a mark (single page, embedded images) is OCR text if
    the whole document was read by OCR."""
    parts = []
    for s in sections:
        if not s.body.strip():
            continue
        m = re.fullmatch(r"Seite (\d+)", s.heading or "")
        ocr = (int(m.group(1)) in ocr_pages) if m else (not s.heading and method == "ocr")
        parts.append(Part(s.heading, s.body.strip(), ocr))
    return parts


def parts_from_markdown(content: str, fm: dict) -> list[Part]:
    extraction = fm.get("extraction") if isinstance(fm.get("extraction"), dict) else {}
    if extraction.get("empty") is True:
        return []
    method = extraction.get("method")
    ocr_pages = [p for p in extraction.get("ocr_pages") or [] if isinstance(p, int)]
    marks = list(_PAGE.finditer(content))
    parts = []
    head = content[:marks[0].start()] if marks else content
    if head.strip():
        parts.append(Part(None, head.strip(), method == "ocr"))
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(content)
        body = content[m.end():end].strip()
        if body:
            parts.append(Part(f"Seite {m.group(1)}", body, int(m.group(1)) in ocr_pages))
    return parts


def file_names(locations) -> list[tuple[str, str]]:
    """(name, path) per distinct file name, in the order of the locations (EC-12)."""
    seen: dict[str, str] = {}
    for loc in locations or []:
        path = loc.get("path") if isinstance(loc, dict) else None
        if isinstance(path, str) and path and loc.get("present", True):
            seen.setdefault(posixpath.basename(path), path)
    return list(seen.items())


def _line(label: str, info: dict, name: str) -> str | None:
    value = info.get(name)
    if not value:
        return None
    latin = info.get(f"{name}_latin")
    return f"- {label}: {value} ({latin})" if latin else f"- {label}: {value}"


def angaben_block(info: dict, files: list[tuple[str, str]]) -> str:
    lines = [HEADING, ""]
    lines += [ln for ln in (_line(label, info, name) for name, label in LABELS) if ln]
    # the search index drops the `- Original:` lines (alice-rag-index), the name has to be findable on its own
    lines += [f"- Dateiname: {name}" for name, _ in files]
    lines += [f"- Original: [{name}](<{path}>)" if path else f"- Original: {name}" for name, path in files]
    return "\n".join(lines)


def with_file_names(content: str) -> str:
    """A details block written before the `- Dateiname:` lines existed gets them; everything else stays."""
    m = _BLOCK.match(content)
    if not m or "\n- Dateiname: " in m.group(0):
        return content
    names = [link or plain for link, plain in _ORIGINAL.findall(m.group(0))]
    if not names:
        return content
    at = m.group(0).index("\n- Original: ") + 1
    return content[:at] + "".join(f"- Dateiname: {n}\n" for n in names) + content[at:]


def build_content(parts: list[Part], info: dict, files: list[tuple[str, str]], min_ratio: float) -> tuple[str, int, int]:
    """(content, OCR pages dropped, OCR pages kept). OCR text goes unless the page is readable, text of a
    text layer always stays (AK-12–15)."""
    out = [angaben_block(info, files)]
    removed = kept = 0
    for part in parts:
        if part.ocr:
            if not is_readable(part.body, min_ratio):
                removed += 1
                continue
            kept += 1
        out.append(f"## {part.heading}\n\n{part.body}" if part.heading else part.body)
    return "\n\n".join(out), removed, kept


def frontmatter_value(info: dict, model: str) -> dict:
    return {"detected": True, "model": model, **info}


def title_text(info: dict, filename: str) -> str:
    """`Notenblatt <Titel> – <Komponist>`; ersatzweise Interpret, ohne beide nur der Titel, ohne Titel der Dateiname."""
    name = info.get("title") or posixpath.splitext(filename or "")[0] or "Dokument"
    who = info.get("composer") or info.get("performer")
    return f"Notenblatt {name} – {who}" if who else f"Notenblatt {name}"


def preview_title(old_title: str | None, info: dict, filename: str) -> str:
    """New title for the list: the time prefix of the old title stays (the classification keeps it, PROJ-118)."""
    m = _PREFIX.match(old_title or "")
    text = title_text(info, filename)
    return f"{m.group(0)} {text}" if m else text
