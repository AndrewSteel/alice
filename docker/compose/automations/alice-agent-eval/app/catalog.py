"""Question catalog of the agent measurement (PROJ-133): format, validation, rule-based scoring.

A catalog is a JSON file::

    {"version": 1, "questions": [
      {"id": "d1", "category": "dokument", "question": "...",
       "core": ["12,50", ["Strom", "Energie"]],     # every item must appear; a list = any of its alternatives
       "sources": ["Stromrechnung 2024"]}           # at least one must be named IN THE ANSWER TEXT
    ]}

Scoring is purely rule based (keywords/numbers), no LLM judge: reproducible and testable. Two separate values,
the same rule for every target:
  content: every core item stands in the answer text (only this one counts for the hurdle of the spike)
  source:  an expected source (title, id or wiki link) is named IN THE ANSWER TEXT. Source lists, tool results and
           preview cards a target delivers on the side never count (reported only).
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

CATEGORIES = ("dokument", "mehrschrittig", "mail", "wiki")
REASON_CORE_MISSING = "Kernaussage fehlt"
REASON_SOURCE_MISSING = "Quelle nicht genannt"
REASON_OK = "Kernaussage und Quelle im Antworttext"
REASON_ERROR = "Fehler/Zeitüberschreitung"


class CatalogError(Exception):
    """Invalid catalog; the message names the offending question and says what is wrong."""


@dataclass
class Question:
    id: str
    category: str
    question: str
    core: list[list[str]]
    sources: list[str]


@dataclass
class Answer:
    text: str = ""
    sources: list[str] = field(default_factory=list)      # delivered on the side; informational, never scored
    tool_calls: list = field(default_factory=list)        # as far as the target delivers them


@dataclass
class Verdict:
    content: bool   # core statement in the answer text
    source: bool    # expected source named in the answer text
    reason: str


def _items(value, label: str, qid: str) -> list[list[str]]:
    if not isinstance(value, list) or not value:
        raise CatalogError(f"Frage '{qid}': '{label}' fehlt oder ist leer (Liste mit mindestens einem Eintrag erwartet)")
    out: list[list[str]] = []
    for item in value:
        alts = [item] if isinstance(item, str) else item
        if (not isinstance(alts, list) or not alts
                or not all(isinstance(a, str) and a.strip() for a in alts)):
            raise CatalogError(f"Frage '{qid}': '{label}' enthält einen ungültigen Eintrag: {item!r}")
        out.append([a.strip() for a in alts])
    return out


def parse_catalog(data) -> list[Question]:
    if not isinstance(data, dict) or not isinstance(data.get("questions"), list) or not data["questions"]:
        raise CatalogError("Katalog ungültig: Objekt mit nicht-leerer Liste 'questions' erwartet")
    seen: set[str] = set()
    out: list[Question] = []
    for n, raw in enumerate(data["questions"], 1):
        if not isinstance(raw, dict):
            raise CatalogError(f"Frage Nr. {n}: Objekt erwartet")
        qid = str(raw.get("id") or "").strip()
        if not qid:
            raise CatalogError(f"Frage Nr. {n}: 'id' fehlt")
        if qid in seen:
            raise CatalogError(f"Frage '{qid}': 'id' kommt mehrfach vor")
        seen.add(qid)
        text = raw.get("question")
        if not isinstance(text, str) or not text.strip():
            raise CatalogError(f"Frage '{qid}': 'question' fehlt")
        category = raw.get("category")
        if category not in CATEGORIES:
            raise CatalogError(f"Frage '{qid}': unbekannte Kategorie {category!r} (erlaubt: {', '.join(CATEGORIES)})")
        core = _items(raw.get("core"), "core (erwartete Kernaussage)", qid)
        sources = [a for alts in _items(raw.get("sources"), "sources (erwartete Quelle)", qid) for a in alts]
        out.append(Question(qid, category, text.strip(), core, sources))
    return out


def load_catalog(path: str) -> list[Question]:
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        raise CatalogError(f"Katalogdatei nicht gefunden: {path}") from None
    except (OSError, ValueError) as exc:
        raise CatalogError(f"Katalogdatei nicht lesbar ({path}): {exc}") from None
    return parse_catalog(data)


_THOUSANDS = re.compile(r"(?<=\d)\.(?=\d{3}(?!\d))")
_DECIMAL_COMMA = re.compile(r"(?<=\d),(?=\d)")


def normalize(text: str) -> str:
    """Case-insensitive, whitespace-collapsed, German number format (1.234,50) reduced to 1234.50."""
    t = text.casefold()
    t = _THOUSANDS.sub("", t)
    t = _DECIMAL_COMMA.sub(".", t)
    return re.sub(r"\s+", " ", t).strip()


def _has(haystack: str, needle: str) -> bool:
    return normalize(needle) in haystack


def score(q: Question, ans: Answer) -> Verdict:
    """Content and source are judged independently, both on the answer text only."""
    text = normalize(ans.text)
    content = all(any(_has(text, alt) for alt in alts) for alts in q.core)
    source = any(_has(text, s) for s in q.sources)
    if not content:
        reason = REASON_CORE_MISSING + ("" if source else "; " + REASON_SOURCE_MISSING)
    else:
        reason = REASON_OK if source else REASON_SOURCE_MISSING
    return Verdict(content, source, reason)
