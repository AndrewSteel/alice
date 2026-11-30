"""Which way renders a source: by kind and the extension of the found original (PROJ-126)."""
from __future__ import annotations

PDF = "pdf"
OFFICE = "office"
TEXT = "text"
IMAGE = "image"
MAIL = "mail"

OFFICE_EXTS = frozenset((
    # text documents
    "doc", "docx", "docm", "dot", "dotx", "dotm", "odt", "ott", "rtf",
    # spreadsheets
    "xls", "xlsx", "xlsm", "xlt", "xltx", "xltm", "ods", "ots",
    # presentations incl. templates, macro and show variants
    "ppt", "pptx", "pptm", "pps", "ppsx", "ppsm", "pot", "potx", "potm", "odp", "otp",
))
TEXT_EXTS = frozenset(("txt", "md", "csv"))
IMAGE_EXTS = frozenset(("jpg", "jpeg", "png", "webp", "heic", "heif", "tif", "tiff", "gif", "bmp"))


def extension(path: str) -> str:
    name = path.rsplit("/", 1)[-1]
    return name.rsplit(".", 1)[-1].lower() if "." in name else ""


def way(kind: str, ext: str) -> str | None:
    """Rendering way, or None if there is none for this extension (→ "Format nicht unterstützt", AK-14)."""
    if kind == "email":
        return MAIL
    if kind == "image":
        return IMAGE if ext in IMAGE_EXTS else None
    if kind == "document":
        if ext == "pdf":
            return PDF
        if ext in OFFICE_EXTS:
            return OFFICE
        if ext in TEXT_EXTS:
            return TEXT
    return None
