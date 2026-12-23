"""
PROJ-157 — whole-text matcher for known Whisper hallucinations.

A follow-up turn whose entire transcript equals one of these phrases (after
normalisation) and whose speaker was not recognised is dropped by the Wyoming
transport. Partial matches never count.
"""
from __future__ import annotations

import re
from functools import lru_cache

from . import config

_TRANSLIT = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"})


def normalize(text: str) -> str:
    """Lowercase, ä/ö/ü/ß -> ae/oe/ue/ss, drop punctuation, collapse spaces."""
    text = text.lower().translate(_TRANSLIT)
    text = re.sub(r"[^\w\s]|_", "", text)
    return " ".join(text.split())


class HallucinationFilter:
    def __init__(self, phrases: list[str]) -> None:
        self._phrases = {n for n in (normalize(p) for p in phrases) if n}

    def matches(self, transcript: str) -> bool:
        return normalize(transcript) in self._phrases


@lru_cache(maxsize=1)
def get_filter() -> HallucinationFilter:
    """Loaded once per process: phrase changes need a container restart."""
    return HallucinationFilter(config.load_hallucination_phrases())


@lru_cache(maxsize=1)
def get_stop_filter() -> HallucinationFilter:
    """PROJ-170 — stop words, same whole-text matcher. Loaded once per process."""
    return HallucinationFilter(config.load_stop_phrases())
