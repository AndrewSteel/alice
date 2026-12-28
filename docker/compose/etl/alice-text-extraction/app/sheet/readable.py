"""Is the OCR text of one page readable (real words in sentences)? No LLM (PROJ-181).

Notes read by OCR give symbol and fragment salad; a preface, a letter or a song text gives words.
"""
from __future__ import annotations

import re

_CJK = re.compile("[\u3400-\u9fff\uf900-\ufaff]")
_STRIP = "\"'„“”‚‘’»«()[]{}.,;:!?-–—…*/\\|_<>"
_VOWEL = re.compile(r"[aeiouyäöüáéíóúàèìòùâêîôûåæøœ]", re.I)
FUNCTION_WORDS = frozenset(
    "der die das und ist nicht ein eine einen mit von zu den dem im in für auf auch sich es wir ich sie er als "
    "bei wird sind oder wenn aus nach noch nur über zum zur des dass wie wurde war haben hat "
    "the and of to is that for it with as was on are by this be at or from have has not you".split())
MIN_TOKENS = 8
MIN_FUNCTION_SHARE = 0.08
MIN_CJK = 20


def _wordlike(token: str) -> bool:
    plain = token.replace("-", "")
    if len(plain) < 2 or not plain.isalpha() or not _VOWEL.search(plain):
        return False
    inner = plain[1:]
    return not (inner != inner.upper() and any(c.isupper() for c in inner))  # "aBcDe" is noise, "WORT" is not


def is_readable(text: str, min_ratio: float = 0.6) -> bool:
    """True if the text mostly consists of real words (Latin script: share of word-like tokens and some
    function words; Chinese: share of CJK characters)."""
    compact = re.sub(r"\s", "", text or "")
    if not compact:
        return False
    cjk = len(_CJK.findall(compact))
    if cjk >= MIN_CJK and cjk / len(compact) >= 0.5:
        return True
    tokens = [t for t in (raw.strip(_STRIP) for raw in text.split()) if t]
    if len(tokens) < MIN_TOKENS:
        return False
    words = [t for t in tokens if _wordlike(t)]
    if len(words) / len(tokens) < min_ratio:
        return False
    return sum(1 for t in words if t.lower() in FUNCTION_WORDS) / len(tokens) >= MIN_FUNCTION_SHARE
