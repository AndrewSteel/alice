"""
PROJ-167: fixed outputs without an LLM run — verbatim orders ("Sag wörtlich: …") and repeat orders ("Noch mal
bitte"). Pure text functions, no I/O; a few regex matches (well below the 300 ms budget).

- `classify(message, last_said, lang, voice=…)`: the fixed output of a message, or None (normal processing).
- `is_speech_order(message)`: "Sag bitte Hallo zu Oma" and verbatim orders without text: no search duty
  (questions in order form like "Sag mir, was … gekostet hat" are not speech orders).
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

VERBATIM = "verbatim"
REPEAT = "repeat"
REPEAT_EMPTY = "repeat_empty"

NOTHING_TO_REPEAT = {
    "de": "Ich habe in diesem Gespräch noch nichts gesagt, das ich wiederholen könnte.",
    "en": "I haven't said anything in this conversation yet that I could repeat.",
}


@dataclass(frozen=True)
class Fixed:
    kind: str    # verbatim | repeat | repeat_empty
    text: str


def _fold(text: str) -> str:
    text = text.lower().replace("ß", "ss").replace("ä", "ae").replace("ö", "oe").replace("ü", "ue")
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


# --------------------------------------------------------------------------------------------------------------
# Verbatim orders
# --------------------------------------------------------------------------------------------------------------
_LEAD = r"^\s*(?:(?:hey\s+)?alice\b[\s,]*)?(?:(?:bitte|please)\b[\s,]*)?"
_VERBATIM = re.compile(
    _LEAD + r"(?:"
    r"(?:sag|sage)\s+(?:(?:mir|uns|bitte|mal|alice)[\s,]+)*(?:w(?:ö|oe|o)rtlich|wortw(?:ö|oe)rtlich|genau)"
    r"|(?:sprich|sprech|sprechen)\s+(?:(?:mir|uns|bitte|alice)\s+)*nach"
    r"|repeat\s+after\s+me"
    r"|say\s+(?:please\s+)?(?:exactly|word\s+for\s+word|verbatim)"
    r")(?!\w)",
    re.IGNORECASE,
)
_SEPARATORS = " \t\r\n,:;-–—"
_OPEN_QUOTES = "„“\"»«'‚‘"
_CLOSE_QUOTES = "“”\"«»'’‘"


def verbatim_text(message: str) -> str | None:
    """None: no verbatim order. "": order without text. Otherwise the text to speak."""
    m = _VERBATIM.match(message or "")
    if not m:
        return None
    text = message[m.end():].strip(_SEPARATORS)
    if text and text[0] in _OPEN_QUOTES:
        text = text[1:].lstrip().rstrip(_CLOSE_QUOTES).rstrip()
    return text if re.search(r"\w", text) else ""


# --------------------------------------------------------------------------------------------------------------
# Repeat orders
# --------------------------------------------------------------------------------------------------------------
_POLITE_PREFIX = re.compile(
    r"^(?:(?:kannst|koenntest|wuerdest|kann|koennten|koennte)\s+(?:du|sie|ihr)\s+(?:(?:mal|bitte)\s+)*"
    r"|(?:could|can|would|will)\s+you\s+(?:please\s+)?)"
)
_FILLER = frozenset({
    "bitte", "alice", "entschuldigung", "entschuldige", "sorry", "danke", "dankeschoen", "vielen", "dank", "hey",
    "hallo", "please", "thanks", "thank", "gerade", "eben", "ok", "okay", "also",
})
_REPEAT_PHRASES = frozenset({
    "wiederhole das", "wiederhole es", "wiederhole", "wiederholen", "das wiederholen", "es wiederholen",
    "wiederhole das nochmal", "nochmal wiederholen", "das nochmal wiederholen", "nochmal", "das nochmal",
    "sag das nochmal", "sage das nochmal", "sag es nochmal", "sage es nochmal", "sags nochmal",
    "was hast du gesagt", "wie", "wie war das", "pardon", "wiederholung",
    "repeat that", "repeat it", "repeat", "say that again", "say it again", "say again", "again",
    "what did you say", "come again",
})


def is_repeat_order(message: str) -> bool:
    """True when the whole message is a repeat order without content of its own (EC-7: courtesy words ignored)."""
    text = _fold(message or "").replace("noch mal", "nochmal").replace("noch einmal", "nochmal")
    text = " ".join(re.sub(r"[^a-z0-9]+", " ", text).split())
    text = _POLITE_PREFIX.sub("", text)
    words = [w for w in text.split() if w not in _FILLER]
    return bool(words) and " ".join(words) in _REPEAT_PHRASES


_SOURCES_LINE = re.compile(r"\n*(?:Quellen|Sources):[^\n]*\Z")
_MD_LINK = re.compile(r"\[([^\]\n]*)\]\([^)\s]*\)")


def _spoken(text: str) -> str:
    """Voice dialog: no sources line and no URLs (AK-13)."""
    return _MD_LINK.sub(lambda m: m.group(1), _SOURCES_LINE.sub("", text)).strip()


# --------------------------------------------------------------------------------------------------------------
# Decision
# --------------------------------------------------------------------------------------------------------------
def classify(message: str, last_said: str | None, lang: str, *, voice: bool = False) -> Fixed | None:
    """The fixed output of this message, or None when it runs normally (AK-1, AK-4, AK-5, AK-6, AK-8)."""
    text = verbatim_text(message)
    if text:
        return Fixed(VERBATIM, text)
    if text is not None:      # verbatim order without text: the LLM answers freely (AK-4)
        return None
    if is_repeat_order(message):
        said = (last_said or "").strip()
        if voice:
            said = _spoken(said)
        if said:
            return Fixed(REPEAT, said)
        return Fixed(REPEAT_EMPTY, NOTHING_TO_REPEAT.get(lang, NOTHING_TO_REPEAT["de"]))
    return None


# --------------------------------------------------------------------------------------------------------------
# Speech orders without search duty (AK-15, AK-16)
# --------------------------------------------------------------------------------------------------------------
_SAY_ORDER = re.compile(
    _LEAD + r"(?:sag|sage|say)\b[\s,]*(?:(?:bitte|mal|please|alice)\b[\s,]*)*(\w+)?", re.IGNORECASE)
_QUESTION_WORDS = frozenset({
    "mir", "uns", "was", "wann", "wie", "wer", "wo", "wem", "wen", "welche", "welcher", "welches", "welchen",
    "wieviel", "wieviele", "warum", "wieso", "weshalb", "ob", "woher", "wohin",
    "me", "us", "what", "when", "how", "who", "where", "which", "why", "if",
})


_SAY_SOMETHING = re.compile(
    r"\b(?:sag|sage)\s+(?:bitte\s+)?mal\s+(?:irgend)?was\s+(?:nettes|schoenes|lustiges|liebes|gutes|witziges|tolles)\b")


def is_speech_order(message: str) -> bool:
    """A free order to say something ("Sag bitte Hallo zu Oma") or a verbatim order, but no question in order form."""
    if _VERBATIM.match(message or "") or _SAY_SOMETHING.search(_fold(message or "")):
        return True
    m = _SAY_ORDER.match(message or "")
    if not m:
        return False
    first = _fold(m.group(1) or "")
    return bool(first) and first not in _QUESTION_WORDS
