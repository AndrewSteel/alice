"""
Sentence accumulator — splits a token stream into complete sentences.

The LLM emits tokens; TTS works best (and starts soonest) on whole
sentences. This buffers tokens and flushes a sentence as soon as a real
sentence end is seen, so sentence 1 reaches the TTS service while the LLM is
still generating sentence 2.

PROJ-159: rule-based, no NLP library. A "." only ends a sentence when it is
followed by whitespace and is not part of a date, an ordinal number, a
decimal/thousands number or a known abbreviation. A "." at the very end of the
buffer is undecided until the next token arrives (or the stream ends and
`flush()` returns it). "!" and "?" and a newline end a sentence like before.
Ambiguous cases do not split; the character limit ends such a sentence.
Fenced code blocks are dropped here, because they can span many sentences.
"""
from __future__ import annotations

import re

from . import config

_CLOSERS = "\"')]}*_»”’"

# Abbreviations that never end a sentence (spec AK-6/AK-7), lowercase, no spaces.
_MID_ABBREVIATIONS = {
    "z.b", "d.h", "ca", "bzw", "ggf", "inkl", "nr", "dr", "prof", "hr", "fr", "str",
    "e.g", "i.e", "mr", "mrs", "ms",
}
_MULTI_PART = ("z.b", "d.h", "u.a", "e.g", "i.e")

# Abbreviations that can end a sentence: split if an uppercase letter follows.
_END_ABBREVIATIONS = {"usw", "etc", "u.a"}


def _starts_upper(text: str) -> bool:
    for ch in text:
        if ch in _CLOSERS or ch in "\"'(«„“":
            continue
        return ch.isupper()
    return False


def _is_boundary(buf: str, i: int, final: bool) -> int:
    """
    Decide whether the terminator at `buf[i]` ends a sentence.
    Returns 1 (yes), 0 (no), -1 (undecided, wait for more text).
    """
    ch = buf[i]
    j = i + 1
    while j < len(buf) and buf[j] in _CLOSERS:
        j += 1
    if j < len(buf) and not buf[j].isspace():
        return 0
    at_end = j >= len(buf)
    if ch in "!?":
        return 1
    if at_end and not final:
        return -1
    rest = buf[j:].lstrip()
    before = buf[:i]
    # Numbers: ordinals (1-2 digits), dates, years.
    if before and before[-1].isdigit():
        m = re.search(r"\d+(?:\.\d+)*$", before)
        token = m.group(0) if m else ""
        if re.fullmatch(r"\d{1,2}", token):
            return 0  # ordinal "3. Mahnung"
        return 1 if _starts_upper(rest) else 0
    word = re.search(r"[^\s]*$", before).group(0).strip("\"'(«„“*_")
    key = re.sub(r"\s", "", word).lower()
    # multi-part abbreviations like "z. B." / "u. a." (parts may be split by a space)
    norm = re.sub(r"\s", "", before.lower())
    for multi in _MULTI_PART:
        if norm.endswith(multi) and not (len(norm) > len(multi) and norm[-len(multi) - 1].isalpha()):
            key = multi
            break
    if key in _END_ABBREVIATIONS:
        return 1 if _starts_upper(rest) else 0
    if key in _MID_ABBREVIATIONS:
        return 0
    if len(word) == 1 and word.isalpha():
        return 0  # initial / part of an abbreviation
    return 1


class SentenceAccumulator:
    """Stateful buffer. Feed tokens in; pull complete sentences out."""

    def __init__(self, max_chars: int | None = None) -> None:
        self._buffer = ""
        self._in_fence = False
        self._max_chars = max_chars if max_chars is not None else config.SPEECH_MAX_SENTENCE_CHARS

    def feed(self, token: str) -> list[str]:
        """
        Add a token; return any complete sentences it completed.

        Multiple sentences in one token are all returned.
        """
        if not token:
            return []
        self._buffer += token
        sentences: list[str] = []
        while True:
            if self._in_fence:
                k = self._buffer.find("```")
                if k == -1:
                    self._buffer = self._buffer[-2:] if self._buffer.endswith("`") else ""
                    break
                self._buffer = self._buffer[k + 3:]
                self._in_fence = False
                continue
            k = self._buffer.find("```")
            if k != -1:
                head, self._buffer = self._buffer[:k], self._buffer[k + 3:]
                self._in_fence = True
                self._buffer_extract(head, sentences, final=True)
                continue
            self._extract(sentences)
            break
        return sentences

    def flush(self) -> str | None:
        """Return any trailing partial sentence (no terminator). Clears the buffer."""
        leftover = "" if self._in_fence else self._buffer.strip()
        self._buffer = ""
        self._in_fence = False
        return leftover or None

    # -- internals --------------------------------------------------------

    @staticmethod
    def _buffer_extract(text: str, out: list[str], final: bool) -> None:
        """Split a closed text piece completely (used for text before a code fence)."""
        acc = SentenceAccumulator(max_chars=10**9)
        acc._buffer = text
        acc._extract(out, final=final)
        rest = acc.flush()
        if rest:
            out.append(rest)

    def _find_end(self, final: bool) -> int:
        buf = self._buffer
        for i, ch in enumerate(buf):
            if ch == "\n":
                return i + 1
            if ch in ".!?" and _is_boundary(buf, i, final) == 1:
                return i + 1
        # No end: split long runs at the next word end after the limit.
        if len(buf) > self._max_chars:
            for k in range(self._max_chars, len(buf)):
                if buf[k].isspace():
                    return k
        return -1

    def _extract(self, out: list[str], final: bool = False) -> None:
        while True:
            end = self._find_end(final)
            if end == -1:
                return
            sentence = self._buffer[:end].strip()
            self._buffer = self._buffer[end:]
            if sentence:
                out.append(sentence)
