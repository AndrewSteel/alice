"""
Speech text preparation (PROJ-159) — pure text functions, no I/O.

`prepare_speech()` turns one finished sentence of an LLM answer into text that
is fit to be spoken: Markdown removed, emojis/control characters removed,
symbols and abbreviations written out (German and English only).
It returns None when nothing speakable is left (the sentence must be skipped).

PROJ-166: money amounts with a cent part ("183,20 €") are put into spoken
order ("183 Euro 20"), see `_speak_money()`.

Numbers, dates and times are NOT converted here — that stays with the text
normalisation of the TTS model.
"""
from __future__ import annotations

import re
import logging
import unicodedata

logger = logging.getLogger("alice-speech-gateway.speech_text")

# --- Markdown -------------------------------------------------------------

_FENCE = re.compile(r"```.*?(?:```|$)", re.S)
_IMAGE = re.compile(r"!\[([^\]]*)\]\([^)]*\)")
_LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)")
_URL = re.compile(r"(?:https?://|www\.)\S*?(?=[.,;:!?)\]]*(?:\s|$))")
_HEADING = re.compile(r"^\s{0,3}#{1,6}\s+")
_BULLET = re.compile(r"^\s*[-*+•]\s+")
_NUMBERED = re.compile(r"^\s*\d{1,2}[.)]\s+")
_QUOTE = re.compile(r"^\s*>+\s?")
_TABLE_RULE = re.compile(r"^[\s|:\-+]*$")
_BOLD = re.compile(r"(\*\*|__)(?=\S)(.+?)(?<=\S)\1")
_ITALIC_STAR = re.compile(r"(?<![\w*])\*(?=[^\s*])(.+?)(?<=[^\s*])\*(?![\w*])")
_ITALIC_UNDER = re.compile(r"(?<![\w_])_(?=[^\s_])(.+?)(?<=[^\s_])_(?![\w_])")
_STRIKE = re.compile(r"~~(?=\S)(.+?)(?<=\S)~~")
_CODE = re.compile(r"`+([^`]*)`+")
_STRAY_MARKS = re.compile(r"\*\*+|(?<!\w)__+|__+(?!\w)|`+|~~")
_RULE_LINE = re.compile(r"^\s*([-*_=])(?:\s*\1){2,}\s*$")

# --- Emojis / non-speakable characters -------------------------------------

_EMOJI = re.compile(
    "["
    "\U0001F000-\U0001FAFF"  # pictographs, emoticons, flags, skin tones, symbols
    "\U000E0020-\U000E007F"  # tag characters (subdivision flags)
    "\u2190-\u21FF"          # arrows
    "\u2300-\u23FF"          # misc technical (watch, hourglass …)
    "\u25A0-\u25FF"          # geometric shapes
    "\u2600-\u27BF"          # misc symbols, dingbats
    "\u2900-\u297F\u2B00-\u2BFF"
    "\u203C\u2049\u2122\u2139\u24C2\u3030\u303D\u3297\u3299"
    "\uFE0E\uFE0F\u20E3"      # variation selectors, keycap
    "]"
)

# --- Replacement tables (language -> words) --------------------------------

_B = r"(?<![\w-])"   # left word boundary (letters, digits, _ and - count as word)
_E = r"(?![\w-])"    # right word boundary
_NUM = r"\d+(?:[.,]\d+)*"


def _abbr(pattern: str) -> str:
    """Abbreviation with optional spaces between its parts, on word boundaries."""
    return _B + pattern + _E


# symbol -> word, applied next to a number (word after the number) or alone
_SYMBOLS = {
    "de": {"€": "Euro", "EUR": "Euro", "$": "Dollar", "%": "Prozent", "°C": "Grad Celsius"},
    "en": {"€": "euros", "EUR": "euros", "$": "dollars", "%": "percent", "°C": "degrees Celsius"},
}
_UNITS = {
    "de": [
        ("km/h", "Kilometer pro Stunde"), ("km", "Kilometer"), ("kg", "Kilogramm"),
        ("m²", "Quadratmeter"), ("kWh", "Kilowattstunden"),
    ],
    "en": [
        ("km/h", "kilometers per hour"), ("km", "kilometers"), ("kg", "kilograms"),
        ("m²", "square meters"), ("kWh", "kilowatt hours"),
    ],
}
_ABBREVIATIONS = {
    "de": [
        (r"z\.\s?B\.", "zum Beispiel"), (r"d\.\s?h\.", "das heißt"),
        (r"u\.\s?a\.", "unter anderem"), (r"usw\.", "und so weiter"),
        (r"ca\.", "circa"), (r"bzw\.", "beziehungsweise"), (r"ggf\.", "gegebenenfalls"),
        (r"Nr\.", "Nummer"), (r"Dr\.", "Doktor"), (r"Prof\.", "Professor"),
    ],
    "en": [
        (r"e\.g\.", "for example"), (r"i\.e\.", "that is"), (r"etc\.", "et cetera"),
        (r"Mr\.", "Mister"), (r"Dr\.", "Doctor"),
    ],
}


