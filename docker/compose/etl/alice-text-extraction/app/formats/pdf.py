"""PDF: text layer per page; pages without a usable text layer are read by OCR one at a time."""
from __future__ import annotations

import logging
import os
from typing import Callable

from ..errors import PermanentError
from ..sheet import probe
from ..text import Result, Section, clean_ocr_text, text_layer_usable, text_quality, tidy

logger = logging.getLogger("alice-text-extraction.pdf")

# largest page image for OCR; more than A2 at 300 dpi. Scans with a wrong resolution in the PDF can
# claim a page of several metres, which the library refuses to render ("Overly large image").
MAX_OCR_PIXELS = 40_000_000

# ocr(png_bytes, page_number) -> text
OcrFn = Callable[[bytes, int], str]
Progress = Callable[[str], None]
# () -> [(entry id, password)], tried in this order; only called for a PDF that needs a password
Passwords = Callable[[], "list[tuple[int, str]]"]


def unlock(doc, passwords: Passwords | None) -> int | None:
    """Opens a PDF that needs a password with the stored ones (PROJ-155). Returns the id of the entry that
    fitted, None if the PDF needs no password. Nothing about the passwords ends up in messages."""
    if not doc.needs_pass:
        return None
    for pw_id, password in (passwords() if passwords else []):
        if doc.authenticate(password):  # 0 = wrong; 2/4/6 = user and/or owner password
            return pw_id
    raise PermanentError("PDF ist passwortgeschützt")


def _check_complete(path: str) -> None:
    """A PDF ends with %%EOF (maybe followed by a few bytes). Without it the file was cut off:
    the library could repair parts, but the content would silently be incomplete (AK-22)."""
    size = os.path.getsize(path)
    with open(path, "rb") as f:
        head = f.read(1024)
        f.seek(max(0, size - 2048))
        tail = f.read()
    if b"%PDF" not in head:
        raise PermanentError("Datei ist kein PDF (Inhalt passt nicht zur Endung .pdf)")
    if b"%%EOF" not in tail:
        raise PermanentError("PDF ist unvollständig (abgeschnitten) und kann nicht gelesen werden")


def _blank(page) -> bool:
    """No images and no vector drawings: OCR could only read what the text layer already has."""
    try:
        return not page.get_images(full=False) and not page.get_drawings()
    except Exception:
        return False


def _ocr_dpi(page, dpi: int) -> int:
    """`dpi`, lowered for oversized pages so that the image stays within MAX_OCR_PIXELS."""
    limit = 72 * (MAX_OCR_PIXELS / max(page.rect.width * page.rect.height, 1.0)) ** 0.5
    return max(1, min(dpi, int(limit)))


def extract_pdf(path: str, *, ocr: OcrFn, dpi: int, min_chars: int, min_quality: float,
                progress: Progress | None = None, passwords: Passwords | None = None,
                image_side: int | None = None) -> Result:
    import pymupdf

    _check_complete(path)
    try:
        doc = pymupdf.open(path, filetype="pdf")
    except Exception as exc:
        raise PermanentError(f"PDF ist beschädigt und kann nicht geöffnet werden ({exc.__class__.__name__})") from None
    try:
        password_id = unlock(doc, passwords)
        total = doc.page_count
        result = Result(password_id=password_id)
        text_pages: list[int] = []
        ocr_tried = False
        for i in range(total):
            n = i + 1
            if progress:
                progress(f"Seite {n}/{total}")
            try:
                page = doc.load_page(i)
                raw = page.get_text("text", sort=False)
                text = tidy(raw)
                if i < probe.PAGES_CHECKED and not result.music:
                    result.music = probe.page_has_music(page, raw)
            except Exception as exc:
                raise PermanentError(f"PDF ist beschädigt: Seite {n} nicht lesbar ({exc.__class__.__name__})") from None
            if text_layer_usable(text, min_chars, min_quality):
                text_pages.append(n)
            elif _blank(page) and text_quality(text) >= min_quality:
                # empty or just a short readable text (page number): nothing more for OCR to find
                if text.strip():
                    text_pages.append(n)
            else:
                # no usable text layer: render exactly this page and read it by OCR (AK-7, EC-1)
                ocr_tried = True
                png = page.get_pixmap(dpi=_ocr_dpi(page, dpi)).tobytes("png")
                text = clean_ocr_text(ocr(png, n))
                if text.strip():
                    result.ocr_pages.append(n)
            # empty pages get no section, the numbers of the others stay (AK-16)
            result.sections.append(Section(f"Seite {n}" if total > 1 else None, text))
        if result.ocr_pages and text_pages:
            result.method = "mixed"
        elif result.ocr_pages or (ocr_tried and not text_pages):
            result.method = "ocr"
        if image_side and total and (result.method in ("ocr", "mixed") or result.music):
            try:  # first page for the sheet music recognition (PROJ-181); a failure only means: not shown
                result.first_image = probe.render_page(doc.load_page(0), image_side)
            except Exception as exc:
                logger.warning("First page could not be rendered: %s", exc.__class__.__name__)
        return result
    finally:
        doc.close()
