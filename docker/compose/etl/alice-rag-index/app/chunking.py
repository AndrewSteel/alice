"""Splitting the content part of a source markdown into chunks (PROJ-127).

- Page markers (`## Seite <n>`, `## Folie <n>`, `## Blatt <name>`, alone on their line) split the text
  into pages; a chunk never crosses a page marker and the marker itself is no chunk text (AK-10, EC-5).
- Within a page: pieces of at most `size` characters, cut at the last natural boundary in the second
  half of the window (paragraph → line → sentence end → space), hard only if there is none (AK-12).
- Consecutive chunks of the same page overlap by about `overlap` characters, starting at a word boundary
  (AK-13). A rest shorter than `min_len` goes to the previous chunk of the same page.
- Nothing is changed except control characters (EC-3) and white space at the chunk edges; every
  character of the page is in at least one chunk (AK-11).
"""
from __future__ import annotations

import re
from dataclasses import dataclass

PAGE_MARKER = re.compile(r"^## (Seite|Folie|Blatt) ([^\n]+?)[ \t]*$", re.MULTILINE)
PAGE_NUMBER = re.compile(r"^\d+$")
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff]")
_SENTENCE_END = re.compile(r"[.!?…:;](?=\s)")


@dataclass
class Page:
    type: str | None      # Seite / Folie / Blatt, None without page markers
    value: str | None     # "7" or the sheet name
    text: str

    @property
    def number(self) -> int | None:
        return int(self.value) if self.type in ("Seite", "Folie") and self.value and PAGE_NUMBER.match(self.value) \
            else None


@dataclass
class Piece:
    page: Page
    text: str


def clean(text: str) -> str:
    """Control characters and invalid code points out (OCR garbage, EC-3); line ends as \\n."""
    return _CONTROL.sub("", (text or "").replace("\r\n", "\n").replace("\r", "\n"))


def split_pages(text: str) -> list[Page]:
    """Pages in order; text before the first marker belongs to no page (or is the whole text)."""
    text = clean(text)
    pages: list[Page] = []
    last, current = 0, Page(None, None, "")
    for m in PAGE_MARKER.finditer(text):
        current.text = text[last:m.start()]
        pages.append(current)
        current = Page(m.group(1), m.group(2).strip(), "")
        last = m.end()
    current.text = text[last:]
    pages.append(current)
    return [p for p in pages if p.text.strip()]


def _cut(text: str, start: int, limit: int, size: int) -> int:
    """End of a chunk starting at `start`: the last natural boundary in (start + size/2, limit]."""
    lo = start + max(1, size // 2)
    window = text[lo:limit]
    for sep in ("\n\n", "\n"):
        i = window.rfind(sep)
        if i >= 0:
            return lo + i + len(sep)
    ends = list(_SENTENCE_END.finditer(window))
    if ends:
        return lo + ends[-1].end()
    i = window.rfind(" ")
    if i < 0:
        i = window.rfind("\t")
    if i >= 0:
        return lo + i + 1
    return limit  # hard cut: one "word" longer than the window


def spans(text: str, size: int, overlap: int, min_len: int) -> list[tuple[int, int]]:
    """(start, end) of every chunk of one page. Each step moves forward (no endless loop, AK-12)."""
    size = max(2, size)
    overlap = max(0, min(overlap, size // 2))
    n = len(text)
    out: list[tuple[int, int]] = []
    pos = 0
    while pos < n:
        while pos < n and text[pos].isspace():
            pos += 1
        if pos >= n:
            break
        end = n if n - pos <= size else _cut(text, pos, pos + size, size)
        if end < n and not text[end:].strip():
            end = n
        elif end < n and len(text[end:].strip()) < min_len:
            end = n  # very short rest: goes to this chunk
        out.append((pos, end))
        if end >= n:
            break
        nxt = end
        if overlap:
            nxt = max(end - overlap, pos + 1)
            j = nxt
            while j < end and not text[j - 1].isspace():
                j += 1  # start the overlap at a word boundary
            if j < end:
                nxt = j
        pos = nxt
    return out


def chunk_text(text: str, size: int, overlap: int, min_len: int) -> list[Piece]:
    pieces = []
    for page in split_pages(text):
        for start, end in spans(page.text, size, overlap, min_len):
            piece = page.text[start:end].strip()
            if piece:
                pieces.append(Piece(page, piece))
    return pieces
