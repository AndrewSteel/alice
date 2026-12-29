"""PROJ-173: amounts read from the settlement text with fixed rules, no LLM.

- the advance lump sum ("Vorabpauschale gem. § 18 InvStG") replaces the gross amount of the LLM (AK-59–62)
- only taxes printed before the final amount are kept, one entry per kind (AK-63–65, EC-14, EC-15)
"""
from __future__ import annotations

import re

from .normalize import TAX_TYPES, parse_number

_PAGE = re.compile(r"^## Seite (\d+)[ \t]*$", re.M)
# a number as printed on a settlement; a trailing "%" marks a rate, not an amount (checked after the whole
# number is matched, so that "25,00%" is not cut down to "25")
_NUMBER = re.compile(r"[-−]?\d[\d.,']*-?")
_PERCENT = re.compile(r"\s*%")
_ADVANCE = re.compile(r"vorabpauschale\s+gem(?:\.|ä(?:ß|ss))?\s*§\s*18\s+invstg", re.I)
_FINAL = re.compile(r"gesamtbetrag|endbetrag|zu\s+ihren\s+(?:gunsten|lasten)", re.I)
_TAX_LABELS = (
    ("foreign_withholding_tax", r"(?:ausländische[nr]?\s+|auslaendische[nr]?\s+)?quellensteuer"),
    ("capital_gains_tax", r"kapitalertrags?steuer"),
    ("solidarity_surcharge", r"solidaritätszuschlag|solidaritaetszuschlag"),
    ("church_tax", r"kirchensteuer"),
)
_LOOKAHEAD = 3  # the amount may stand in one of the next lines


def _amounts(text: str) -> list[float]:
    out = []
    for m in _NUMBER.finditer(text):
        if _PERCENT.match(text, m.end()):
            continue
        value = parse_number(m.group(0))
        if value is not None:
            out.append(value)
    return out


def _amount_after(lines: list[str], index: int, start: int, last: bool = False) -> float | None:
    """Amount of the label ending at `lines[index][start:]`: in the same line, else in the next lines.
    `last`: the last number of the line (a base amount may stand before the tax), else the first."""
    found = _amounts(lines[index][start:])
    if found:
        return found[-1] if last else found[0]
    for line in lines[index + 1:index + 1 + _LOOKAHEAD]:
        found = _amounts(line)
        if found:
            return found[0]
        if re.search(r"[A-Za-zÄÖÜäöü]{4,}", line):  # next label: no amount belongs to this one
            return None
    return None


def advance_lump_sum(content: str) -> float | None:
    """Printed amount of the "Vorabpauschale gem. § 18 InvStG", None if the line or its amount is missing."""
    lines = content.splitlines()
    for i, line in enumerate(lines):
        m = _ADVANCE.search(line)
        if m:
            value = _amount_after(lines, i, m.end())
            if value is not None:
                return value
    return None


def settlement_part(content: str) -> str:
    """Text before the final amount; without one the first page (EC-14)."""
    m = _FINAL.search(content)
    if m:
        return content[:m.start()]
    marks = list(_PAGE.finditer(content))
    return content[:marks[1].start()] if len(marks) > 1 else content


def printed_taxes(content: str, previous: list[dict] | None = None) -> list[dict]:
    """Taxes printed as own position before the final amount, in document order; a printed 0,00 is not
    stored (EC-15). The rate and currency come from the entry of the same kind in `previous` if present."""
    lines = settlement_part(content).splitlines()
    known = {t.get("type"): t for t in previous or []}
    out: list[dict] = []
    seen: set[str] = set()
    for i, line in enumerate(lines):
        for kind, pattern in _TAX_LABELS:
            m = re.search(pattern, line, re.I)
            if not m or kind in seen:
                continue
            seen.add(kind)
            value = _amount_after(lines, i, m.end(), last=True)
            if value:
                old = known.get(kind) or {}
                out.append({"type": kind, "rate": old.get("rate"), "amount": value, "currency": "EUR"})
            break
    return out
