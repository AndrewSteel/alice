"""PROJ-117 extension: orientation and script per OCR page, Chinese/Cyrillic text layers, one-time re-read."""
import io

import pymupdf
import pytest
from PIL import Image

from app.config import Settings
from app.errors import TransientError
from app.extractor import Extractor
from app.ocr import TesseractOcr, parse_osd
from app.reread import MARKER, Reread
from app.text import clean_ocr_text, detect_language, text_layer_usable

from .conftest import FakeOcr, FakeRegistry, make_pdf, write

ZH = "这是一份关于住房租赁合同的中文文件，请仔细阅读下列条款并在期限内书面答复出租人，逾期视为同意。" * 3
OSD = ("Page number: 0\nOrientation in degrees: {deg}\nRotate: {rot}\nOrientation confidence: {oc}\n"
       "Script: {script}\nScript confidence: {sc}\n")


def png(width=40, height=20) -> bytes:
    img = Image.new("RGB", (width, height), "white")
    out = io.BytesIO()
    img.save(out, format="PNG")
    return out.getvalue()


class FakeTesseract(TesseractOcr):
    """Replaces the process calls; records what the OCR got (image size, languages)."""

    def __init__(self, osd_by_page: dict, **kw):
        super().__init__(**kw)
        self.osd_by_page = osd_by_page
        self.reads: list[tuple[int, str, tuple]] = []
        self.texts = None  # {page: (unrotated, rotated) | Exception for the second reading}; None: the same text for every position

    def _run(self, args, data, timeout, page, what):
        if "osd" in args:
            osd = self.osd_by_page.get(page)
            if osd == "timeout":
                raise TransientError("Zeitüberschreitung bei der Ausrichtungserkennung")
            if osd is None:
                return 1, b"", b"Too few characters"
            return 0, osd.encode(), b""
        size = Image.open(io.BytesIO(data)).size
        self.reads.append((page, args[args.index("-l") + 1], size))
        if self.texts is not None:
            n = sum(1 for r in self.reads if r[0] == page) - 1  # 0: unrotated, 1: rotated
            tx = self.texts[page]
            if isinstance(tx, Exception):
                if n == 1:
                    raise tx
                tx = ("Rechnung für die Lieferung", "")
            return 0, tx[n].encode(), b""
        return 0, f"Text {page}".encode(), b""


def osd(rot=0, oc=10.0, script="Latin", sc=10.0):
    return OSD.format(deg=(360 - rot) % 360, rot=rot, oc=oc, script=script, sc=sc)


def test_parse_osd():
    assert parse_osd(osd(90, 12.5, "Han", 3.5)) == {"rotate": 90.0, "orientation_confidence": 12.5,
                                                    "script": "Han", "script_confidence": 3.5}


GOOD = "Dies ist eine Rechnung über die gelieferte Ware mit allen Angaben zur Zahlung"
SALAD = "xkq ptzv wrhbn lkjhgfd qwrtzp x y z bcdfg hjklm npqrst vwxz qq jj kk"


def test_rotated_pages_are_read_in_both_positions_each_page():  # AK-58, AK-46
    t = FakeTesseract({1: osd(0), 2: osd(90), 3: osd(180), 4: osd(270)})
    t.texts = {p: (SALAD, GOOD) for p in (1, 2, 3, 4)}
    assert [t(png(40, 20), p) for p in (1, 2, 3, 4)] == [SALAD, GOOD, GOOD, GOOD]  # page 1: no suggestion
    sizes = {}
    for p, _, size in t.reads:
        sizes.setdefault(p, []).append(size)
    assert sizes == {1: [(40, 20)], 2: [(40, 20), (20, 40)], 3: [(40, 20)] * 2, 4: [(40, 20), (20, 40)]}


@pytest.mark.parametrize("rot", [90, 180, 270])
@pytest.mark.parametrize("oc", [2.5, 15.0])
def test_false_rotation_keeps_unrotated_text(rot, oc):  # AK-57, EC-21
    t = FakeTesseract({1: osd(rot, oc=oc)})
    t.texts = {1: (GOOD, SALAD)}
    assert t(png(), 1) == GOOD


def test_equal_or_no_readable_text_keeps_unrotated():  # AK-59
    for a, b in [(GOOD, GOOD), (SALAD, SALAD), ("", ""), (GOOD, GOOD + " Mehr")]:
        t = FakeTesseract({1: osd(90)})
        t.texts = {1: (a, b)}
        assert t(png(), 1) == a


def test_words_count_not_characters():  # AK-60
    t = FakeTesseract({1: osd(90)})
    t.texts = {1: (SALAD * 5, GOOD)}
    assert t(png(), 1) == GOOD
    t = FakeTesseract({1: osd(90, script="Han")})
    t.texts = {1: ("lkj qwr " * 40, ZH[:40])}
    assert t(png(), 1) == ZH[:40]


