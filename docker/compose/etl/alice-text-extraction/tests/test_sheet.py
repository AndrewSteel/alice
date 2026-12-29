"""PROJ-181: sheet music recognition: selection, details, content part, errors (model = OpenAI-compatible mock)."""
import base64
import json
import logging

import httpx
import pymupdf
import pytest

from app.sheet import content as sc
from app.sheet.readable import is_readable
from app.sheet.service import SheetMusic
from app.sheet.vision import SheetVision, read_verdict
from app.worker import Worker

from .conftest import FakeOcr, drain, make_pdf, write
from .test_formats import DE, EN

SALAD = "ǀ ♪ ſ ¦ ı ~ ^ ˜ jj J) ß ; ] 1 | ' ı ı ſ ¬ ¦ ~ ^ ˘ ˙ ǀ ǀ ſ"
PREFACE = ("Dieses Heft enthält eine Auswahl der schönsten Lieder, die wir für Sie zusammengestellt haben und "
           "die sich auch für den Unterricht gut eignen, wie sie in der Schule oft gesungen werden.")
SHEET = {"is_sheet_music": True, "title": "Im Abendrot", "composer": "Franz Schubert"}


class Gateway:
    """Mock of alice-llm-gateway: counts calls, keeps the requests, answers with `answer` (dict, str or exception)."""

    def __init__(self, answer=SHEET):
        self.answer, self.requests = answer, []

    def handler(self, request: httpx.Request):
        self.requests.append(request)
        if isinstance(self.answer, Exception):
            raise self.answer
        a = self.answer(len(self.requests)) if callable(self.answer) else self.answer
        text = a if isinstance(a, str) else json.dumps(a)
        return httpx.Response(200, json={"model": "vision-x", "choices": [{"message": {"content": text},
                                                                             "finish_reason": "stop"}]})

    def vision(self):
        client = httpx.AsyncClient(transport=httpx.MockTransport(self.handler), base_url="http://gw")
        return SheetVision("http://gw", "bg-key", "vis", 5, client=client)

    @property
    def bodies(self):
        return [json.loads(r.content) for r in self.requests]


class FakeStore:
    def __init__(self):
        self.rows = {}

    async def get(self, sid):
        return self.rows.get(sid)

    async def save(self, sid, **kw):
        self.rows[sid] = {**kw, "rewritten_at": "x" if kw.get("rewritten") else None, "excluded": False}


def music_pdf(path, text="Allegro con brio. Stimme 1", font="Bravura-Text"):
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_font(fontname=font, fontbuffer=pymupdf.Font("helv").buffer)
    page.insert_text((50, 100), text, fontname=font)
    doc.save(str(path))
    doc.close()
    return str(path)


def make(settings, registry, extractor, gw, store=None):
    w = Worker(settings, registry, extractor)
    w.sheet = SheetMusic(settings, gw.vision(), store, registry, extractor, w.locate)
    return w


async def run_one(settings, registry, extractor, gw, path, store=None, sid="src000000001"):
    registry.add(sid, [path], path.rsplit("/", 1)[-1])
    w = make(settings, registry, extractor, gw, store)
    await drain(w)
    return w


# ---------------------------------------------------------------- selection (AK-1..5)
async def test_ocr_and_mixed_send_one_image(settings, registry, extractor, nas):  # AK-1, AK-9, AK-26
    for name, pages in (("scan.pdf", [("scan",), ("scan",)]), ("mix.pdf", [DE, ("scan",)])):
        gw = Gateway()
        reg = type(registry)()
        await run_one(settings, reg, extractor, gw, make_pdf(nas / "share" / name, pages))
        assert len(gw.requests) == 1
        body = gw.bodies[0]
        parts = body["messages"][0]["content"]
        images = [p for p in parts if p["type"] == "image_url"]
        assert len(images) == 1
        assert base64.b64decode(images[0]["image_url"]["url"].split(",", 1)[1]).startswith(b"\xff\xd8")
        prompt = parts[0]["text"]
        assert name in prompt and "eigenen Wissen" in prompt and "leer" in prompt and "Schmuck" in prompt
        assert body["chat_template_kwargs"] == {"enable_thinking": False}
        assert gw.requests[0].headers["authorization"] == "Bearer bg-key"


async def test_notation_font_pdf_is_shown(settings, registry, extractor, nas):  # AK-2
    gw = Gateway()
    await run_one(settings, registry, extractor, gw, music_pdf(nas / "share" / "partitur.pdf"))
    assert len(gw.requests) == 1


