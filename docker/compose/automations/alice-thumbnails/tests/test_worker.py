"""Work loop with a register stand-in and a fake renderer: results, errors, NAS, storage, order, parallelism."""
import asyncio
import os
from datetime import timedelta

import pytest

from app.errors import PermanentError, TransientError
from app.storage import Storage
from app.worker import Thumbnailer

from .conftest import FIRST_START, FakeRegistry, FakeRenderer, FakeStore


@pytest.fixture
def reg():
    return FakeRegistry()


@pytest.fixture
def renderer():
    return FakeRenderer()


@pytest.fixture
def worker(settings, reg, renderer):
    return Thumbnailer(settings, reg, FakeStore(), Storage(settings.storage_dir), renderer)


async def run_all(w, rounds=50):
    for _ in range(rounds):
        n = await w.step()
        await w.wait_idle()
        if n == 0 and not w.active:
            return


def stored(settings):
    return sorted(os.listdir(settings.storage_dir))


def original(nas, name, data=b"x"):
    p = nas / name
    p.write_bytes(data)
    return str(p)


# ---------------------------------------------------------------- flow
async def test_document_image_mail(worker, reg, renderer, settings, nas):  # AK-1, AK-11, AK-13
    reg.add("aaaaaaaaaaa1", "document", original(nas, "brief.pdf"))
    reg.add("aaaaaaaaaaa2", "image", original(nas, "foto.HEIC"))
    reg.add("aaaaaaaaaaa3", "email", title="Betreff", content="**Von:** a\n\nHallo")
    reg.add("aaaaaaaaaaa4", "document", original(nas, "anhang.xlsx"))  # mail attachment: same way
    await run_all(worker)
    assert all(s["state"] == "done" for s in reg.sources.values())
    assert stored(settings) == [f"aaaaaaaaaaa{i}.jpg" for i in range(1, 5)]
    jobs = {j["way"]: j for j in renderer.jobs}
    assert jobs["pdf"]["input"].endswith("brief.pdf") and jobs["image"]["ext"] == "heic"
    assert jobs["office"]["ext"] == "xlsx"
    assert jobs["mail"] == {"way": "mail", "title": "Betreff", "content": "**Von:** a\n\nHallo"}  # only the markdown


async def test_first_readable_location(worker, reg, renderer, nas):  # EC-8
    reg.add("aaaaaaaaaaa1", "document", paths=[str(nas / "weg.pdf"), original(nas, "da.pdf")])
    await run_all(worker)
    assert renderer.jobs[0]["input"].endswith("da.pdf")
    assert reg.sources["aaaaaaaaaaa1"]["state"] == "done"


async def test_unsupported_extension(worker, reg, renderer, settings, nas):  # AK-14
    reg.add("aaaaaaaaaaa1", "document", original(nas, "plan.xyz"))
    await run_all(worker)
    assert ("fail", "aaaaaaaaaaa1", "Format nicht unterstützt (.xyz)", True) in reg.calls
    assert renderer.jobs == [] and stored(settings) == []


async def test_permanent_error(worker, reg, renderer, settings, nas):  # AK-15
    reg.add("aaaaaaaaaaa1", "document", original(nas, "geheim.pdf"))
    renderer.error = PermanentError("PDF ist passwortgeschützt")
    await run_all(worker)
    assert ("fail", "aaaaaaaaaaa1", "PDF ist passwortgeschützt", True) in reg.calls
    assert stored(settings) == []


async def test_transient_error(worker, reg, renderer, settings, nas):  # AK-16
    reg.add("aaaaaaaaaaa1", "document", original(nas, "gross.docx"))
    renderer.error = TransientError("Zeitüberschreitung bei der Erstellung (Grenze 120 s)")
    await run_all(worker)
    assert ("fail", "aaaaaaaaaaa1", "Zeitüberschreitung bei der Erstellung (Grenze 120 s)", False) in reg.calls
    assert stored(settings) == []


