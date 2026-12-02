"""Binary detection of extracted content (same rule as alice-text-extraction, PROJ-117)."""
import unicodedata

SIGNATURES = ("IHDR", "JFIF", "Exif", "IDAT", "PNG\r\n", "GIF87a", "GIF89a", "�PNG", "%PDF-", "PK\x03\x04",
              "\x89PNG", "\xff\xd8\xff", "����")


def _unprintable(c: str) -> bool:
    return c == "�" or (not c.isprintable() and not c.isspace()) or unicodedata.category(c) in ("Cn", "Cs")


def looks_binary(text: str) -> bool:
    chars = [c for c in text if not c.isspace() and unicodedata.category(c) != "Co"]
    if len(chars) < 8:
        return False
    ratio = sum(map(_unprintable, chars)) / len(chars)
    if ratio > 0.3:
        return True
    head = text[:4096]
    return ratio > 0.05 and any(sig in head for sig in SIGNATURES)
