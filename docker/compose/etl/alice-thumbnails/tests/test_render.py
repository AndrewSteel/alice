"""Rendering ways with real test files (AK-6, AK-9–12, EC-1–7). Office documents need LibreOffice: they
are covered by the container self test (tests/container_selftest.py)."""
import time
import zipfile

import pytest
from PIL import Image

from app import render
from app.errors import PermanentError
from app.formats import IMAGE, MAIL, PDF, TEXT, extension, way

from .conftest import BLUE, GREEN, RED, WHITE, colour, make_image, make_pdf, near, thumb


def run(tmp_path, **job):
    out = str(tmp_path / "out.jpg")
    render.render({**job, "output": out, "text_chars": job.get("text_chars", 2000)})
    img = thumb(out)
    assert img.format == "JPEG" and img.size == (400, 400) and img.mode == "RGB"
    return img


def dark_pixels(img, box=(0, 0, 400, 400)) -> int:
    return sum(1 for p in img.crop(box).convert("L").getdata() if p < 128)


# ---------------------------------------------------------------- ways
@pytest.mark.parametrize("kind,ext,expected", [
    ("document", "pdf", PDF), ("document", "pptx", "office"), ("document", "ppsx", "office"),
    ("document", "otp", "office"), ("document", "rtf", "office"), ("document", "csv", TEXT),
    ("document", "md", TEXT), ("image", "heic", IMAGE), ("image", "tiff", IMAGE), ("email", "", MAIL),
    ("document", "xyz", None), ("image", "pdf", None), ("document", "jpg", None), ("audio", "mp3", None),
])
def test_way(kind, ext, expected):
    assert way(kind, ext) == expected


def test_every_registered_extension_has_a_way():  # spec: every document/image extension of PROJ-116/117
    docs = "pdf,txt,md,docx,doc,xlsx,xls,odt,ods,docm,dotx,ott,rtf,xlsm,ots,csv,pptx,pptm,ppt,ppsx,pps,odp,otp"
    for ext in docs.split(","):
        assert way("document", ext), ext
    for ext in "jpg,jpeg,png,webp,heic,tif,tiff".split(","):
        assert way("image", ext) == IMAGE, ext


def test_extension():
    assert extension("/mnt/nas/a.b/Vortrag.PPTX") == "pptx"
    assert extension("/mnt/nas/a.b/README") == ""


# ---------------------------------------------------------------- PDF
def test_pdf_first_page_top_crop(tmp_path):  # AK-6
    # page 1: red upper half, white lower half; page 2: blue
    import pymupdf

    doc = pymupdf.open()
    p1 = doc.new_page(width=595, height=842)
    p1.draw_rect(pymupdf.Rect(0, 0, 595, 421), color=None, fill=(220 / 255, 30 / 255, 30 / 255))
    p2 = doc.new_page(width=595, height=842)
    p2.draw_rect(p2.rect, color=None, fill=(30 / 255, 30 / 255, 220 / 255))
    path = tmp_path / "zwei.pdf"
    doc.save(str(path))
    img = run(tmp_path, way=PDF, input=str(path))
    # top crop of a portrait page: the square shows the head (red ~ 421/595 = 71 % of the height)
    assert near(colour(img, (10, 10, 390, 250)), RED)
    assert near(colour(img, (10, 330, 390, 390)), WHITE)
    assert not any(near(colour(img, (x, y, x + 20, y + 20)), BLUE) for x in (0, 190, 380) for y in (0, 190, 380))


def test_pdf_empty_first_page(tmp_path):  # EC-1
    img = run(tmp_path, way=PDF, input=make_pdf(tmp_path / "leer.pdf", pages=((None,), (BLUE,))))
    assert near(colour(img, (0, 0, 400, 400)), WHITE, 5)


def test_pdf_landscape(tmp_path):
    import pymupdf

    doc = pymupdf.open()
    page = doc.new_page(width=842, height=595)
    page.draw_rect(pymupdf.Rect(0, 0, 200, 595), color=None, fill=(0, 0, 1))  # blue left edge, cut off
    path = tmp_path / "quer.pdf"
    doc.save(str(path))
    img = run(tmp_path, way=PDF, input=str(path))
    assert near(colour(img, (100, 100, 300, 300)), WHITE, 5)


def test_pdf_password(tmp_path):  # AK-15
    path = make_pdf(tmp_path / "geheim.pdf", password="geheim")
    with pytest.raises(PermanentError, match="passwortgeschützt"):
        run(tmp_path, way=PDF, input=path)


@pytest.mark.parametrize("data,msg", [(b"\x00\x01binary", "kein PDF"), (b"%PDF-1.7\n garbage", "beschädigt")])
def test_pdf_broken(tmp_path, data, msg):
    path = tmp_path / "kaputt.pdf"
    path.write_bytes(data)
    with pytest.raises(PermanentError, match=msg):
        run(tmp_path, way=PDF, input=str(path))


