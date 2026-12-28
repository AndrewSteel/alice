"""OCR of one rendered page with Tesseract, with a time limit per page.

Before the OCR the orientation and the script of the page are detected with Tesseract's OSD
(PROJ-117, rotated scans and Chinese documents). A proposed rotation is only a suggestion: the page is
read in both positions and the rotated text is taken only if it contains clearly more readable text
(real words, connected Chinese), otherwise the unrotated text. A page in Chinese script is additionally
read with Chinese. Unsure or failed detection is no error: one OCR, unrotated, default languages.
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


_WORD = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿ]{3,24}")
_VOWEL = re.compile(r"[aeiouyäöüáéíóúàèìòùâêîôû]", re.I)
_CONSONANTS = re.compile(r"[bcdfghjklmnpqrstvwxzßç]{5,}", re.I)
_HAN = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]{2,}")
# Frequent function words (German, English, French, Spanish, Italian): upside-down or sideways text yields
# letter salad that rarely contains them, real text does in every paragraph.
_COMMON = frozenset("""der die das und ist nicht ein eine einer einen mit von für auf den dem des sich auch wir sie ich
 bei nach wie aus oder wird werden sind haben hat sehr zum zur über unter noch nur aber wenn dass dies diese
 the and for that with this are was were have has from not you your will can all any our their which
 les des est une pour que dans qui par sur pas plus avec nous vous
 los las del por con una para que como más pero sus
 della che per con sono non una gli alla nel
""".split())


def readable_score(text: str) -> int:
    """Amount of readable text: letters in real-looking words plus Chinese characters in connected runs.
    The raw number of characters does not count: a wrongly rotated page yields many characters, but
    mostly salad (no vowels, long consonant runs, wild capitalisation). Frequent function words count triple."""
    score = sum(len(m.group()) for m in _HAN.finditer(text))
    for m in _WORD.finditer(text):
        w = m.group()
        if w.lower() in _COMMON:
            score += 3 * len(w)
        elif (w.islower() or (w[0].isupper() and w[1:].islower())) and _VOWEL.search(w) \
                and not _CONSONANTS.search(w):
            score += len(w)
    return score


def rotated_wins(unrotated: str, rotated: str, min_ratio: float, min_diff: int) -> bool:
    a, b = readable_score(unrotated), readable_score(rotated)
    return b - a >= min_diff and b > a * min_ratio


class TesseractOcr:
    def __init__(self, languages: str = "deu+eng", timeout: float = 120, languages_zh: str = "chi_sim+deu+eng",
                 min_orientation_confidence: float = 2.0, min_script_confidence: float = 0.5,
                 rotation_min_ratio: float = 1.5, rotation_min_diff: int = 15):
        self.rotation_min_ratio = rotation_min_ratio
        self.rotation_min_diff = rotation_min_diff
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
    def _read(self, png: bytes, languages: str, timeout: float, page: int) -> str:
        code, out, err = self._run(["-l", languages, "--psm", "3"], png, timeout, page, "OCR")
        if code != 0:
            raise TransientError(f"OCR von Seite {page} fehlgeschlagen (Code {code}): "
                                 f"{err.decode(errors='replace').strip()[:200]}")
        return out.decode("utf-8", errors="replace")

    def __call__(self, png: bytes, page: int) -> str:
        started = time.monotonic()
        rotate, script = self.detect(png, page, self.timeout * 0.25)
        languages = self.languages_zh if script == "Han" else self.languages

        def remaining() -> float:  # detection and both readings count to the limit of the page
            return self.timeout - (time.monotonic() - started)

        if remaining() <= 0:
            raise TransientError(f"Zeitüberschreitung bei der OCR von Seite {page} "
                                 f"(Grenze {int(self.timeout)} s je Seite)")
        text = self._read(png, languages, remaining(), page)
        if not rotate:
            return text
        # a proposed rotation is only a suggestion (PROJ-117 AK-57..AK-62): second reading, then compare
        try:
            left = remaining()
            if left <= 0:
                return text
            turned = self._read(self.rotate_png(png, rotate), languages, left, page)
        except Exception as exc:  # second reading failed or no time left: the unrotated text counts
            logger.info("Page %d: rotated reading failed (%s), keeping unrotated text", page, exc.__class__.__name__)
            return text
        if rotated_wins(text, turned, self.rotation_min_ratio, self.rotation_min_diff):
            return turned
        return text
