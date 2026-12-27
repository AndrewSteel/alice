"""OCR of one rendered page with Tesseract, with a time limit per page.

Before the OCR the orientation and the script of the page are detected with Tesseract's OSD
(PROJ-117, rotated scans and Chinese documents): a clearly rotated page is turned upright, a page in
Chinese script is additionally read with Chinese. Unsure or failed detection is no error: the page is
read unrotated with the default languages.
"""
from __future__ import annotations

import io
import logging
import os
import re
import signal
import subprocess
import time

from .errors import TransientError

logger = logging.getLogger("alice-text-extraction.ocr")

_OSD_FIELDS = {"rotate": re.compile(r"^Rotate:\s*(\d+)", re.M),
               "orientation_confidence": re.compile(r"^Orientation confidence:\s*([\d.]+)", re.M),
               "script": re.compile(r"^Script:\s*(\S+)", re.M),
               "script_confidence": re.compile(r"^Script confidence:\s*([\d.]+)", re.M)}


def parse_osd(text: str) -> dict:
    """`tesseract --psm 0` output → {"rotate": 0/90/180/270, "orientation_confidence", "script", "script_confidence"}."""
    out: dict = {}
    for key, rx in _OSD_FIELDS.items():
        m = rx.search(text)
        if m:
            out[key] = m.group(1) if key == "script" else float(m.group(1))
    return out


class TesseractOcr:
    def __init__(self, languages: str = "deu+eng", timeout: float = 120, languages_zh: str = "chi_sim+deu+eng",
                 min_orientation_confidence: float = 2.0, min_script_confidence: float = 0.5):
        self.languages = languages
        self.languages_zh = languages_zh
        self.timeout = timeout
        self.min_orientation_confidence = min_orientation_confidence
        self.min_script_confidence = min_script_confidence

    # ---------------------------------------------------------------- tesseract
    def _run(self, args: list[str], data: bytes, timeout: float, page: int, what: str) -> tuple[int, bytes, bytes]:
        proc = subprocess.Popen(["tesseract", "stdin", "stdout", *args],
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                start_new_session=True, env={**os.environ, "OMP_THREAD_LIMIT": "1"})
        try:
            out, err = proc.communicate(data, timeout=timeout)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.communicate()
            raise TransientError(f"Zeitüberschreitung bei der {what} von Seite {page} "
                                 f"(Grenze {int(self.timeout)} s je Seite)") from None
        return proc.returncode, out, err

    def detect(self, png: bytes, page: int, timeout: float) -> tuple[int, str | None]:
        """(degrees to turn clockwise, script) of the page; (0, None) for what is unsure. Never raises."""
        try:
            code, out, _ = self._run(["--psm", "0", "-l", "osd"], png, timeout, page, "Ausrichtungserkennung")
        except TransientError:
            logger.info("Page %d: orientation detection timed out, reading unrotated", page)
            return 0, None
        except Exception as exc:  # no tesseract data, no process: the OCR itself decides about errors
            logger.info("Page %d: orientation detection failed (%s), reading unrotated", page, exc.__class__.__name__)
            return 0, None
        if code != 0:  # e.g. "Too few characters": nothing to judge
            return 0, None
        osd = parse_osd(out.decode("utf-8", errors="replace"))
        rotate = 0
        if osd.get("rotate") in (90, 180, 270) and osd.get("orientation_confidence", 0) >= self.min_orientation_confidence:
            rotate = int(osd["rotate"])
        script = osd.get("script")
        if script is not None and osd.get("script_confidence", 0) < self.min_script_confidence:
            script = None
        return rotate, script

    @staticmethod
    def rotate_png(png: bytes, degrees: int) -> bytes:
        from PIL import Image

        with Image.open(io.BytesIO(png)) as img:
            out = io.BytesIO()
            img.rotate(-degrees, expand=True).save(out, format="PNG")  # PIL turns counter-clockwise
            return out.getvalue()

    # ---------------------------------------------------------------- one page
    def __call__(self, png: bytes, page: int) -> str:
        started = time.monotonic()
        rotate, script = self.detect(png, page, self.timeout * 0.25)
        languages = self.languages_zh if script == "Han" else self.languages
        if rotate:
            try:
                png = self.rotate_png(png, rotate)
            except Exception as exc:  # not rotatable: read as it is
                logger.info("Page %d: rotation failed (%s), reading unrotated", page, exc.__class__.__name__)
        remaining = self.timeout - (time.monotonic() - started)  # detection counts to the limit of the page
        if remaining <= 0:
            raise TransientError(f"Zeitüberschreitung bei der OCR von Seite {page} "
                                 f"(Grenze {int(self.timeout)} s je Seite)")
        code, out, err = self._run(["-l", languages, "--psm", "3"], png, remaining, page, "OCR")
        if code != 0:
            raise TransientError(f"OCR von Seite {page} fehlgeschlagen (Code {code}): "
                                 f"{err.decode(errors='replace').strip()[:200]}")
        return out.decode("utf-8", errors="replace")