def test_no_suggestion_or_unsure_reads_once():  # AK-61
    t = FakeTesseract({1: osd(0), 2: osd(90, oc=0.5), 3: None})
    t.texts = {p: (GOOD, SALAD) for p in (1, 2, 3)}
    for p in (1, 2, 3):
        t(png(), p)
    assert [p for p, _, _ in t.reads] == [1, 2, 3]


@pytest.mark.parametrize("failure", [TransientError("Zeitüberschreitung"), RuntimeError("boom")])
def test_failed_second_reading_keeps_unrotated(failure):  # AK-62
    t = FakeTesseract({1: osd(90)})
    t.texts = {1: failure}
    assert t(png(), 1) == "Rechnung für die Lieferung"


def test_rotate_png_direction():
    img = Image.new("RGB", (4, 2), "white")
    img.putpixel((0, 0), (255, 0, 0))  # top left
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    out = Image.open(io.BytesIO(TesseractOcr.rotate_png(buf.getvalue(), 90)))  # 90° clockwise
    assert out.size == (2, 4) and out.getpixel((1, 0)) == (255, 0, 0)  # top left → top right


@pytest.mark.parametrize("detected", [None, "timeout", osd(90, oc=0.5), osd(90, oc=0.5, script="Han", sc=0.1)])
def test_unsure_or_failed_detection_reads_unrotated(detected):  # AK-47
    t = FakeTesseract({1: detected})
    assert t(png(40, 20), 1) == "Text 1"
    assert t.reads == [(1, "deu+eng", (40, 20))]


def test_languages_per_page():  # AK-50, EC-19
    t = FakeTesseract({1: osd(0, script="Latin"), 2: osd(0, script="Han"), 3: osd(0, script="Han", sc=0.2)})
    for p in (1, 2, 3):
        t(png(), p)
    assert [(p, lang) for p, lang, _ in t.reads] == [(1, "deu+eng"), (2, "chi_sim+deu+eng"), (3, "deu+eng")]


def test_ocr_timeout_is_transient(monkeypatch):
    t = FakeTesseract({1: osd(0)}, timeout=0.0)
    with pytest.raises(TransientError, match="Zeitüberschreitung"):
        t(png(), 1)


def test_pdf_pages_get_individual_ocr_call(tmp_path, settings):  # AK-46 through the PDF reader
    ocr = FakeOcr()
    path = make_pdf(tmp_path / "s.pdf", [("scan",)] * 3)
    r = Extractor(settings, ocr=ocr).extract(path)
    assert ocr.calls == [1, 2, 3] and r.ocr_pages == [1, 2, 3]


# ---------------------------------------------------------------- script and text layer
def test_chinese_ocr_text_is_kept_and_language_zh():  # AK-49
    raw = " ".join(ZH[:30]) + "\nStadtwerke Musterstadt GmbH\n" + " ".join(ZH[30:])
    text = clean_ocr_text(raw)
    assert ZH[:30] in text and "Stadtwerke Musterstadt" in text and ZH[30:] in text
    assert detect_language(text, 100) == "zh"


def test_chinese_and_cyrillic_text_layer_usable():  # AK-51
    assert text_layer_usable(ZH, 10, 0.6)
    assert text_layer_usable("Договор аренды квартиры между сторонами заключён на один год", 10, 0.6)


def test_chinese_text_layer_taken_without_ocr(tmp_path, settings):  # AK-51
    doc = pymupdf.open()
    doc.new_page().insert_text((40, 80), ZH[:40], fontname="china-s", fontsize=12)
    doc.new_page().insert_text((40, 80), "Договор аренды квартиры заключён на один год", fontname="china-s",
                               fontsize=12)
    path = str(tmp_path / "zh.pdf")
    doc.save(path)
    ocr = FakeOcr()
    r = Extractor(settings, ocr=ocr).extract(path)
    assert ocr.calls == [] and r.method == "text" and r.ocr_pages == []
    assert ZH[:40] in r.markdown() and "Договор аренды" in r.markdown()


@pytest.mark.parametrize("garbage", ["\ue000\ue001\ue002 \uf8ff\uf8fe \ufffd\ufffd\ufffd ■■■ ▲▲▲ ★★★ ☎☎☎ ✓✓✓",
                                     "\u2022\u25a0\u25a1 \u2600\u2601\u2602 \u2190\u2191\u2192 \u2660\u2663"])
def test_symbol_text_layer_goes_to_ocr(garbage):  # AK-52
    assert not text_layer_usable(garbage, 10, 0.6)


