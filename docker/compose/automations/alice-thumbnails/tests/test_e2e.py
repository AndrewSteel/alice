"""End to end: the real register code (alice-source-registry, loaded in-process) with a throwaway PostgreSQL
(incl. the PROJ-126 migration) and a temporary git repo; the thumbnail worker talks to it over its HTTP
interface and renders with the real renderer in child processes into a temporary storage folder.
Skipped without TEST_POSTGRES_DSN (scripts/test-services.sh sets it)."""
import asyncio
import importlib.util
import os
import pathlib
import subprocess
import sys
from datetime import datetime, timezone

import httpx
import pytest

from app.registry import RegistryClient
from app.runner import Runner
from app.storage import Storage
from app.store import Store
from app.worker import Thumbnailer

from .conftest import BLUE, RED, FakeRenderer, colour, make_image, make_pdf, near, thumb

DSN = os.environ.get("TEST_POSTGRES_DSN")
ROOT = pathlib.Path(__file__).resolve().parents[5]
REGISTRY_DIR = ROOT / "docker" / "compose" / "automations" / "alice-source-registry" / "app"
MIGRATION = ROOT / "sql" / "migrations" / "2026-11-30_PROJ-126_thumbnails.sql"
NOV = datetime(2026, 11, 5, 10, 0, tzinfo=timezone.utc)
MAIL = "**Von:** Erika <erika@example.invalid>  \n**Datum:** 05.11.2026 10:00\n\nHallo Max,\n\nanbei die Unterlagen.\n"


def _load_registry():
    if "registry_app" not in sys.modules:
        spec = importlib.util.spec_from_file_location("registry_app", REGISTRY_DIR / "__init__.py",
                                                      submodule_search_locations=[str(REGISTRY_DIR)])
        mod = importlib.util.module_from_spec(spec)
        sys.modules["registry_app"] = mod
        spec.loader.exec_module(mod)
    import registry_app.config as rconfig
    import registry_app.main as rmain
    import registry_app.service as rservice
    return rmain, rconfig, rservice


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), "-c", "safe.directory=*", *args], capture_output=True,
                          text=True, check=True).stdout


class Env:
    pass


@pytest.fixture
async def env(tmp_path, settings, nas):
    if not DSN:
        pytest.skip("TEST_POSTGRES_DSN not set")
    import asyncpg

    rmain, rconfig, rservice = _load_registry()
    pool = await asyncpg.create_pool(dsn=DSN, min_size=1, max_size=10)
    async with pool.acquire() as con:
        await con.execute(MIGRATION.read_text())  # idempotent on top of init-schema.sql
        await con.execute(MIGRATION.read_text())
        await con.execute("TRUNCATE alice.sources, alice.pdf_passwords CASCADE")
        await con.execute("TRUNCATE alice.thumbnail_state")
    repo = tmp_path / "sot"
    repo.mkdir()
    reg = rservice.Registry(rconfig.Settings(repo_path=str(repo), postgres_dsn=DSN), pool, None)
    await reg.startup()
    rmain.app.state.reg = reg
    http = httpx.AsyncClient(transport=httpx.ASGITransport(app=rmain.app), base_url="http://registry")

    e = Env()
    e.reg, e.repo, e.pool, e.nas, e.settings = reg, repo, pool, nas, settings
    e.client = RegistryClient("http://registry", client=http)
    e.storage = Storage(settings.storage_dir)
    e.counter = 0

    def worker(renderer=None):
        return Thumbnailer(settings, e.client, Store(pool), e.storage, renderer or Runner(60, 2000))

    async def register(name, kind="document", path=None, maker=None, **kw):
        e.counter += 1
        path = path or nas / name
        if maker:
            maker(path)
        elif not os.path.exists(path):
            pathlib.Path(path).write_bytes(b"x")
        res = await reg.register(kind=kind, hash=f"sha256:{e.counter:064x}", title=name, location={"path": str(path)},
                                 size=1, modified=NOV, captured=NOV, complete=True, **kw)
        return res["id"]

    async def mail(subject="Unterlagen", content=MAIL, n="m"):
        sid = (await reg.register(kind="email", hash="mid:" + n * 16, title=subject,
                                  location={"mailbox": "inbox", "message_id": f"<{n}@example.invalid>"},
                                  captured=NOV))["id"]
        await reg.write_document(sid, stage="extract", fields={"title": subject, "category": "Wichtig"},
                                 content=content)
        return sid

    e.worker, e.register, e.mail = worker, register, mail
    e.w = worker()
    yield e
    await http.aclose()
    await pool.close()