async def test_slow_source_does_not_block_others(settings, reg, nas):  # AK-16
    class Slow(FakeRenderer):
        async def __call__(self, job):
            if job["input"].endswith("haengt.docx"):
                await asyncio.sleep(0.5)
                raise TransientError("Zeitüberschreitung bei der Erstellung (Grenze 1 s)")
            return await super().__call__(job)
    w = Thumbnailer(settings, reg, FakeStore(), Storage(settings.storage_dir), Slow())
    reg.add("aaaaaaaaaaa1", "document", original(nas, "haengt.docx"))
    for i in range(2, 6):
        reg.add(f"aaaaaaaaaaa{i}", "document", original(nas, f"d{i}.pdf"))
    loop = asyncio.create_task(w.run())  # the real loop: a free slot is refilled at once
    for _ in range(200):
        if len([c for c in reg.calls if c[0] in ("done", "fail")]) == 5:
            break
        await asyncio.sleep(0.01)
    loop.cancel()
    await w.stop()
    done_order = [c[1] for c in reg.calls if c[0] in ("done", "fail")]
    assert done_order[-1] == "aaaaaaaaaaa1" and len(done_order) == 5


async def test_nas_down_and_file_missing(worker, reg, renderer, nas, tmp_path):  # AK-18
    other = tmp_path / "nas" / "leer"
    other.mkdir()  # empty mount point = share missing
    reg.add("aaaaaaaaaaa1", "document", str(other / "a.pdf"))
    reg.add("aaaaaaaaaaa2", "document", str(nas / "fehlt.pdf"))
    await run_all(worker)
    assert ("release", "aaaaaaaaaaa1", 0) in reg.calls
    assert ("release", "aaaaaaaaaaa2", worker.s.missing_retry_seconds) in reg.calls
    assert not [c for c in reg.calls if c[0] == "fail"] and renderer.jobs == []


async def test_original_vanishes_during_rendering(worker, reg, renderer, nas):  # AK-18
    path = original(nas, "weg.jpg")
    reg.add("aaaaaaaaaaa1", "image", path)

    async def vanish(job):
        os.unlink(path)
        raise PermanentError("Bild ist beschädigt und kann nicht gelesen werden (OSError)")
    worker.renderer = vanish
    await run_all(worker)
    assert not [c for c in reg.calls if c[0] == "fail"]
    assert ("release", "aaaaaaaaaaa1", worker.s.missing_retry_seconds) in reg.calls


async def test_mail_markdown_unreadable(worker, reg, renderer):
    reg.add("aaaaaaaaaaa1", "email", title="x")
    orig = reg.read_document

    async def locked(sid):
        from app.registry import RegistryConflict
        raise RegistryConflict("gesperrt")
    reg.read_document = locked
    await run_all(worker)
    reg.read_document = orig
    assert ("release", "aaaaaaaaaaa1", 60) in reg.calls and renderer.jobs == []


# ---------------------------------------------------------------- storage
async def test_atomic_write_crash(worker, reg, settings, nas, monkeypatch):  # AK-19
    reg.add("aaaaaaaaaaa1", "document", original(nas, "a.pdf"))

    def crash(fd):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(os, "fsync", crash)
    await run_all(worker)
    assert stored(settings) == []  # neither <id>.jpg nor a temporary file
    assert ("release", "aaaaaaaaaaa1", 0) in reg.calls and not [c for c in reg.calls if c[0] == "fail"]


async def test_replace_keeps_one_file(settings):  # AK-28
    st = Storage(settings.storage_dir)
    st.put("aaaaaaaaaaa1", b"alt")
    st.put("aaaaaaaaaaa1", b"neu")
    assert stored(settings) == ["aaaaaaaaaaa1.jpg"]
    assert open(st.path("aaaaaaaaaaa1"), "rb").read() == b"neu"


async def test_cleanup_of_old_temporary_files(settings):  # AK-19 (after a crash)
    st = Storage(settings.storage_dir)
    old = os.path.join(settings.storage_dir, ".aaaaaaaaaaa1.abc.tmp")
    new = os.path.join(settings.storage_dir, ".aaaaaaaaaaa2.def.tmp")
    for p in (old, new):
        open(p, "wb").write(b"x")
    os.utime(old, (0, 0))
    assert st.cleanup(300) == 1
    assert os.listdir(settings.storage_dir) == [os.path.basename(new)]
    assert st.files() == []  # temporary files are never thumbnails


