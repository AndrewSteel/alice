"""Child process per source: real renderer, time limit with the whole process group, crash (AK-16, EC-2, EC-12)."""
import os
import sys
import time

import pytest

from app.errors import PermanentError, TransientError
from app.runner import Runner

from .conftest import RED, colour, make_pdf, near, thumb

FAKE = r"""
import json, os, signal, subprocess, sys, time
mode = os.environ["FAKE_MODE"]
job = json.load(open(sys.argv[1]))
if mode == "hang":
    # a converter that hangs and leaves a grandchild (like soffice.bin)
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    open(os.environ["FAKE_PIDFILE"], "w").write(str(child.pid))
    time.sleep(60)
elif mode == "crash":
    os.kill(os.getpid(), signal.SIGKILL)
elif mode == "permanent":
    print(json.dumps({"error": "PDF ist passwortgeschützt"})); sys.exit(3)
elif mode == "transient":
    print(json.dumps({"error": "Umwandlungsprogramm abgestürzt (Signal 11)"})); sys.exit(4)
elif mode == "boom":
    raise RuntimeError("kaputt")
elif mode == "empty":
    sys.exit(0)
"""


@pytest.fixture
def fake(tmp_path, monkeypatch):
    script = tmp_path / "fake_render.py"
    script.write_text(FAKE)

    def make(mode, timeout=30):
        monkeypatch.setenv("FAKE_MODE", mode)
        monkeypatch.setenv("FAKE_PIDFILE", str(tmp_path / "pid"))
        return Runner(timeout, 2000, command=[sys.executable, str(script)])
    return make


async def test_real_renderer_in_child(tmp_path):
    data = await Runner(60, 2000)({"way": "pdf", "input": make_pdf(tmp_path / "a.pdf")})
    img = thumb(data)
    assert img.size == (400, 400) and near(colour(img, (0, 0, 400, 400)), RED)


async def test_real_renderer_permanent(tmp_path):
    path = tmp_path / "x.pdf"
    path.write_bytes(b"kein pdf")
    with pytest.raises(PermanentError, match="kein PDF"):
        await Runner(60, 2000)({"way": "pdf", "input": str(path)})


def _alive(pid: int) -> bool:
    try:
        with open(f"/proc/{pid}/status") as f:
            return "State:\tZ" not in f.read()
    except FileNotFoundError:
        return False


async def test_timeout_kills_the_whole_group(fake, tmp_path):  # AK-16, EC-12
    t0 = time.monotonic()
    with pytest.raises(TransientError, match="Zeitüberschreitung"):
        await fake("hang", timeout=1.5)({"way": "office"})
    assert time.monotonic() - t0 < 10
    pid = int((tmp_path / "pid").read_text())
    for _ in range(50):
        if not _alive(pid):
            break
        time.sleep(0.1)
    assert not _alive(pid), "grandchild survived the time limit"


async def test_crash_is_transient(fake):  # EC-2: e.g. killed for memory
    with pytest.raises(TransientError, match="abgestürzt"):
        await fake("crash")({"way": "image"})


@pytest.mark.parametrize("mode,exc,msg", [
    ("permanent", PermanentError, "passwortgeschützt"),
    ("transient", TransientError, "Signal 11"),
    ("boom", TransientError, "Unerwarteter Fehler"),
    ("empty", TransientError, "ohne Ergebnis"),
])
async def test_exit_codes(fake, mode, exc, msg):
    with pytest.raises(exc, match=msg):
        await fake(mode)({"way": "pdf"})


async def test_no_work_dir_left(fake, tmp_path, monkeypatch):
    monkeypatch.setenv("TMPDIR", str(tmp_path))
    import tempfile
    tempfile.tempdir = None
    try:
        with pytest.raises(PermanentError):
            await fake("permanent")({"way": "pdf"})
        assert not [n for n in os.listdir(tmp_path) if n.startswith("thumb-")]
    finally:
        tempfile.tempdir = None