async def run_all(w, rounds=40):
    for _ in range(rounds):
        n = await w.step()
        await w.wait_idle()
        if n == 0 and not w.active:
            return


async def stage(e, sid):
    return (await e.reg.get_source(sid))["stages"]["thumbnail"]


def file_of(e, sid):
    return os.path.join(e.settings.storage_dir, f"{sid}.jpg")


async def hand_edit(e, sid, old, new):
    path = e.repo / (await e.reg.get_source(sid))["path"]
    text = path.read_text()
    assert old in text
    path.write_text(text.replace(old, new))
    await e.reg.scan()


# ---------------------------------------------------------------- flow and scope
async def test_document_image_mail_attachment(env):  # AK-1, AK-11, AK-13
    pdf = await env.register("brief.pdf", maker=make_pdf)
    img = await env.register("foto.jpg", kind="image", maker=make_image)
    mail = await env.mail()
    att = await env.register("anhang.pdf", path=env.nas / "anhang.pdf", maker=lambda p: make_pdf(p, ((BLUE,),)),
                             parents=[mail])
    await run_all(env.w)
    for sid in (pdf, img, mail, att):
        assert (await stage(env, sid))["state"] == "done", sid
        t = thumb(file_of(env, sid))
        assert t.size == (400, 400) and t.format == "JPEG"
    assert near(colour(thumb(file_of(env, pdf)), (0, 0, 400, 400)), RED)
    assert near(colour(thumb(file_of(env, att)), (0, 0, 400, 400)), BLUE)
    assert sorted(env.storage.files()) == sorted(f"{s}.jpg" for s in (pdf, img, mail, att))


async def test_repo_unchanged(env):  # AK-5
    sid = await env.register("brief.pdf", maker=make_pdf)
    mail = await env.mail()
    head, status = git(env.repo, "rev-parse", "HEAD"), git(env.repo, "status", "--porcelain")
    await run_all(env.w)
    assert (await stage(env, sid))["state"] == "done" and (await stage(env, mail))["state"] == "done"
    assert git(env.repo, "rev-parse", "HEAD") == head and git(env.repo, "status", "--porcelain") == status
    assert not [p for p in env.repo.rglob("*") if p.suffix == ".jpg"]


async def test_audio_video_skipped(env):  # AK-2
    a = await env.register("lied.mp3", kind="audio")
    v = await env.register("film.mp4", kind="video")
    await run_all(env.w)
    assert (await stage(env, a))["state"] == "skipped" and (await stage(env, v))["state"] == "skipped"
    assert env.storage.files() == []


async def test_deleted_source_not_claimed(env):  # AK-3
    sid = await env.register("weg.pdf", maker=make_pdf)
    await env.reg.remove_location(sid, {"path": str(env.nas / "weg.pdf")})
    assert (await env.reg.get_source(sid))["deleted"]
    await run_all(env.w)
    assert (await stage(env, sid))["state"] == "pending" and env.storage.files() == []


async def test_two_instances(env):  # AK-4
    r1, r2 = FakeRenderer(), FakeRenderer()
    r1.delay = r2.delay = 0.02
    w1, w2 = env.worker(r1), env.worker(r2)
    ids = [await env.register(f"d{i}.pdf") for i in range(8)]
    await asyncio.gather(run_all(w1), run_all(w2))
    assert len(r1.jobs) + len(r2.jobs) == 8
    assert sorted(j["input"] for j in r1.jobs + r2.jobs) == sorted(str(env.nas / f"d{i}.pdf") for i in range(8))
    for sid in ids:
        assert (await stage(env, sid))["state"] == "done"