async def test_storage_not_writable(worker, reg, renderer, settings, nas):  # EC-10, AK-36
    reg.add("aaaaaaaaaaa1", "document", original(nas, "a.pdf"))
    os.rmdir(settings.storage_dir)
    await worker.step()
    await worker.wait_idle()
    assert ("release", "aaaaaaaaaaa1", 0) in reg.calls and renderer.jobs == []
    assert reg.sources["aaaaaaaaaaa1"]["state"] != "failed_permanent"
    errors, _ = worker.health()
    assert "Ablageordner fehlt" in errors
    os.mkdir(settings.storage_dir)
    assert worker.health()[0] == []


async def test_old_thumbnails_untouched(worker, reg, nas, tmp_path):  # AK-23
    old = tmp_path / "documents" / "thumbnails"
    old.mkdir(parents=True)
    (old / "0b7c3a1e-0000-4000-8000-000000000001.jpg").write_bytes(b"alt")
    before = {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in old.iterdir()}
    reg.add("aaaaaaaaaaa1", "image", original(nas, "foto.jpg"))
    await run_all(worker)
    assert {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in old.iterdir()} == before
    assert reg.sources["aaaaaaaaaaa1"]["state"] == "done"


# ---------------------------------------------------------------- order, parallelism, results
async def test_parallelism(settings, reg, nas):  # AK-21
    settings.concurrency = 2
    r = FakeRenderer()
    r.delay = 0.05
    w = Thumbnailer(settings, reg, FakeStore(), Storage(settings.storage_dir), r)
    for i in range(10):
        reg.add(f"aaaaaaaaab{i:02d}", "document", original(nas, f"d{i}.pdf"))
    await run_all(w)
    assert r.max_active == 2 and len(r.jobs) == 10


async def test_new_before_backlog(worker, reg, renderer, nas):  # AK-22
    for i in range(100):
        reg.add(f"bestand{i:05d}", "document", original(nas, f"b{i}.pdf"), created=FIRST_START - timedelta(days=1))
    reg.add("neuneuneu001", "document", original(nas, "neu.pdf"), created=FIRST_START + timedelta(minutes=1))
    worker.s.concurrency = 1
    await worker.step()
    await worker.wait_idle()
    assert renderer.jobs[0]["input"].endswith("neu.pdf")
    assert reg.claims[0]["since"] == FIRST_START and reg.claims[0]["before"] is None


async def test_backlog_only_when_no_new(worker, reg, renderer, nas):
    reg.add("bestand00001", "document", original(nas, "b.pdf"), created=FIRST_START - timedelta(days=1))
    await worker.step()
    await worker.wait_idle()
    assert [c["since"] for c in reg.claims] == [FIRST_START, None]
    assert reg.claims[1]["before"] == FIRST_START


async def test_claim_taken_back_meanwhile(worker, reg, settings, nas):  # EC-9
    reg.add("aaaaaaaaaaa1", "email", title="x")
    reg.conflict_done = True
    await run_all(worker)
    assert worker.stats["done"] == 0  # the register keeps the stage pending, it runs again


async def test_register_down(worker, reg):  # AK-36
    reg.down = True
    await worker.step()
    errors, _ = worker.health()
    assert any("Register nicht erreichbar" in e for e in errors)
    reg.down = False
    await worker.step()
    assert worker.health() == ([], [])


async def test_postgres_down(settings, reg, renderer):
    store = FakeStore()
    store.down = True
    w = Thumbnailer(settings, reg, store, Storage(settings.storage_dir), renderer)
    await w.step()
    assert any("PostgreSQL" in e for e in w.health()[0])
    store.down = False
    await w.step()
    assert w.health() == ([], [])


async def test_no_llm_or_gateway():  # AK-24
    import pathlib
    app = pathlib.Path(__file__).resolve().parents[1] / "app"
    code = " ".join(p.read_text().lower() for p in app.glob("*.py"))
    assert "gateway" not in code and "ollama" not in code and "/v1/chat" not in code