async def test_text_documents_not_shown(settings, registry, extractor, nas):  # AK-3
    gw = Gateway()
    await run_one(settings, registry, extractor, gw, make_pdf(nas / "share" / "t.pdf", [DE, EN]))
    await run_one(settings, registry, extractor, gw, music_pdf(nas / "share" / "w.pdf", font="Wingdings-Regular"),
                  sid="src000000002")
    await run_one(settings, registry, extractor, gw, write(nas / "share" / "n.txt", DE), sid="src000000003")
    assert gw.requests == []


async def test_scan_without_ocr_text_is_shown(settings, registry, nas):  # AK-4
    from app.extractor import Extractor

    gw = Gateway()
    ext = Extractor(settings, ocr=FakeOcr(text=""))
    await run_one(settings, registry, ext, gw, make_pdf(nas / "share" / "s.pdf", [("scan",)]))
    assert len(gw.requests) == 1
    assert "Notenblatt" in registry.written["src000000001"]["content"] or "Titel" in registry.written["src000000001"]["content"]


@pytest.mark.parametrize("answer", [{"is_sheet_music": False, "title": "x"}, {"is_sheet_music": "vielleicht"},
                                    {"title": "Irgendwas"}])
async def test_no_sheet_runs_as_before(settings, registry, extractor, nas, answer):  # AK-5
    from .conftest import FakeRegistry

    path = make_pdf(nas / "share" / "scan.pdf", [("scan",)])
    plain = FakeRegistry()
    plain.add("src000000001", [path])
    await drain(Worker(settings, plain, extractor))
    await run_one(settings, registry, extractor, Gateway(answer), path)
    assert registry.written["src000000001"] == plain.written["src000000001"]


# ---------------------------------------------------------------- details and content (AK-6..15)
async def test_details_and_content(settings, registry, nas):  # AK-6, AK-12
    from app.extractor import Extractor

    gw = Gateway({**SHEET, "lyricist": "Karl Lappe"})
    ext = Extractor(settings, ocr=FakeOcr(text=SALAD))
    await run_one(settings, registry, ext, gw, make_pdf(nas / "share" / "Scan_0012.pdf", [("scan",)]))
    wr = registry.written["src000000001"]
    assert wr["fields"]["sheet_music"] == {"detected": True, "model": "vision-x", "title": "Im Abendrot",
                                           "composer": "Franz Schubert", "lyricist": "Karl Lappe"}
    assert wr["fields"]["extraction"]["empty"] is False
    assert "- Titel: Im Abendrot" in wr["content"] and "- Komponist: Franz Schubert" in wr["content"]
    assert "Scan_0012.pdf" in wr["content"] and "ſ" not in wr["content"]


async def test_pages_readable_per_page(settings, registry, nas):  # AK-13
    from app.extractor import Extractor

    texts = {1: SALAD, 2: PREFACE, 3: SALAD}
    ocr = FakeOcr()
    ocr.text = "{n}"
    ext = Extractor(settings, ocr=lambda png, n: texts[n])
    await run_one(settings, registry, ext, Gateway(), make_pdf(nas / "share" / "h.pdf", [("scan",)] * 3))
    content = registry.written["src000000001"]["content"]
    assert "## Seite 2" in content and "Auswahl der schönsten Lieder" in content
    assert "ſ" not in content and "## Seite 3" not in content and "## Seite 1\n" not in content


@pytest.mark.parametrize("letter", [DE * 2, "这是一份关于住房租赁合同的中文文件，请仔细阅读下列条款并在期限内书面答复出租人，逾期视为同意。" * 3])
async def test_letter_keeps_text(settings, registry, nas, letter):  # AK-14
    from app.extractor import Extractor

    ext = Extractor(settings, ocr=lambda png, n: letter)
    await run_one(settings, registry, ext, Gateway(), make_pdf(nas / "share" / "brief.pdf", [("scan",)]))
    assert letter.strip() in registry.written["src000000001"]["content"]


async def test_text_layer_stays_under_details(settings, registry, extractor, nas):  # AK-15
    await run_one(settings, registry, extractor, Gateway(), music_pdf(nas / "share" / "p.pdf"))
    content = registry.written["src000000001"]["content"]
    assert content.startswith(sc.HEADING) and content.index("Allegro con brio") > content.index("Titel")


async def test_chinese_title_with_transcription(settings, registry, extractor, nas):  # AK-11
    gw = Gateway({"is_sheet_music": True, "title": "月亮代表我的心", "title_latin": "Yuèliàng dàibiǎo wǒ de xīn",
                  "composer": "Franz Schubert"})
    await run_one(settings, registry, extractor, gw, make_pdf(nas / "share" / "z.pdf", [("scan",)]))
    assert "- Titel: 月亮代表我的心 (Yuèliàng dàibiǎo wǒ de xīn)" in registry.written["src000000001"]["content"]