async def test_new_before_backlog(env):  # AK-22
    old = [await env.register(f"alt{i}.pdf") for i in range(5)]
    r = FakeRenderer()
    w = env.worker(r)
    w.s.concurrency = 1
    await w.boundary()  # first start: everything so far is the backlog
    await asyncio.sleep(0.02)
    new = await env.register("neu.pdf")
    await w.step()
    await w.wait_idle()
    assert r.jobs[0]["input"].endswith("neu.pdf")
    assert (await stage(env, new))["state"] == "done"
    assert [(await stage(env, s))["state"] for s in old] == ["pending"] * 5
    await run_all(w)
    assert [(await stage(env, s))["state"] for s in old] == ["done"] * 5


# ---------------------------------------------------------------- errors
async def test_unsupported_extension_permanent(env):  # AK-14
    sid = await env.register("plan.xyz")
    await run_all(env.w)
    st = await stage(env, sid)
    assert st["state"] == "failed_permanent" and st["last_error"] == "Format nicht unterstützt (.xyz)"
    assert env.storage.files() == []


async def test_password_pdf_and_broken_image(env):  # AK-15
    pdf = await env.register("geheim.pdf", maker=lambda p: make_pdf(p, password="geheim"))
    img = await env.register("kaputt.jpg", kind="image")
    await run_all(env.w)
    a, b = await stage(env, pdf), await stage(env, img)
    assert a["state"] == "failed_permanent" and a["last_error"] == "PDF ist passwortgeschützt" and a["attempts"] == 1
    assert b["state"] == "failed_permanent" and "Bild ist beschädigt" in b["last_error"]
    assert env.storage.files() == []


async def test_timeout_then_permanent_after_five(env):  # AK-16, AK-17
    sid = await env.register("haengt.pdf", maker=make_pdf)
    fast = await env.register("schnell.pdf", maker=make_pdf)
    r = FakeRenderer()

    async def slow_or_fast(job):
        if job["input"].endswith("haengt.pdf"):
            from app.errors import TransientError
            raise TransientError("Zeitüberschreitung bei der Erstellung (Grenze 1 s)")
        return await FakeRenderer.__call__(r, job)
    w = env.worker(slow_or_fast)
    await run_all(w)
    st = await stage(env, sid)
    assert st["state"] == "failed" and st["next_retry_at"] and st["attempts"] == 1
    assert (await stage(env, fast))["state"] == "done"
    for attempt in range(2, 6):
        async with env.pool.acquire() as con:
            await con.execute("UPDATE alice.source_stages SET next_retry_at = NOW() - interval '1 second' "
                              "WHERE source_id = $1 AND stage = 'thumbnail'", sid)
        await run_all(w)
        assert (await stage(env, sid))["attempts"] == attempt
    st = await stage(env, sid)
    assert st["state"] == "failed_permanent" and "Zeitüberschreitung" in st["last_error"]


async def test_missing_original_no_failed_attempt(env):  # AK-18
    sid = await env.register("da.pdf", maker=make_pdf)
    os.unlink(env.nas / "da.pdf")
    await run_all(env.w)
    st = await stage(env, sid)
    assert st["state"] == "pending" and st["attempts"] == 0 and not st["last_error"]


async def test_retry_after_permanent(env):  # AK-20
    path = env.nas / "spaeter.pdf"
    sid = await env.register("spaeter.pdf", path=path, maker=lambda p: p.write_bytes(b"kaputt"))
    await run_all(env.w)
    assert (await stage(env, sid))["state"] == "failed_permanent"
    make_pdf(path)  # cause fixed
    await env.reg.retry(sid, "thumbnail")
    await run_all(env.w)
    assert (await stage(env, sid))["state"] == "done" and os.path.exists(file_of(env, sid))


# ---------------------------------------------------------------- re-rendering and deletion
async def test_mail_subject_and_text_by_hand(env):  # AK-25, AK-26
    sid = await env.mail(subject="Alter Betreff")
    await run_all(env.w)
    first = open(file_of(env, sid), "rb").read()
    await hand_edit(env, sid, "category: Wichtig", "category: Werbung")  # AK-26
    assert (await stage(env, sid))["state"] == "done"
    await hand_edit(env, sid, "title: Alter Betreff", "title: Neuer Betreff")  # AK-25
    assert (await stage(env, sid))["state"] == "pending"
    await run_all(env.w)
    second = open(file_of(env, sid), "rb").read()
    assert (await stage(env, sid))["state"] == "done" and second != first
    await hand_edit(env, sid, "anbei die Unterlagen.", "anbei die korrigierten Unterlagen und noch viel mehr Text.")
    assert (await stage(env, sid))["state"] == "pending"
    await run_all(env.w)
    assert open(file_of(env, sid), "rb").read() != second


