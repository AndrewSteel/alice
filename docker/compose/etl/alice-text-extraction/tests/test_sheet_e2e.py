"""PROJ-181 end to end: real register code + throwaway PostgreSQL + temporary git repo."""
import pytest

from app.extractor import Extractor
from app.sheet.service import SheetMusic
from app.sheet.store import Store
from app.worker import Worker

from .conftest import FakeOcr, make_pdf, write
from .test_e2e import DSN, doc, env, git, run, stage  # noqa: F401  (env is a fixture)
from .test_formats import DE
from .test_sheet import SALAD, SHEET, Gateway

pytestmark = pytest.mark.skipif(not DSN, reason="TEST_POSTGRES_DSN not set")


@pytest.fixture
def salad_extractor(settings):
    return Extractor(settings, ocr=FakeOcr(text=SALAD))


async def sheet_worker(env, settings, extractor, gw):
    store = Store(env.pool)
    await store.ensure()
    async with env.pool.acquire() as con:
        await con.execute("TRUNCATE alice.sheet_music_scan; DELETE FROM alice.text_extraction_state "
                          "WHERE name LIKE 'sheet_music%'")
    w = env.make_worker(extractor)
    w.sheet = SheetMusic(settings, gw.vision(), store, env.client, extractor, w.locate)
    return w, store


async def test_new_sheet_written_once(env, settings, salad_extractor, nas):  # AK-6, AK-17
    sid = await env.register(make_pdf(nas / "share" / "n.pdf", [("scan",)]), "n.pdf")
    gw = Gateway()
    w, store = await sheet_worker(env, settings, salad_extractor, gw)
    await run(env, w)
    d = await doc(env, sid)
    assert d["frontmatter"]["sheet_music"]["composer"] == "Franz Schubert" and "ſ" not in d["content"]
    assert (await store.get(sid))["verdict"] == "sheet"
    head = git(env.repo, "rev-parse", "HEAD")
    await env.reg.retry(sid, "extract")
    await run(env, w)
    assert git(env.repo, "rev-parse", "HEAD") == head  # same answer, no commit


async def test_manual_content_kept(env, settings, salad_extractor, nas):  # AK-10, AK-16
    sid = await env.register(make_pdf(nas / "share" / "m.pdf", [("scan",)]), "m.pdf")
    plain = env.make_worker(salad_extractor)
    await run(env, plain)
    md_file = env.repo / (await env.reg.get_source(sid))["path"]
    md_file.write_text(md_file.read_text().replace(SALAD.split()[0], "VonHand", 1))
    await env.reg.scan()
    before = (await doc(env, sid))["content"]
    w, _ = await sheet_worker(env, settings, salad_extractor, Gateway())
    await env.reg.retry(sid, "extract")
    await run(env, w)
    d = await doc(env, sid)
    assert d["content"] == before and d["frontmatter"]["sheet_music"]["detected"] is True


async def test_trial_run_list_release_exclude(env, settings, salad_extractor, nas):  # AK-19..24
    a = await env.register(make_pdf(nas / "share" / "a.pdf", [("scan",)]), "a.pdf")
    b = await env.register(make_pdf(nas / "share" / "b.pdf", [("scan",)]), "b.pdf")
    c = await env.register(write(nas / "share" / "c.txt", DE), "c.txt")
    await run(env, env.make_worker(salad_extractor))  # existing documents, extracted before PROJ-181
    gw = Gateway()
    w, store = await sheet_worker(env, settings, salad_extractor, gw)
    head = git(env.repo, "rev-parse", "HEAD")
    sheet = w.sheet
    await sheet.run_scan(lambda: True)
    assert len(gw.requests) == 2 and git(env.repo, "rev-parse", "HEAD") == head  # AK-19
    assert (await stage(env, a, "classify"))["state"] == "pending"
    lst = await sheet.listing()
    assert lst["scan"] == "done" and lst["release"] == "not_requested"
    assert lst["counts"]["sheet_music"] == 2 and lst["counts"]["candidates_checked"] == 2
    assert lst["counts"]["open"] == 0 and lst["counts"]["failed"] == 0
    item = [i for i in lst["items"] if i["id"] == a][0]
    assert item["filename"] == "a.pdf" and item["details"]["composer"] == "Franz Schubert"
    assert item["new_title"].endswith("Notenblatt Im Abendrot – Franz Schubert") and item["pages_removed"] == 1
    await sheet.run_scan(lambda: True)  # restart after completion: nothing is repeated (AK-24)
    assert len(gw.requests) == 2
    await sheet.exclude(b)
    assert await sheet.request_release() == "started"
    await sheet.run_release()
    assert len(gw.requests) == 2  # no model call (AK-21)
    assert (await doc(env, a))["frontmatter"]["sheet_music"]["detected"] is True
    assert "sheet_music" not in (await doc(env, b))["frontmatter"] and "ſ" in (await doc(env, b))["content"]
    assert (await stage(env, a, "classify"))["state"] == "pending"
    assert (await stage(env, c, "classify"))["state"] == "pending"
    # exclusion of a rewritten document: extracted normally again (AK-23)
    res = await sheet.exclude(a)
    assert res["extracted_again"] is True
    await run(env, w)
    d = await doc(env, a)
    assert d["frontmatter"]["sheet_music"] is None and "ſ" in d["content"]
    assert len(gw.requests) == 2  # excluded: never shown to the model (AK-22)


async def test_add_file_names_to_rewritten_sheets(env, settings, salad_extractor, nas):
    from app.sheet.add_file_names import add_file_names

    sid = await env.register(make_pdf(nas / "share" / "Elias.pdf", [("scan",)]), "Elias.pdf")
    w, store = await sheet_worker(env, settings, salad_extractor, Gateway())
    await run(env, w)
    d = await doc(env, sid)
    new = d["content"]
    assert "- Dateiname: Elias.pdf" in new
    old = new.replace("- Dateiname: Elias.pdf\n", "")  # as written before the fix
    await env.client.write(sid, fields={}, content=old, batch=False)
    assert (await add_file_names(settings, store, env.client, False))["changed"] == 1
    assert (await doc(env, sid))["content"] == old  # count only
    assert await add_file_names(settings, store, env.client, True) == {"changed": 1, "unchanged": 0, "failed": []}
    after = await doc(env, sid)
    assert after["content"] == new and after["frontmatter"]["sheet_music"] == d["frontmatter"]["sheet_music"]
    assert await add_file_names(settings, store, env.client, True) == {"changed": 0, "unchanged": 1, "failed": []}


async def test_release_needs_finished_trial_run(env, settings, salad_extractor, nas):  # AK-24
    w, _ = await sheet_worker(env, settings, salad_extractor, Gateway())
    assert await w.sheet.request_release() == "scan_running"


async def test_changed_original_voids_result_and_deleted_skipped(env, settings, salad_extractor, nas):  # EC-8, EC-9
    a = await env.register(make_pdf(nas / "share" / "a.pdf", [("scan",)]), "a.pdf")
    await run(env, env.make_worker(salad_extractor))
    gw = Gateway()
    w, store = await sheet_worker(env, settings, salad_extractor, gw)
    await w.sheet.run_scan(lambda: True)
    await env.reg.update_original(a, hash="sha256:" + "7" * 16, size=2, modified=None)
    await w.sheet.request_release()
    await w.sheet.run_release()
    assert "sheet_music" not in (await doc(env, a))["frontmatter"]  # old result void, nothing rewritten