# ---------------------------------------------------------------- text files
@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "iso-8859-1", "cp1252"])
def test_text_decoding(encoding):  # AK-9
    text = "Größe;Maß\nÄpfel;Übermaß"
    assert render.decode(text.encode(encoding), "csv", False) == text


def test_text_decoding_cut_character():
    data = "Grüße".encode()
    assert render.decode(data[:3], "txt", True) == "Gr"  # "ü" cut by the read limit


def test_text_binary_is_permanent():  # EC-7
    with pytest.raises(PermanentError, match="keine Textdatei"):
        render.decode(b"%PDF-1.4\x00\x00\x01", "txt", False)


@pytest.mark.parametrize("ext,data", [
    ("txt", "Einkaufsliste\nÄpfel, Birnen, Öl\n".encode("iso-8859-1")),
    ("md", "# Überschrift\n\nText mit Umlauten: äöüß\n".encode()),
    ("csv", "Monat;Betrag\nJanuar;100\nFebruar;250\n".encode()),
])
def test_text_preview(tmp_path, ext, data):  # AK-9
    path = tmp_path / f"datei.{ext}"
    path.write_bytes(data)
    img = run(tmp_path, way=TEXT, ext=ext, input=str(path))
    assert dark_pixels(img, (0, 0, 400, 60)) > 50  # text at the top
    assert dark_pixels(img, (0, 300, 400, 400)) == 0  # only the beginning, the rest stays white


def test_text_preview_only_beginning(tmp_path):
    path = tmp_path / "lang.txt"
    path.write_text("Zeile\n" * 100_000)
    img = run(tmp_path, way=TEXT, ext="txt", input=str(path), text_chars=60)  # 10 lines
    assert dark_pixels(img, (0, 0, 400, 100)) > 50
    assert dark_pixels(img, (0, 200, 400, 400)) == 0


def test_empty_text_file(tmp_path):  # EC-6
    path = tmp_path / "leer.csv"
    path.write_bytes(b"")
    img = run(tmp_path, way=TEXT, ext="csv", input=str(path))
    assert near(colour(img, (0, 0, 400, 400)), WHITE, 3)


# ---------------------------------------------------------------- images
@pytest.mark.parametrize("ext", ["jpg", "jpeg", "png", "webp", "heic", "tif", "tiff", "gif", "bmp"])
def test_image_centre_crop(tmp_path, ext):  # AK-10
    img = run(tmp_path, way=IMAGE, input=make_image(tmp_path / f"bild.{ext}"))
    # 90×60 with red | green | blue stripes: the centre square is mostly green, red/blue only at the edges
    assert near(colour(img, (150, 50, 250, 350)), GREEN)
    assert near(colour(img, (0, 50, 30, 350)), RED, 80)
    assert near(colour(img, (370, 50, 400, 350)), BLUE, 80)


def test_image_exif_rotation(tmp_path):  # AK-10: portrait photo stored landscape with orientation 6
    # stored: red | green | blue left to right; orientation 6 = rotate 90° clockwise for display →
    # displayed top to bottom: red, green, blue
    img = run(tmp_path, way=IMAGE, input=make_image(tmp_path / "hoch.jpg", orientation=6))
    assert near(colour(img, (50, 0, 350, 30)), RED, 80)
    assert near(colour(img, (50, 150, 350, 250)), GREEN)
    assert near(colour(img, (50, 370, 350, 400)), BLUE, 80)


def test_heic_rotation(tmp_path):  # AK-10 (HEIC)
    img = run(tmp_path, way=IMAGE, input=make_image(tmp_path / "hoch.heic", orientation=6))
    assert near(colour(img, (50, 150, 350, 250)), GREEN, 60)
    top, bottom = colour(img, (50, 0, 350, 30)), colour(img, (50, 370, 350, 400))
    assert near(top, RED, 90) and near(bottom, BLUE, 90), (top, bottom)


def test_transparent_png_on_white(tmp_path):  # EC-3
    path = tmp_path / "alpha.png"
    im = Image.new("RGBA", (80, 80), (0, 0, 0, 0))
    im.paste((0, 0, 0, 255), (30, 30, 50, 50))
    im.save(path)
    img = run(tmp_path, way=IMAGE, input=str(path))
    assert near(colour(img, (0, 0, 100, 100)), WHITE, 5)  # transparent → white, not black
    assert near(colour(img, (180, 180, 220, 220)), (0, 0, 0), 30)


def test_palette_with_transparency(tmp_path):  # EC-3
    path = tmp_path / "alpha.gif"
    im = Image.new("P", (40, 40), 0)
    im.putpalette([0, 0, 0] * 256)
    im.save(path, transparency=0)
    assert near(colour(run(tmp_path, way=IMAGE, input=str(path)), (0, 0, 400, 400)), WHITE, 5)


