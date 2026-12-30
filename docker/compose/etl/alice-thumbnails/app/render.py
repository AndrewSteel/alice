"""Rendering of one thumbnail: 400×400 JPEG from a PDF, an Office document (via LibreOffice → PDF),
a text file, an image or a mail (subject + beginning of the text).

Runs in a child process of its own per source (`python -m app.render <job.json>`, see runner.py), so
the time limit also stops PyMuPDF/Pillow and LibreOffice, and a crash or memory overflow never takes
the service down. Exit codes: 0 = written to job["output"], 3 = permanent error, 4 = transient error;
the message is printed as JSON on stdout.
"""
from __future__ import annotations

import json
import os
import re
import struct
import subprocess
import sys
import tempfile
import zipfile

from PIL import Image, ImageDraw, ImageFont, ImageOps, UnidentifiedImageError

from .errors import PROTECTED, PermanentError, TransientError
from .formats import IMAGE, MAIL, OFFICE, PDF, TEXT

try:  # HEIC/HEIF (pillow-heif)
    import pillow_heif

    pillow_heif.register_heif_opener()
    pillow_heif.options.DISABLE_SECURITY_LIMITS = True  # very large photos; the time limit applies instead
except ImportError:  # pragma: no cover
    pass

Image.MAX_IMAGE_PIXELS = None  # panoramas > 100 MP (EC-2); JPEGs are reduced while decoding

SIZE = 400        # final edge length
CANVAS = 800      # pages, text previews and mail cards are drawn/rendered at this edge, then reduced
QUALITY = 85
WHITE = (255, 255, 255)
INK = (30, 30, 30)
MUTED = (110, 110, 110)

FONT_DIRS = ("/usr/share/fonts/truetype/dejavu", "/usr/share/fonts/truetype/liberation",
             "/usr/share/fonts/truetype/freefont")
FONTS = {
    "regular": ("DejaVuSans.ttf", "LiberationSans-Regular.ttf", "FreeSans.ttf"),
    "bold": ("DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf", "FreeSansBold.ttf"),
    "mono": ("DejaVuSansMono.ttf", "LiberationMono-Regular.ttf", "FreeMono.ttf"),
}

# --------------------------------------------------------------- LibreOffice (profile as in PROJ-117)
ZIP_EXTS = {"docx", "docm", "dotx", "dotm", "odt", "ott", "xlsx", "xlsm", "xltx", "xltm", "ods", "ots",
            "pptx", "pptm", "ppsx", "ppsm", "potx", "potm", "odp", "otp"}
OLE_EXTS = {"doc", "dot", "xls", "xlt", "ppt", "pps", "pot"}
OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
ENCRYPTED_PACKAGE = "EncryptedPackage".encode("utf-16-le")  # encrypted OOXML = OLE file with this stream
# main streams of Word, Excel and PowerPoint files (names in the OLE directory)
OLE_STREAMS = tuple(n.encode("utf-16-le") for n in ("WordDocument", "Workbook", "PowerPoint Document"))
REGISTRY_XCU = """<?xml version="1.0" encoding="UTF-8"?>
<oor:items xmlns:oor="http://openoffice.org/2001/registry" xmlns:xs="http://www.w3.org/2001/XMLSchema"
           xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
<item oor:path="/org.openoffice.Office.Common/Security/Scripting"><prop oor:name="MacroSecurityLevel" oor:op="fuse"><value>3</value></prop></item>
<item oor:path="/org.openoffice.Office.Common/Security/Scripting"><prop oor:name="DisableMacrosExecution" oor:op="fuse"><value>true</value></prop></item>
<item oor:path="/org.openoffice.Office.Common/Security/Scripting"><prop oor:name="BlockUntrustedRefererLinks" oor:op="fuse"><value>true</value></prop></item>
<item oor:path="/org.openoffice.Office.Common/Misc"><prop oor:name="FirstRun" oor:op="fuse"><value>false</value></prop></item>
</oor:items>
"""

MAIL_HEADER = re.compile(r"^\*\*(Von|An|Cc|Bcc|Datum):\*\*")
ATTACHMENTS = "## Anhänge"


# =============================================================== helpers
def font(kind: str, size: int):
    for d in FONT_DIRS:
        for name in FONTS[kind]:
            path = os.path.join(d, name)
            if os.path.exists(path):
                return ImageFont.truetype(path, size)
    return ImageFont.load_default(size)


