"""PROJ-164 — does a fast-path match fit the wording of the part? Pure text rules, no I/O, no LLM.

Each check returns True when the match is REJECTED. Order of precedence in `reject_reason`:
time_reference, direction, timer_reference, domain.
"""
from __future__ import annotations

import re

_TOKEN_RE = re.compile(r"[\wäöüß]+(?:-[\wäöüß]+)*")

# --- direction -------------------------------------------------------------
_ON_WORDS = frozenset({
    "an", "ein", "auf", "anmachen", "anschalten", "einschalten", "anknipsen", "einmachen", "aktivieren",
    "öffnen", "öffne", "aufmachen", "aufmachst", "hoch", "on", "open", "enable", "activate"})
_OFF_WORDS = frozenset({
    "aus", "ab", "zu", "ausmachen", "ausschalten", "abschalten", "ausknipsen", "abstellen", "deaktivieren",
    "schließen", "schließe", "schliessen", "schliesse", "zumachen", "runter", "off", "close", "disable",
    "deactivate"})
_NUMBER_RE = re.compile(r"^\d")


def _direction_words(text: str) -> tuple[bool, bool]:
    tokens = _TOKEN_RE.findall(text.lower())
    on = off = False
    for i, t in enumerate(tokens):
        if t in _ON_WORDS:
            if t == "auf" and i + 1 < len(tokens) and _NUMBER_RE.match(tokens[i + 1]):
                continue  # "Rollo auf 50 Prozent": value, not direction
            on = True
        elif t in _OFF_WORDS:
            off = True
    return on, off


def _service_direction(service: str | None) -> str | None:
    s = service or ""
    if "turn_on" in s or "open" in s:
        return "on"
    if "turn_off" in s or "close" in s:
        return "off"
    return None


def direction_rejects(part: str, service: str | None) -> bool:
    on, off = _direction_words(part)
    if on and off:
        return True
    want = _service_direction(service)
    return (want == "on" and off) or (want == "off" and on)


# --- time reference --------------------------------------------------------
_TIME_RE = re.compile(
    r"\bum\s+\d{1,2}(?::\d{2}|\s*uhr)|\bum\s+\d{1,2}\s*(?:uhr)?\b(?=.*\buhr\b)|\b\d{1,2}[:.]\d{2}\s*uhr\b|"
    r"\bin\s+(?:\d+|einer|einem|ein|zwei|drei|vier|fünf|zehn|einer halben|einer viertel)\s*"
    r"(?:minuten?|min|stunden?|std|sekunden?|sek|tagen?|wochen?)\b|"
    r"\b(?:morgen|heute\s+(?:abend|nacht|morgen|mittag)|übermorgen|nachts|abends|morgens|"
    r"jeden\s+\w+|täglich|wöchentlich|später|danach|"
    r"wenn|sobald|falls|solange|bis\s+\d)\b|"
    r"\bat\s+\d{1,2}(?::\d{2})?\s*(?:am|pm|a\.m\.|p\.m\.|o'clock)?|"
    r"\bin\s+(?:\d+|an?|one|two|three|five|ten)\s+(?:minutes?|mins?|hours?|seconds?|days?)\b|"
    r"\b(?:tomorrow|tonight|every\s+\w+|daily|when|once|as soon as|later|if)\b")
_AT_RE = re.compile(r"\bat\s+\d")


def time_reference_rejects(part: str) -> bool:
    text = part.lower()
    m = _TIME_RE.search(text)
    if not m:
        return False
    if m.group(0).startswith("at ") and not _AT_RE.match(m.group(0)):
        return False
    return True


# --- timer reference -------------------------------------------------------
_TIMER_WORD_RE = re.compile(
    r"timer|stoppuhr|wecker|eieruhr|countdown|erinner|weck\s+mich|wecke\s+mich|alarm|reminder|"
    r"alarm\s+clock|stopwatch")
_DURATION_RE = re.compile(
    r"\d+(?:[.,]\d+)?\s*(?:minuten?|min|stunden?|std|sekunden?|sek|h|s|hours?|hrs?|minutes?|mins?|seconds?|secs?)\b|"
    r"\b(?:eine\s+halbe|halbe|eine|ein|einer)\s+(?:stunde|minute)\b|\b(?:viertelstunde|dreiviertelstunde)\b|"
    r"\b(?:half an hour|an hour|a minute)\b")


def timer_reference_rejects(part: str, action: str | None) -> bool:
    text = part.lower()
    if _TIMER_WORD_RE.search(text):
        return False
    return not (action == "set" and _DURATION_RE.search(text))


# --- domain ----------------------------------------------------------------
_DOMAIN_STEMS: dict[str, tuple[str, ...]] = {
    "light": ("hell", "dunkel", "licht", "lampe", "leuchte", "dimm", "light", "lamp", "bright", "dark", "dim"),
    "cover": ("rollo", "rolllad", "rollläd", "jalousie", "markise", "blind", "shutter", "curtain", "awning"),
    "climate": ("heizung", "thermostat", "temperatur", "warm", "kalt", "wärmer", "kälter", "heating",
                "cold", "colder", "warmer"),
    "fan": ("ventilator", "fan"),
    "switch": ("steckdose", "schalter", "socket", "outlet"),
}
_SINGLE_TOKEN_STEMS = frozenset({"fan", "dim", "dark", "light", "cold", "warm", "blind"})


def _domains_in(text: str) -> set[str]:
    found: set[str] = set()
    tokens = _TOKEN_RE.findall(text.lower())
    low = text.lower()
    for domain, stems in _DOMAIN_STEMS.items():
        for stem in stems:
            if stem in _SINGLE_TOKEN_STEMS:
                hit = any(t == stem or t.startswith(stem) and stem in ("dark", "light", "bright", "dim", "warm", "cold")
                          for t in tokens)
            else:
                hit = stem in low
            if hit:
                found.add(domain)
                break
    return found


def domain_rejects(part: str, domain: str | None, names_entity: bool) -> bool:
    if not domain or names_entity:
        return False
    found = _domains_in(part)
    return bool(found) and domain not in found


def has_domain_keyword(part: str) -> bool:
    return bool(_domains_in(part))


def reject_reason(
    part: str, domain: str | None, service: str | None, timer_action: str | None, names_entity: bool = False,
) -> str | None:
    """Reason why the match does not fit the part, or None. `timer_action` set → the match is a timer."""
    if timer_action is not None or domain == "timer":
        return "timer_reference" if timer_reference_rejects(part, timer_action) else None
    if time_reference_rejects(part):
        return "time_reference"
    if direction_rejects(part, service):
        return "direction"
    if domain_rejects(part, domain, names_entity):
        return "domain"
    return None