def test_cmyk_tiff(tmp_path):  # EC-3
    img = run(tmp_path, way=IMAGE, input=make_image(tmp_path / "cmyk.tif", mode="CMYK"))
    assert near(colour(img, (150, 50, 250, 350)), GREEN, 60)


def test_multipage_tiff_first_page(tmp_path):  # EC-4
    img = run(tmp_path, way=IMAGE, input=make_image(tmp_path / "mehr.tif", colours=(RED, RED, RED), frames=[BLUE]))
    assert near(colour(img, (0, 0, 400, 400)), RED)


def test_large_image(tmp_path):  # EC-2 (scaled down: 12000×3000 JPEG panorama)
    img = run(tmp_path, way=IMAGE, input=make_image(tmp_path / "pano.jpg", size=(12000, 3000)))
    assert near(colour(img, (100, 100, 300, 300)), GREEN)


def test_broken_image(tmp_path):  # AK-15
    path = tmp_path / "kaputt.jpg"
    path.write_bytes(b"\xff\xd8\xff\xe0 not really a jpeg")
    with pytest.raises(PermanentError, match="Bild ist beschädigt"):
        run(tmp_path, way=IMAGE, input=str(path))


def test_truncated_image(tmp_path):
    full = make_image(tmp_path / "voll.png", size=(400, 400))
    data = open(full, "rb").read()
    path = tmp_path / "halb.png"
    path.write_bytes(data[: len(data) // 2])
    with pytest.raises(PermanentError, match="Bild ist beschädigt"):
        run(tmp_path, way=IMAGE, input=str(path))


# ---------------------------------------------------------------- mails
MAIL = """**Von:** Erika Muster <erika@example.invalid>
**An:** Max Muster <max@example.invalid>
**Datum:** 05.11.2026 10:00

Hallo Max,

anbei die Unterlagen für Donnerstag.

Viele Grüße
Erika

## Anhänge

- [rechnung.pdf](</mnt/nas/ai/mail/rechnung.pdf>) (application/pdf, 12,0 KB)
"""


def test_mail_text_without_header_and_attachments():  # AK-11
    text = render.mail_text(MAIL)
    assert text.startswith("Hallo Max,") and text.endswith("Erika")
    assert "Von:" not in text and "Anhänge" not in text and "rechnung.pdf" not in text


def test_mail_card(tmp_path):  # AK-11
    img = run(tmp_path, way="mail", title="Unterlagen für Donnerstag", content=MAIL)
    assert dark_pixels(img, (0, 0, 400, 50)) > 100  # subject (bold) at the top
    assert dark_pixels(img, (0, 60, 400, 200)) > 50  # beginning of the text below


def test_mail_card_differs_by_subject(tmp_path):  # AK-25
    a = run(tmp_path, way="mail", title="Alter Betreff", content=MAIL).tobytes()
    b = run(tmp_path, way="mail", title="Ganz anderer neuer Betreff", content=MAIL).tobytes()
    assert a != b


def test_mail_very_long_text(tmp_path):  # AK-12
    img = run(tmp_path, way="mail", title="Lang", content="Hallo,\n\n" + "Wort " * 20_000)
    assert dark_pixels(img) > 100


@pytest.mark.parametrize("token", ["x" * 100_000, "https://example.invalid/" + "a1B2" * 25_000])
def test_mail_long_token_without_spaces(tmp_path, token):  # AK-12: wrapping must stay fast
    started = time.monotonic()
    img = run(tmp_path, way="mail", title="Lange Mail " + token, content="Hallo Welt\n\n" + token)
    assert time.monotonic() - started < 2
    assert dark_pixels(img, (0, 60, 400, 400)) > 100  # body text below the subject


def test_text_long_line_without_spaces(tmp_path):  # AK-9/AK-12: same for the text preview
    path = tmp_path / "token.txt"
    path.write_text("y" * 100_000 + "\n" + ("z" * 2000 + "\n") * 20)
    started = time.monotonic()
    img = run(tmp_path, way=TEXT, ext="txt", input=str(path))
    assert time.monotonic() - started < 2
    assert dark_pixels(img, (0, 0, 400, 60)) > 50


def test_wrap_breaks_long_words_and_stops_at_max_lines():
    from PIL import ImageDraw
    draw = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    fnt = render.font("mono", 20)
    lines = render.wrap(draw, "ab " + "x" * 500 + " cd", fnt, 200)
    assert lines[0] == "ab" and "".join(lines).replace(" ", "") == "ab" + "x" * 500 + "cd"
    assert all(draw.textlength(line, font=fnt) <= 200 for line in lines)
    full = [l for l in lines[1:] if l.startswith("x")]
    assert all(draw.textlength(l + "x", font=fnt) > 200 for l in full[:-1])  # lines filled greedily
    assert len(render.wrap(draw, "x" * 100_000, fnt, 200, max_lines=3)) == 3


@pytest.mark.parametrize("title,content", [("(ohne Betreff)", ""), ("", "**Von:** a <a@example.invalid>\n"), ("", "")])
def test_mail_without_subject_or_text(tmp_path, title, content):  # EC-5
    run(tmp_path, way="mail", title=title, content=content)


# ---------------------------------------------------------------- office pre-check (LibreOffice: container test)
def test_office_broken_zip(tmp_path):  # AK-15
    path = tmp_path / "kaputt.docx"
    path.write_bytes(b"PK\x03\x04 broken")
    with pytest.raises(PermanentError, match="beschädigt"):
        render.office_precheck(str(path), "docx")


def test_office_encrypted(tmp_path):  # AK-15
    path = tmp_path / "geheim.pptx"
    path.write_bytes(render.OLE_MAGIC + b"\x00" * 100 + render.ENCRYPTED_PACKAGE + b"\x00" * 100)
    with pytest.raises(PermanentError, match="passwortgeschützt"):
        render.office_precheck(str(path), "pptx")


def test_odf_encrypted(tmp_path):
    path = tmp_path / "geheim.odp"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("mimetype", "application/vnd.oasis.opendocument.presentation")
        z.writestr("META-INF/manifest.xml", "<manifest><encryption-data/></manifest>")
    with pytest.raises(PermanentError, match="passwortgeschützt"):
        render.office_precheck(str(path), "odp")


def _zip(path, files):
    with zipfile.ZipFile(path, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return str(path)


ODT = {"mimetype": "application/vnd.oasis.opendocument.text"}


def test_office_extension_of_other_family(tmp_path):
    # new format with an old extension and the other way round: accepted, LibreOffice reads the content
    render.office_precheck(_zip(tmp_path / "odt.doc", ODT), "doc")
    render.office_precheck(_zip(tmp_path / "xlsx.xls", {"[Content_Types].xml": "<Types/>"}), "xls")
    old = tmp_path / "word.docx"
    old.write_bytes(render.OLE_MAGIC + b"\x00" * 100 + "WordDocument".encode("utf-16-le") + b"\x00" * 100)
    render.office_precheck(str(old), "docx")


def test_office_other_family_still_rejects(tmp_path):
    full = open(_zip(tmp_path / "full.odt", ODT), "rb").read()
    (tmp_path / "cut.doc").write_bytes(full[:-30])
    (tmp_path / "ole.docx").write_bytes(render.OLE_MAGIC + b"\x00" * 200)
    _zip(tmp_path / "any.doc", {"a.txt": "x"})
    for name in ("cut.doc", "any.doc", "ole.docx"):
        with pytest.raises(PermanentError, match="keine gültige"):
            render.office_precheck(str(tmp_path / name), name.rsplit(".", 1)[1])
    enc = _zip(tmp_path / "enc.doc", {**ODT, "META-INF/manifest.xml": "<manifest><encryption-data/></manifest>"})
    with pytest.raises(PermanentError, match="passwortgeschützt"):
        render.office_precheck(enc, "doc")


def test_main_exit_codes(tmp_path, capsys):
    import json

    job = tmp_path / "job.json"
    job.write_text(json.dumps({"way": PDF, "input": str(tmp_path / "fehlt.pdf"), "output": str(tmp_path / "o.jpg")}))
    assert render.main(["render", str(job)]) == 4  # original not readable: transient
    bad = tmp_path / "x.pdf"
    bad.write_bytes(b"nope")
    job.write_text(json.dumps({"way": PDF, "input": str(bad), "output": str(tmp_path / "o.jpg")}))
    assert render.main(["render", str(job)]) == 3
    assert "kein PDF" in capsys.readouterr().out


def test_16bit_grey_png(tmp_path):
    path = tmp_path / "grau16.png"
    Image.new("I;16", (40, 40), 40000).save(path)
    c = colour(run(tmp_path, way=IMAGE, input=str(path)), (0, 0, 400, 400))
    assert near(c, (156, 156, 156), 10)


def test_pdf_password_list(tmp_path):  # PROJ-155 AK-14
    path = make_pdf(tmp_path / "geheim.pdf", password="Pässwörd")
    img = run(tmp_path, way=PDF, input=path, passwords=[[1, "X"], [2, "Pässwörd"]])
    assert colour(img, (100, 100, 300, 300))[0] > 200  # first page (red) is rendered
    assert (tmp_path / "out.jpg.pw").read_text() == "2"
    with pytest.raises(PermanentError) as e:
        run(tmp_path, way=PDF, input=path, passwords=[[1, "X"]])
    assert str(e.value) == "PDF ist passwortgeschützt"
