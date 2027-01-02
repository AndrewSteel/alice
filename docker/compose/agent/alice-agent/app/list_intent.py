"""PROJ-188: list or archive? Rule-based decision for messages with a list trigger (no LLM).

The old pre-check sent every word ending in "liste", the verb "Liste"/"list" and weak words ("fällig", "Frist" ...)
to the lists tools. Here the first matching row of the table in the spec decides:
1. reply to an open lists question -> lists (handled by the caller)
2. "Liste"/"list" as a verb does not count, the rest of the sentence decides
3. order with an old trigger -> lists
4. question naming archive / document / mail / wiki as place -> archive
5. question with a list term or the name of an own list -> lists
6. question with an archive word -> archive
7. question with a word ending in "liste" without such an own list -> archive
8. everything else -> None (as before)
"""
from __future__ import annotations

import difflib
import re
from dataclasses import dataclass

from . import answer_quality

fold = answer_quality.fold

# "Liste mir alle ... auf", "Liste meine Aufgaben auf", "List all invoices": the verb, not the noun.
_VERB_START = re.compile(
    r"^\s*(?:bitte\s+)?(?:liste|list)\b(?=\s+(?:mir|uns|alle|alles|all|me|us|die|den|meine|meinen|my|the|bitte)\b)",
    re.IGNORECASE)
_VERB_TRAILING_PARTICLE = re.compile(r"^\s*(?:bitte\s+)?(?:liste|list)\b(?=.*\bauf\s*[.!?]*\s*$)", re.IGNORECASE)
_AUFLISTEN = re.compile(r"\bauf-?list\w*", re.IGNORECASE)
_TRAILING_AUF = re.compile(r"\s+auf\s*([.!?]*)\s*$", re.IGNORECASE)


def strip_verb(message: str) -> tuple[str, bool]:
    """(message without the verb "Liste"/"list" and its particle "auf", whether a verb was found)."""
    text = message or ""
    found = False
    m = _VERB_START.match(text) or _VERB_TRAILING_PARTICLE.match(text)
    if m:
        text, found = text[m.end():].strip(), True
        text = _TRAILING_AUF.sub(r"\1", text).strip()
    if _AUFLISTEN.search(text):    # "Kannst du mir alle Rechnungen auflisten?"
        text, found = _AUFLISTEN.sub("", text).strip(), True
    return text, found


# --------------------------------------------------------------------------------------------------------------
# Words (folded text: lower case, ae/oe/ue)
# --------------------------------------------------------------------------------------------------------------
_WEAK = re.compile(r"faellig|\bfrist|spaetestens|erledigt\b|\bdue\b|overdue|deadline|shopping")
_PLACE = re.compile(r"archiv|dokument|\be-?mails?\b|\bmails?\b|\bwiki\b|\bdocuments?\b|\bemails?\b|\bmail\b")
_LIST_TERM = re.compile(
    r"einkaufs(?:liste|zettel)|aufgabe|\bto-?dos?\b|todo-?liste|\bmeine listen?\b|\bwelche listen\b|"
    r"\bauf (?:der|die|dem|meiner|meine|unserer|unsere) liste\b|\bmeiner liste\b|\bunsere listen?\b|"
    r"shopping list|\btasks?\b|\bmy lists?\b|\bwhich lists\b|\bon (?:the|my|our) list\b|\bgrocery list")
_ORDER = re.compile(
    r"\b(setz\w*|schreib\w*|fueg\w*|pack\w*|trag\w*|notier\w*|merk\w*|hak\w*|abhak\w*|loesch\w*|entfern\w*|"
    r"streich\w*|nimm|aender\w*|verschieb\w*|umbenenn\w*|benenn\w*|leg\b.*\ban|erstell\w*|"
    r"add|remove|delete|rename|tick|create|put|mark)\b")
_QUESTION = re.compile(
    r"^\s*(?:was|welche\w*|wie|wann|wo|wer|wem|wen|wieviel\w*|steht|stehen|hab\w*|hat|gibt|ist|sind|war|kann\w*|"
    r"zeig\w*|lies|nenn\w*|sag\w*|gib|find\w*|such\w*|what|which|when|where|who|how|is|are|was|do|does|did|"
    r"show|tell|find|search|give|any|can|could)\b|\?\s*$")
_LISTE_WORD = re.compile(r"\b\w+liste\b|\b\w+list\b|\b(?!my\b|the\b|our\b|a\b|this\b)\w+ list\b")
_NEW_LIST_WORD = re.compile(r"\b(\w+)\s*(liste|list)\b|\b(liste|list)\s+(\w+)\b")

_FILLER = {"die", "der", "den", "das", "meine", "meiner", "meinen", "mein", "unsere", "unserer", "unseren", "unser",
           "liste", "list", "the", "my", "our", "gemeinsame", "gemeinsamen", "private", "privaten"}


def _norm(s: str) -> str:
    s = (s or "").lower().replace("ß", "ss")
    s = re.sub(r"[^\w\s]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _core(name: str) -> str:
    """Same rule as `list_core` in alice-lists: 'die Baumarktliste' -> 'baumarkt'."""
    core = " ".join(t for t in _norm(name).split() if t not in _FILLER)
    for suffix in ("liste", "list"):
        if core.endswith(suffix) and len(core) - len(suffix) >= 3:
            return core[: -len(suffix)].rstrip(" -")
    return core


def _same(query: str, core: str) -> bool:
    """Same comparison as `match_names` in alice-lists (exact, containment, similarity >= 0.8)."""
    q = _core(query)
    if not q or not core:
        return False
    return (q == core or (len(q) >= 3 and q in core) or (len(core) >= 3 and core in q)
            or difflib.SequenceMatcher(None, q, core).ratio() >= 0.8)


def _names_own_list(text: str, names: list[str]) -> bool:
    """A word on "...liste" (or "Liste X" / "X Liste") in the message matches one of the user's own lists."""
    cores = [c for c in (_core(n) for n in names) if c]
    if not cores:
        return False
    candidates = [m.group(0) for m in _LISTE_WORD.finditer(text)]
    for m in _NEW_LIST_WORD.finditer(text):
        candidates.append(" ".join(g for g in m.groups() if g))
    return any(_same(cand, c) for cand in candidates for c in cores)


# --------------------------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Intent:
    target: str | None = None      # "lists" | "archive" | None (decide as before)
    weak: bool = False             # archive target with a weak trigger: the tasks are checked after an empty archive
    lists_down: bool = False       # the own lists were not readable when "...liste" was judged (EC-1)


def decide(message: str, names: list[str] | None, *, old_kind: str | None, open_question: bool = False,
           archive_access: bool = True) -> Intent:
    """`names`: names of the lists visible to the user, None when the lists service could not be asked.
    `old_kind`: result of `lists_tools.classify` (the old trigger)."""
    if open_question or not archive_access or old_kind == "calendar":
        return Intent()
    text, verb = strip_verb(message)
    folded = fold(text)
    question = verb or bool(_QUESTION.search(folded))
    if not question or (_ORDER.search(folded) and not verb):
        # An order (or a statement such as "Rechnung bezahlen, spätestens Freitag") goes to the lists as before.
        return Intent("lists") if old_kind in ("lists", "lists_soft") else Intent()
    weak = bool(_WEAK.search(folded))
    if _PLACE.search(folded):
        return Intent("archive", weak)
    if _LIST_TERM.search(folded) or (names and _names_own_list(folded, names)):
        return Intent("lists")
    if answer_quality._OWN_DATA.search(folded):
        return Intent("archive", weak)
    if _LISTE_WORD.search(folded):
        return Intent("archive", lists_down=names is None)
    return Intent()
