"""Runs the rendering of one source in a child process with a time limit (AK-16, EC-2, EC-12).

The child gets a process group of its own; on timeout the whole group (LibreOffice included) is killed,
and after a normal end any leftover process of the group is removed as well.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import shutil
import signal
import sys
import tempfile

from .errors import PermanentError, TransientError

logger = logging.getLogger("alice-thumbnails.runner")

APP_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _kill_group(pid: int) -> None:
    try:
        os.killpg(pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


class Runner:
    """render(job) -> JPEG bytes. `command` is the child command without the job file (tests: a fake)."""

    def __init__(self, timeout: float, text_chars: int, command: list[str] | None = None):
        self.timeout = timeout
        self.text_chars = text_chars
        self.command = command or [sys.executable, "-m", "app.render"]

    async def __call__(self, job: dict) -> bytes:
        work = tempfile.mkdtemp(prefix="thumb-")
        try:
            out = os.path.join(work, "thumbnail.jpg")
            job_file = os.path.join(work, "job.json")
            with open(job_file, "w", encoding="utf-8") as f:
                json.dump({**job, "output": out, "text_chars": self.text_chars}, f)
            proc = await asyncio.create_subprocess_exec(
                *self.command, job_file, cwd=APP_ROOT, start_new_session=True,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
                env={**os.environ, "HOME": work, "TMPDIR": work})
            try:
                stdout, stderr = await asyncio.wait_for(proc.communicate(), self.timeout)
            except asyncio.TimeoutError:
                _kill_group(proc.pid)
                await proc.wait()
                raise TransientError(f"Zeitüberschreitung bei der Erstellung (Grenze {int(self.timeout)} s)") from None
            except asyncio.CancelledError:
                _kill_group(proc.pid)
                raise
            finally:
                _kill_group(proc.pid)  # no LibreOffice leftovers (EC-12)
            rc = proc.returncode
            try:
                msg = json.loads(stdout.decode(errors="replace").strip().splitlines()[-1])
            except (ValueError, IndexError):
                msg = {}
            error = str(msg.get("error") or "")[:500]
            if rc == 0:
                if not os.path.isfile(out) or os.path.getsize(out) == 0:
                    raise TransientError("Erstellung ohne Ergebnis beendet")
                try:  # PROJ-155: entry of the PDF password list that opened the file
                    with open(out + ".pw") as f:
                        job["password_id"] = int(f.read().strip())
                except (OSError, ValueError):
                    pass
                with open(out, "rb") as f:
                    return f.read()
            if rc == 3:
                raise PermanentError(error or "Vorschaubild kann nicht erstellt werden")
            if rc == 4:
                raise TransientError(error or "Vorübergehender Fehler bei der Erstellung")
            if rc < 0:
                raise TransientError(f"Erstellung abgestürzt (Signal {-rc}, z. B. Speichermangel)")
            last = stderr.decode(errors="replace").strip().splitlines()[-1:] or [""]
            logger.warning("Renderer ended with code %s: %s", rc, last[0][:300])
            raise TransientError(f"Unerwarteter Fehler bei der Erstellung: {last[0][:300]}")
        finally:
            shutil.rmtree(work, ignore_errors=True)