def _compile_rules(lang: str) -> list[tuple[re.Pattern[str], str]]:
    rules: list[tuple[re.Pattern[str], str]] = []
    for pattern, word in _ABBREVIATIONS[lang]:
        rules.append((re.compile(_abbr(pattern), re.I), word))
    # Units: only case-sensitive, next to a number or standing alone.
    for sym, word in _UNITS[lang]:
        rules.append((re.compile(_B + re.escape(sym) + _E), word))
    for sym, word in _SYMBOLS[lang].items():
        s = re.escape(sym)
        if sym[0].isalpha():
            left, right = _B, _E
        else:
            left, right = r"(?<!\w)", r"(?!\w)"
        # "€ 5" -> "5 Euro"
        rules.append((re.compile(left + s + r"\s*(" + _NUM + r")" + _E), r"\1 " + word))
        # "5 €", "5€", "5 %" -> "5 Euro"
        rules.append((re.compile(r"(\d)\s*" + s + right), r"\1 " + word))
        # standing alone
        rules.append((re.compile(left + s + right), word))
    return rules


_RULES = {lang: _compile_rules(lang) for lang in ("de", "en")}


# --- Money amounts (PROJ-166) -----------------------------------------------
# Amount with 1-2 decimals directly next to a currency (symbol or word).
# More decimals ("0,3125 €"), whole amounts, "€/kWh" and unit words between
# number and currency ("1,20 Mio. €") are not matched and stay as before.
_MONEY_START = r"(?:(?<![\w.,])(?P<sign>[-\u2212])|(?<![\w.,-]))"
_MONEY_NUM = r"(?P<int>\d+(?:[.,]\d{3})*)(?P<dec>[.,]\d{1,2})(?!\d)"
_MONEY_CUR = r"(?P<cur>€|\$|(?i:EUR|euros?|dollars?))"
_MONEY_AFTER = re.compile(_MONEY_START + _MONEY_NUM + r"\s*" + _MONEY_CUR + r"(?![\w-])(?!/)")
_MONEY_BEFORE = re.compile(
    r"(?<![\w-])" + _MONEY_CUR.replace("<cur>", "<pcur>") + r"\s*"
    + r"(?P<sign>[-\u2212])?" + _MONEY_NUM + r"(?![\w-])(?!/)"
)
_MONEY_WORDS = {  # lang -> (euro, dollar, cent) as (singular, plural)
    "de": (("Euro", "Euro"), ("Dollar", "Dollar"), ("Cent", "Cent")),
    "en": (("euro", "euros"), ("dollar", "dollars"), ("cent", "cents")),
}


def _speak_money(text: str, lang: str) -> str:
    euro, dollar, cent = _MONEY_WORDS[lang]

    def repl(m: re.Match[str]) -> str:
        groups = m.groupdict()
        cur = (groups.get("cur") or groups["pcur"]).lower()
        major, minor = dollar if cur.startswith(("$", "d")) else euro
        digits = m.group("int").replace(".", "").replace(",", "")
        dec = m.group("dec")[1:]
        cents = int(dec.ljust(2, "0"))
        sign = m.group("sign") or ""
        word = lambda forms, n: forms[0] if n == 1 else forms[1]  # noqa: E731
        if int(digits) == 0 and cents:
            return f"{sign}{cents} {word(cent, cents)}"
        out = f"{sign}{m.group('int')} {word((major, minor), int(digits))}"
        return f"{out} {cents}" if cents else out

    text = _MONEY_AFTER.sub(repl, text)
    return _MONEY_BEFORE.sub(repl, text)


def _language_key(language: str | None) -> str | None:
    code = (language or "").strip().lower()[:2]
    return code if code in _RULES else None


def _strip_markdown(line: str) -> str:
    line = _FENCE.sub(" ", line)
    if _RULE_LINE.match(line) or _TABLE_RULE.match(line):
        return ""
    line = _HEADING.sub("", line)
    line = _QUOTE.sub("", line)
    line = _BULLET.sub("", line)
    line = _NUMBERED.sub("", line)
    line = _IMAGE.sub(r"\1", line)
    line = _LINK.sub(r"\1", line)
    line = _URL.sub(" ", line)
    line = _CODE.sub(r"\1", line)
    line = _BOLD.sub(r"\2", line)
    line = _STRIKE.sub(r"\1", line)
    line = _ITALIC_STAR.sub(r"\1", line)
    line = _ITALIC_UNDER.sub(r"\1", line)
    line = _STRAY_MARKS.sub("", line)
    if "|" in line:
        cells = [c.strip() for c in line.split("|")]
        line = ", ".join(c for c in cells if c)
    return line


def _strip_unspeakable(text: str) -> str:
    text = _EMOJI.sub("", text)
    out = []
    for ch in text:
        cat = unicodedata.category(ch)
        if ch in "\n\t\r":
            out.append(" ")
        elif cat in ("Cc", "Cf", "Co", "Cs", "Cn"):
            continue
        else:
            out.append(ch)
    return "".join(out)


def prepare_speech(sentence: str, language: str | None) -> str | None:
    """Return the text to speak for one sentence, or None if nothing speakable is left."""
    text = "\n".join(_strip_markdown(line) for line in sentence.split("\n"))
    text = _strip_unspeakable(text)
    lang = _language_key(language)
    if lang:
        before = text
        text = _speak_money(text, lang)
        if text != before:
            logger.debug("Money amount spoken (%s): %r -> %r", lang, before, text)
        for pattern, replacement in _RULES[lang]:
            text = pattern.sub(replacement, text)
    text = re.sub(r"\s+", " ", text).strip(" ,;")
    # speakable = at least one letter or digit
    if not any(ch.isalnum() for ch in text):
        return None
    return text