async def test_document_location_change_keeps_thumbnail(env):  # AK-27
    sid = await env.register("brief.pdf", maker=make_pdf)
    await run_all(env.w)
    before = os.stat(file_of(env, sid)).st_mtime_ns
    # further location (same content), move/rename: only locations change
    await env.reg.register(kind="document", hash="sha256:" + f"{1:064x}", title="kopie.pdf",
                           location={"path": str(env.nas / "kopie.pdf")}, size=1, modified=NOV, captured=NOV,
                           complete=True)
    await env.reg.remove_location(sid, {"path": str(env.nas / "brief.pdf")})
    # classification writes a title and the extraction a content part: no new thumbnail for documents
    await env.reg.write_document(sid, stage="classify", fields={"title": "2026-11-05 Rechnung"}, content="Text")
    assert (await stage(env, sid))["state"] == "done"
    await run_all(env.w)
    assert os.stat(file_of(env, sid)).st_mtime_ns == before and env.storage.files() == [f"{sid}.jpg"]


async def test_rebuild_replaces(env):  # AK-28
    path = env.nas / "neu.pdf"
    sid = await env.register("neu.pdf", path=path, maker=make_pdf)
    await run_all(env.w)
    assert near(colour(thumb(file_of(env, sid)), (0, 0, 400, 400)), RED)
    make_pdf(path, pages=((BLUE,),))  # stands for a changed rendering (e.g. a new renderer version)
    async with env.pool.acquire() as con:
        run = await con.fetchval("INSERT INTO alice.rebuild_runs (start_stage, started_by) VALUES ('thumbnail', "
                                 "'test') RETURNING id")
    await env.reg.release_rebuild(run, [{"id": sid, "stages": ["thumbnail"]}])
    assert (await stage(env, sid))["state"] == "pending"
    await run_all(env.w)
    assert (await stage(env, sid))["state"] == "done"
    assert env.storage.files() == [f"{sid}.jpg"]
    assert near(colour(thumb(file_of(env, sid)), (0, 0, 400, 400)), BLUE)


async def test_deleted_keeps_thumbnail_and_reappears(env):  # AK-29
    sid = await env.register("foto.jpg", kind="image", maker=make_image)
    await run_all(env.w)
    await env.reg.remove_location(sid, {"path": str(env.nas / "foto.jpg")})
    assert (await env.reg.get_source(sid))["deleted"] and os.path.exists(file_of(env, sid))
    await env.reg.register(kind="image", hash="sha256:" + f"{1:064x}", title="foto.jpg",
                           location={"path": str(env.nas / "foto.jpg")}, size=1, modified=NOV, captured=NOV,
                           complete=True)
    assert not (await env.reg.get_source(sid))["deleted"]
    assert (await stage(env, sid))["state"] == "done" and os.path.exists(file_of(env, sid))


async def test_password_pdf_decrypted(env):  # PROJ-155 AK-14, AK-15, AK-16
    from cryptography.fernet import Fernet

    env.reg.s.pdf_password_key = Fernet.generate_key().decode()
    async with env.pool.acquire() as con:
        await con.execute("TRUNCATE alice.pdf_passwords CASCADE")
    ok = await env.register("bank.pdf", maker=lambda p: make_pdf(p, password="Zq9-pw"))
    other = await env.register("fremd.pdf", maker=lambda p: make_pdf(p, password="nope"))
    await run_all(env.w)
    assert (await stage(env, ok))["state"] == "failed_permanent"  # empty list
    await env.reg.pdf_pw_create("unused", None, "Anna")
    await env.reg.pdf_pw_create("Zq9-pw", "Bank", "Anna")
    await run_all(env.w)
    a, b = await stage(env, ok), await stage(env, other)
    assert a["state"] == "done"
    assert b["state"] == "failed_permanent" and b["last_error"] == "PDF ist passwortgeschützt"
    counts = {i["label"]: i["decrypted_count"] for i in (await env.reg.pdf_pw_list())["items"]}
    assert counts == {None: 0, "Bank": 1}
    assert len(env.storage.files()) == 1
