"""Candidates and page images for the sheet music recognition (PROJ-181). Blocking, for worker threads."""
from __future__ import annotations

import io
import re

# Notation fonts of engraving programs. Symbol fonts such as Wingdings are no notation fonts.
MUSIC_FONT = re.compile(
    r"bravura|maestro|\bopus\b|opus ?(?:std|text|special)|emmentaler|sibelius|petrucci|finale ?(?:maestro|"
    r"broadway|ascii|copyist|jazz)|leland|mscore|musescore|gonville|feta|lilyjazz|jazztext|petaluma|haydn|"
    r"musisync|musicsymbol|musictext|noteheads|aruvarb|sonata|musicalsymbols|\bmusic\b", re.I)
# musical symbols block and the symbols ♩ ♪ ♫ ♬ ♭ ♮ ♯
MUSIC_SYMBOLS = re.compile("[\U0001d100-\U0001d1ff\u2669-\u266f]")
PAGES_CHECKED = 3  # the first pages decide: title pages and parts of a score carry the notation


def page_has_music(page, raw_text: str) -> bool:
    if MUSIC_SYMBOLS.search(raw_text or ""):
        return True
    try:
        fonts = page.get_fonts(full=False)
    except Exception:
        return False
    return any(MUSIC_FONT.search(str(f[3]) + " " + str(f[4])) for f in fonts if len(f) > 4)


def to_jpeg(data: bytes, max_side: int) -> bytes:
    """Image of any common format → JPEG with the longest side at most `max_side` pixels."""
    from PIL import Image, ImageOps

    with Image.open(io.BytesIO(data)) as img:
        img = ImageOps.exif_transpose(img)
        if img.mode in ("RGBA", "LA", "P"):
            background = Image.new("RGB", img.size, "white")
            rgba = img.convert("RGBA")
            background.paste(rgba, mask=rgba.split()[-1])
            img = background
        else:
            img = img.convert("RGB")
        img.thumbnail((max_side, max_side))
        out = io.BytesIO()
        img.save(out, "JPEG", quality=85)
        return out.getvalue()


def render_page(page, max_side: int) -> bytes:
    """First page as JPEG, as it is (rotation of the page included)."""
    import pymupdf

    rect = page.rect
    zoom = min(3.0, max_side / max(rect.width, rect.height, 1.0))
    pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
    return pix.tobytes("jpeg", jpg_quality=85)