def test_pdf_without_words_in_text_layer_goes_to_ocr(tmp_path, settings):  # AK-52, EC-1
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((40, 80), "\u25a0\u25a0\u25a0\u25a0 \u2605\u2605\u2605\u2605 \u260e\u260e\u260e\u260e \u2713\u2713\u2713",
                     fontname="china-s", fontsize=12)
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 60, 60), False)
    pix.clear_with(180)
    page.insert_image(pymupdf.Rect(50, 300, 300, 550), stream=pix.tobytes("png"))
    path = str(tmp_path / "sym.pdf")
    doc.save(path)
    ocr = FakeOcr()
    r = Extractor(settings, ocr=ocr).extract(path)
    assert ocr.calls == [1] and r.ocr_pages == [1]


# ---------------------------------------------------------------- one-time re-read (AK-53, AK-54)
class FakeCon:
    def __init__(self, db):
        self.db = db

    async def execute(self, sql, *args):
        if "COALESCE" in sql:  # supersedes the first re-read
            return
        if sql.startswith("INSERT"):
            self.db.marker = {"cursor": None, "done_at": None}
        elif "SET cursor" in sql:
            self.db.marker["cursor"] = args[1]
        elif "SET done_at" in sql:
            self.db.marker["done_at"] = "now"

    async def fetchrow(self, sql, *args):
        return self.db.marker

    async def fetch(self, sql, cursor, limit):
        rows = [sid for sid in sorted(self.db.done) if cursor is None or sid > cursor][:limit]
        return [{"source_id": s} for s in rows]


class FakePool:
    def __init__(self, done):
        self.done = done
        self.marker = None

    def acquire(self):
        pool = self

        class Ctx:
            async def __aenter__(self):
                return FakeCon(pool)

            async def __aexit__(self, *a):
                return False

        return Ctx()


class RereadRegistry(FakeRegistry):
    def __init__(self, docs):
        super().__init__()
        self.docs = docs
        self.released: list[tuple[int, list]] = []

    async def read_document(self, sid):
        from app.registry import RegistryConflict

        if self.docs[sid] == "locked":
            raise RegistryConflict("locked")
        return {"frontmatter": self.docs[sid]}

    async def release_rebuild(self, run, items):
        self.released.append((run, items))
        return {}


def fm(method, manual=()):
    return {"extraction": {"method": method}, "manual": list(manual)}


async def test_reread_releases_only_ocr_and_mixed(settings):  # AK-53
    docs = {"a": fm("ocr"), "b": fm("mixed"), "c": fm("text"), "d": fm("ocr", ["content"]), "e": "locked",
            "f": fm("ocr", ["title"]), "g": {}}
    registry = RereadRegistry(docs)
    settings.reread_page = 3
    pool = FakePool(set(docs))  # deleted and failed_permanent sources are not in the query result
    r = Reread(settings, registry, pool)
    await r.once()
    ids = [i["id"] for _, items in registry.released for i in items]
    assert ids == ["a", "b", "f"] and r.state == "done"
    assert all(run == registry.released[0][0] and items[0]["stages"] == ["extract"] for run, items in registry.released)
    # the second start releases nothing again
    registry.released.clear()
    r2 = Reread(settings, registry, pool)
    await r2.once()
    assert registry.released == [] and r2.state == "done"


async def test_second_reread_runs_although_first_is_done(settings):  # AK-63
    """The marker of the first re-read does not stop the second one (other marker name)."""
    assert MARKER != "reread_ocr_orientation"
    registry = RereadRegistry({"a": fm("ocr")})
    r = Reread(settings, registry, FakePool({"a"}))  # no marker of the second re-read yet
    await r.once()
    assert [i["id"] for _, items in registry.released for i in items] == ["a"]


async def test_reread_resumes_after_interruption(settings):  # AK-53
    docs = {"a": fm("ocr"), "b": fm("ocr"), "c": fm("ocr")}
    registry = RereadRegistry(docs)
    settings.reread_page = 2
    pool = FakePool(set(docs))
    pool.marker = {"cursor": "b", "done_at": None}  # interrupted after the first portion
    await Reread(settings, registry, pool).once()
    assert [i["id"] for _, items in registry.released for i in items] == ["c"]


async def test_flagged_work_is_written_in_batch_commits(settings, registry, extractor, nas):  # AK-53
    from app.worker import Worker

    path = make_pdf(nas / "share" / "a.pdf", ["Text " * 10])
    registry.add("src000000001", [path])
    orig = registry.claim

    async def claim(limit):
        res = await orig(limit)
        for it in res["items"]:
            it["rebuild"] = True
        return res

    registry.claim = claim
    w = Worker(settings, registry, extractor)
    await w.step()
    await w.wait_idle()
    assert registry.written["src000000001"]["batch"] is True