def to_rgb(img: Image.Image) -> Image.Image:
    """Clean RGB on a light background: transparency becomes white, CMYK/palette/grey → RGB (EC-3)."""
    if img.mode == "P":
        img = img.convert("RGBA" if "transparency" in img.info else "RGB")
    if img.mode in ("RGBA", "LA", "PA") or (img.mode == "RGBa"):
        img = img.convert("RGBA")
        bg = Image.new("RGB", img.size, WHITE)
        bg.paste(img, mask=img.getchannel("A"))
        return bg
    if img.mode in ("I;16", "I;16B", "I;16L", "I"):
        img = img.point(lambda v: v / 256).convert("L")
    return img.convert("RGB") if img.mode != "RGB" else img


def square(img: Image.Image, top: bool) -> Image.Image:
    """Square crop: `top` keeps the head of a page (documents, mails), otherwise the centre (images)."""
    w, h = img.size
    s = min(w, h)
    left = (w - s) // 2
    upper = 0 if top else (h - s) // 2
    return img.crop((left, upper, left + s, upper + s))


def finish(img: Image.Image, top: bool, output: str) -> None:
    img = square(to_rgb(img), top)
    if img.width > SIZE * 4:  # cheap pre-reduction of huge images, then the good filter
        img = img.reduce(img.width // (SIZE * 2))
    img = img.resize((SIZE, SIZE), Image.Resampling.LANCZOS)
    img.save(output, "JPEG", quality=QUALITY)


def wrap(draw: ImageDraw.ImageDraw, text: str, fnt, width: int, max_lines: int | None = None) -> list[str]:
    """Greedy word wrap by pixel width; words longer than a line are broken.
    Stops after max_lines lines (only what fits on the canvas is needed, AK-12)."""
    lines: list[str] = []

    def full() -> bool:
        return max_lines is not None and len(lines) >= max_lines

    def fits(s: str) -> bool:
        return draw.textlength(s, font=fnt) <= width

    def cut_point(word: str) -> int:
        """Longest prefix that fits (binary search, at least 1 char). A prefix of more than
        `width` chars never fits in practice, so the search measures short strings only."""
        lo, hi = 1, min(len(word), max(width, 1))
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if fits(word[:mid]):
                lo = mid
            else:
                hi = mid - 1
        return lo

    for para in text.split("\n"):
        line = ""
        for word in para.split(" "):
            cand = f"{line} {word}" if line else word
            if len(cand) <= width and fits(cand):
                line = cand
                continue
            if line:
                lines.append(line)
                if full():
                    return lines
            line = ""
            while len(word) > width or not fits(word):
                cut = cut_point(word)
                lines.append(word[:cut])
                if full():
                    return lines
                word = word[cut:]
            line = word
        lines.append(line)
        if full():
            return lines
    return lines


def clean(text: str) -> str:
    """No control characters (except newline/tab), tabs as spaces, no runs of empty lines."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\t", "    ")
    text = "".join(c for c in text if c == "\n" or c >= " " and not (0x7F <= ord(c) < 0xA0))
    return re.sub(r"\n{3,}", "\n\n", text)


# =============================================================== PDF
def pdf_first_page(path: str, output: str, passwords: list | None = None) -> None:
    import pymupdf

    with open(path, "rb") as f:
        head = f.read(1024)
    if b"%PDF" not in head:
        raise PermanentError("Datei ist kein PDF (Inhalt passt nicht zur Endung .pdf)")
    try:
        doc = pymupdf.open(path, filetype="pdf")
    except Exception as exc:
        raise PermanentError(f"PDF ist beschädigt und kann nicht geöffnet werden ({exc.__class__.__name__})") from None
    try:
        if doc.needs_pass:
            # stored passwords (PROJ-155): the entry that fits is noted next to the output for the parent
            for pw_id, password in passwords or []:
                if doc.authenticate(password):
                    with open(output + ".pw", "w") as f:
                        f.write(str(int(pw_id)))
                    break
            else:
                raise PermanentError(PROTECTED)
        if doc.page_count < 1:
            raise PermanentError("PDF enthält keine Seite")
        try:
            page = doc.load_page(0)
            r = page.rect
            s = min(r.width, r.height)
            left = r.x0 + (r.width - s) / 2
            clip = pymupdf.Rect(left, r.y0, left + s, r.y0 + s)  # head of the first page (EC-1: even if empty)
            zoom = CANVAS / s
            pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), clip=clip, alpha=False)
        except Exception as exc:
            raise PermanentError(f"PDF ist beschädigt: erste Seite nicht lesbar ({exc.__class__.__name__})") from None
        img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    finally:
        doc.close()
    finish(img, True, output)


# =============================================================== Office
def _is_office_zip(path: str) -> bool:
    """OpenDocument or OOXML container, whatever the extension says."""
    try:
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
            return "[Content_Types].xml" in names or (
                "mimetype" in names and z.read("mimetype").startswith(b"application/vnd.oasis.opendocument."))
    except Exception:  # broken container: the check of the extension reports it
        return False


def office_precheck(path: str, ext: str) -> None:
    """Clear permanent errors for password protection and broken containers (from PROJ-117) instead of a
    converter that hangs on a dialog or silently produces nothing."""
    with open(path, "rb") as f:
        head = f.read(8)
    # e.g. an OpenDocument text saved as .doc: the content wins over the extension (as in PROJ-117)
    if ext in ZIP_EXTS or ext in OLE_EXTS and head.startswith(b"PK") and _is_office_zip(path):
        if head == OLE_MAGIC:
            with open(path, "rb") as f:
                data = f.read()
            if ENCRYPTED_PACKAGE in data:
                raise PermanentError("Dokument ist passwortgeschützt")
            if any(name in data for name in OLE_STREAMS):
                return
            raise PermanentError(f"Datei ist beschädigt oder keine gültige .{ext}-Datei")
        try:
            with zipfile.ZipFile(path) as z:
                if z.testzip() is not None:
                    raise PermanentError("Datei ist beschädigt (fehlerhaftes Archiv)")
                if "META-INF/manifest.xml" in z.namelist() and b"encryption-data" in z.read("META-INF/manifest.xml"):
                    raise PermanentError("Dokument ist passwortgeschützt")
        except (zipfile.BadZipFile, EOFError, ValueError, NotImplementedError):
            raise PermanentError("Datei ist beschädigt und kann nicht geöffnet werden") from None
        except zipfile.LargeZipFile:
            pass
    elif ext in OLE_EXTS:
        if head != OLE_MAGIC:
            raise PermanentError(f"Datei ist beschädigt oder keine gültige .{ext}-Datei")
    elif ext == "rtf" and not head.startswith(b"{\\rtf"):
        raise PermanentError("Datei ist beschädigt oder keine gültige .rtf-Datei")


def office_to_pdf(path: str, ext: str, workdir: str) -> str:
    """LibreOffice with a fresh, private profile, macros disabled (AK-7). The time limit is enforced by the
    parent (it kills this whole process group, LibreOffice included)."""
    src = os.path.join(workdir, "input." + ext)
    os.symlink(path, src)  # neutral name: no NAS path in arguments or messages
    profile = os.path.join(workdir, "profile")
    os.makedirs(os.path.join(profile, "user"))
    with open(os.path.join(profile, "user", "registrymodifications.xcu"), "w") as f:
        f.write(REGISTRY_XCU)
    out = os.path.join(workdir, "out")
    os.makedirs(out)
    cmd = ["soffice", f"-env:UserInstallation=file://{profile}", "--headless", "--invisible", "--norestore",
           "--nolockcheck", "--nodefault", "--nologo", "--convert-to", "pdf", "--outdir", out, src]
    try:
        proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              env={**os.environ, "HOME": workdir})
    except FileNotFoundError:
        raise TransientError("LibreOffice ist nicht installiert") from None
    if proc.returncode < 0:
        raise TransientError(f"Umwandlungsprogramm abgestürzt (Signal {-proc.returncode})")
    produced = [os.path.join(out, n) for n in os.listdir(out) if n.endswith(".pdf")]
    if not produced:
        if proc.returncode != 0:
            raise TransientError(f"Umwandlungsprogramm mit Fehler beendet (Code {proc.returncode})")
        raise PermanentError("Dokument kann nicht geöffnet werden (beschädigt, passwortgeschützt "
                             "oder nicht unterstützte Variante)")
    return produced[0]


def office_first_page(path: str, ext: str, output: str) -> None:
    office_precheck(path, ext)
    with tempfile.TemporaryDirectory(prefix="lo-") as workdir:
        pdf = office_to_pdf(path, ext, workdir)
        try:
            pdf_first_page(pdf, output)
        except PermanentError as exc:
            raise PermanentError(f"Umgewandeltes Dokument nicht lesbar: {exc}") from None


# =============================================================== text files
def decode(data: bytes, ext: str, truncated: bool) -> str:
    """UTF-8 (with/without BOM), else Windows-1252, else ISO-8859-1 (AK-9). Null bytes: no text file (EC-7)."""
    if b"\x00" in data:
        raise PermanentError(f"Datei ist keine Textdatei (Inhalt passt nicht zur Endung .{ext})")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        if truncated and exc.start >= len(data) - 3:  # a character cut by the read limit
            try:
                return data[:exc.start].decode("utf-8-sig")
            except UnicodeDecodeError:
                pass
    try:
        return data.decode("cp1252")
    except UnicodeDecodeError:
        return data.decode("latin-1")


def text_page(text: str, output: str) -> None:
    """Beginning of the text in monospace on a white page (EC-6: empty → empty page)."""
    img = Image.new("RGB", (CANVAS, CANVAS), WHITE)
    draw = ImageDraw.Draw(img)
    fnt = font("mono", 20)
    y, margin, step = 24, 24, 26
    for line in wrap(draw, clean(text), fnt, CANVAS - 2 * margin, max_lines=(CANVAS - y) // step + 1):
        if y > CANVAS:
            break
        draw.text((margin, y), line, font=fnt, fill=INK)
        y += step
    finish(img, True, output)


def text_file(path: str, ext: str, chars: int, output: str) -> None:
    limit = max(4096, chars * 4)
    with open(path, "rb") as f:
        data = f.read(limit + 1)
    truncated = len(data) > limit
    text = decode(data[:limit], ext, truncated)
    text_page(text[:chars], output)


# =============================================================== images
def image(path: str, output: str) -> None:
    try:
        img = Image.open(path)
        if img.format == "JPEG":
            img.draft("RGB", (CANVAS, CANVAS))  # decode reduced (EC-2)
        img.seek(0)  # first page of a multi-page TIFF (EC-4)
        img.load()
        img = ImageOps.exif_transpose(img)  # upright (AK-10)
    except (FileNotFoundError, PermissionError, IsADirectoryError):
        raise  # the original vanished / NAS gone: checked again by the worker
    except UnidentifiedImageError:
        raise PermanentError("Bild ist beschädigt oder kein unterstütztes Bildformat") from None
    except (OSError, SyntaxError, ValueError, EOFError, struct.error) as exc:
        raise PermanentError(f"Bild ist beschädigt und kann nicht gelesen werden ({exc.__class__.__name__})") from None
    finish(img, False, output)


# =============================================================== mails
def mail_text(content: str) -> str:
    """Mail text from the content part of the mail markdown (PROJ-123): without the header lines
    (**Von:** … **Datum:**) and without the attachment section."""
    lines = (content or "").replace("\r\n", "\n").split("\n")
    i = 0
    while i < len(lines) and (not lines[i].strip() or MAIL_HEADER.match(lines[i].strip())):
        i += 1
    body = []
    for line in lines[i:]:
        if line.strip() == ATTACHMENTS:
            break
        body.append(line)
    return "\n".join(body).strip()


def mail_card(title: str, content: str, chars: int, output: str) -> None:
    """Card with the subject and the beginning of the mail text, nothing else (no fixed labels, EC-5)."""
    img = Image.new("RGB", (CANVAS, CANVAS), WHITE)
    draw = ImageDraw.Draw(img)
    margin = 40
    width = CANVAS - 2 * margin
    head = font("bold", 40)
    y = margin
    title_lines = wrap(draw, clean(title or "").replace("\n", " ").strip(), head, width, max_lines=4)
    if len(title_lines) > 3:
        title_lines = title_lines[:3]
        title_lines[2] = title_lines[2].rstrip()[:-1] + "…" if len(title_lines[2]) > 1 else "…"
    for line in title_lines:
        if line:
            draw.text((margin, y), line, font=head, fill=INK)
            y += 50
    y += 10
    draw.line([(margin, y), (CANVAS - margin, y)], fill=MUTED, width=2)
    y += 24
    body = font("regular", 26)
    for line in wrap(draw, clean(mail_text(content)[:chars]), body, width, max_lines=(CANVAS - y) // 34 + 1):
        if y > CANVAS:
            break
        draw.text((margin, y), line, font=body, fill=INK)
        y += 34
    finish(img, True, output)


# =============================================================== entry
def render(job: dict) -> None:
    way, output = job["way"], job["output"]
    chars = int(job.get("text_chars") or 2000)
    if way == PDF:
        pdf_first_page(job["input"], output, job.get("passwords"))
    elif way == OFFICE:
        office_first_page(job["input"], job["ext"], output)
    elif way == TEXT:
        text_file(job["input"], job["ext"], chars, output)
    elif way == IMAGE:
        image(job["input"], output)
    elif way == MAIL:
        mail_card(job.get("title") or "", job.get("content") or "", chars, output)
    else:
        raise PermanentError(f"Format nicht unterstützt ({way})")


def main(argv: list[str]) -> int:
    with open(argv[1], encoding="utf-8") as f:
        job = json.load(f)
    try:
        render(job)
    except PermanentError as exc:
        print(json.dumps({"error": str(exc)}))
        return 3
    except (TransientError, MemoryError) as exc:
        print(json.dumps({"error": str(exc) or "Speichermangel bei der Erstellung"}))
        return 4
    except OSError as exc:  # file system: the original vanished, NAS gone → the parent checks the original
        print(json.dumps({"error": f"Original nicht lesbar ({exc.__class__.__name__})"}))
        return 4
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