def test_two_file_names_listed():  # EC-12
    block = sc.angaben_block({"title": "T"}, sc.file_names([{"path": "/a/x.pdf"}, {"path": "/b/y.pdf"},
                                                             {"path": "/c/x.pdf"}]))
    assert "[x.pdf]" in block and "[y.pdf]" in block and block.count("Original:") == 2


def test_file_name_outside_original_line():  # spec "Inhaltsteil", EC-12: the search index drops `- Original:`
    block = sc.angaben_block({"title": "T"}, [("Elias.pdf", "/a/Elias.pdf"), ("y.pdf", "")])
    indexed = [ln for ln in block.splitlines() if not ln.startswith("- Original: ")]
    assert "- Dateiname: Elias.pdf" in indexed and "- Dateiname: y.pdf" in indexed


@pytest.mark.parametrize("files", [[("a [1].pdf", "/a/a [1].pdf")], [("x.pdf", "/a/x.pdf"), ("y.pdf", "/b/y.pdf")],
                                   [("z.pdf", "")]])
def test_with_file_names_equals_new_block(files):
    text = "\n\n## Seite 2\n\nVorwort\n- Original: [nicht.pdf](</a/nicht.pdf>)"
    new = sc.angaben_block({"title": "T", "composer": "K"}, files)
    old = "\n".join(ln for ln in new.splitlines() if not ln.startswith("- Dateiname: "))
    for tail in ("", "\n", text):
        assert sc.with_file_names(old + tail) == new + tail
        assert sc.with_file_names(new + tail) == new + tail  # repeatable
    assert sc.with_file_names("Brief\n\n" + old) == "Brief\n\n" + old  # no details block on top


def test_title_rules():  # AK-7, AK-8
    assert sc.title_text({"title": "T", "performer": "Duo"}, "f.pdf") == "Notenblatt T – Duo"
    assert sc.title_text({"title": "T"}, "f.pdf") == "Notenblatt T"
    assert sc.title_text({}, "Scan_0012.pdf") == "Notenblatt Scan_0012"


def test_readable():
    assert is_readable(PREFACE) and not is_readable(SALAD) and not is_readable("")


def test_verdict_only_explicit_true():
    assert read_verdict({"is_sheet_music": True, "title": "-", "composer": "unbekannt"}, "m").info == {}
    assert not read_verdict({"is_sheet_music": "unklar"}, "m").sheet


# ---------------------------------------------------------------- errors (AK-27, AK-28)
async def test_gateway_down_waits_without_attempt(settings, registry, extractor, nas):  # AK-27
    gw = Gateway(httpx.ConnectError("down"))
    path = make_pdf(nas / "share" / "s.pdf", [("scan",)])
    registry.add("src000000001", [path])
    w = make(settings, registry, extractor, gw)
    await w.step()
    await w.wait_idle()
    calls = [c[0] for c in registry.calls if c[0] != "claim"]
    assert calls == ["release"] and "src000000001" not in registry.written
    assert w.gateway_paused_until > 0 and w.health()[1]
    w.gateway_paused_until = 0
    gw.answer = SHEET
    registry.queue.append("src000000001")  # the register hands it out again
    await drain(w)
    assert registry.state["src000000001"] == "done" and "sheet_music" in registry.written["src000000001"]["fields"]


async def test_unusable_until_last_attempt(settings, registry, extractor, nas, caplog):  # AK-28
    gw = Gateway("keine Ahnung")
    path = make_pdf(nas / "share" / "s.pdf", [("scan",)])
    registry.add("src000000001", [path])
    w = make(settings, registry, extractor, gw)
    await w.step()
    await w.wait_idle()
    assert [c for c in registry.calls if c[0] == "fail"] and "src000000001" not in registry.written
    registry.add("src000000002", [path])  # a document in its last attempt
    registry.queue.clear()
    item = {"source_id": "src000000002", "token": "t", "attempts": 4}
    registry.state["src000000002"] = "running"
    registry.running += 1
    with caplog.at_level(logging.WARNING):
        await w.process(item)
    assert "sheet_music" not in registry.written["src000000002"]["fields"]
    assert "unusable until the last attempt" in caplog.text


async def test_store_row_and_excluded(settings, registry, extractor, nas):  # AK-22
    store = FakeStore()
    path = make_pdf(nas / "share" / "s.pdf", [("scan",)])
    gw = Gateway()
    await run_one(settings, registry, extractor, gw, path, store)
    assert store.rows["src000000001"]["verdict"] == "sheet" and "Im Abendrot" in store.rows["src000000001"]["new_title"]
    store.rows["src000000001"]["excluded"] = True
    reg2 = type(registry)()
    await run_one(settings, reg2, extractor, gw, path, store)
    assert len(gw.requests) == 1  # not shown again
    assert reg2.written["src000000001"]["fields"]["sheet_music"] is None  # rewritten before: cleared (AK-23)
