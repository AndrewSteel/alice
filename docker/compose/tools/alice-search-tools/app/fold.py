"""PROJ-185: one spelling rule for every archive search (accents, umlauts, ß).

1. A letter with an accent equals its base letter (á = a, ñ = n, ç = c, also ø = o, ł = l), both directions.
2. ä, ö, ü equal ae, oe, ue **and** a, o, u. ß = ss, æ = ae, œ = oe.
3. "ue" and "u" are not equal to each other (same for ae/a, oe/o).
4. Case does not matter.

Implementation: every indexed text is stored in two spellings, `base` (umlauts reduced to the base letter) and
`expanded` (umlauts spelled ae/oe/ue); a typed word is looked up in the same two spellings, but a word without
umlaut has only one. So "Müller" is stored as "muller" + "mueller", "Muller" finds "muller", "Mueller" finds
"mueller", "Müller" finds both.

This file exists once per service that needs it (alice-search-tools, alice-rag-index, alice-wiki-view,
scripts/accent-fold-migration.py); tests/fold_cases.json holds the shared cases and the search-tools tests check
that all copies are identical.
"""
from __future__ import annotations

import re
import unicodedata

_EXTRA = {"ß": "ss", "æ": "ae", "œ": "oe", "ø": "o", "ł": "l", "đ": "d", "ð": "d", "ı": "i"}
_EXTRA_TABLE = str.maketrans(_EXTRA)
_UMLAUT = {"ä": "ae", "ö": "oe", "ü": "ue"}
_UMLAUT_TABLE = str.maketrans(_UMLAUT)
_HAS_UMLAUT = re.compile("[äöü]")
_WORD = re.compile(r"\w+")


def _prep(text) -> str:
    # NFC first: "a" + combining acute (macOS file names) becomes "á" (EC-1)
    return unicodedata.normalize("NFC", str(text or "")).lower()


def _strip(text: str) -> str:
    text = text.translate(_EXTRA_TABLE)
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


def base(text) -> str:
    """Lower case without accents; ä/ö/ü -> a/o/u, ß -> ss."""
    return _strip(_prep(text))


def expanded(text) -> str:
    """Like `base`, but ä/ö/ü -> ae/oe/ue."""
    return _strip(_prep(text).translate(_UMLAUT_TABLE))


def forms(text) -> list[str]:
    """The spellings under which a typed term is looked up (one, or two if it contains an umlaut)."""
    out = [base(text)]
    exp = expanded(text)
    if exp not in out:
        out.append(exp)
    return [f for f in out if f]


def index_text(text) -> str:
    """Text for a `*_fold` property: the base spelling, plus the expanded spelling of the words with an umlaut."""
    low = _prep(text)
    out = _strip(low)
    extra = [expanded(w) for w in _WORD.findall(low) if _HAS_UMLAUT.search(w)]
    return f"{out} {' '.join(extra)}" if extra else out


def index_list(values) -> list[str]:
    return [index_text(v) for v in values if v is not None]


def words(term) -> list[str]:
    """Words of a search term as the Weaviate word tokenizer splits them (the whole term if there is none)."""
    return _WORD.findall(_prep(term)) or ([_prep(term).strip()] if _prep(term).strip() else [])


def query_text(query) -> str:
    """Hybrid query: the typed words plus their folded spellings (BM25 over `text` and `text_fold`). The typed
    spelling stays in front, so a text with exactly this spelling scores higher (AK-7)."""
    typed = _WORD.findall(_prep(query))
    out = list(typed)
    for w in typed:
        for f in forms(w):
            if f not in out:
                out.append(f)
    return " ".join(out) if out else str(query)


def typed_boost(query, text) -> float:
    """0..1: share of the typed words that occur exactly as typed (case-insensitive) in `text`."""
    typed = list(dict.fromkeys(_WORD.findall(_prep(query))))
    if not typed:
        return 0.0
    have = set(_WORD.findall(_prep(text)))
    return sum(1 for w in typed if w in have) / len(typed)


# Properties that get a folded twin `<name>_fold` in the chunk collections (text: searchable, the others: filterable)
FOLD_PROPS = ("title", "sender", "recipient", "tags", "from_name", "from_address", "to_names", "to_addresses",
              "cc_names", "cc_addresses", "city", "district", "country")


def fold_props(props: dict) -> dict:
    """The `_fold` twins of the chunk properties in `props` (`text_fold` from `text`)."""
    out = {}
    if props.get("text") is not None:
        out["text_fold"] = index_text(props["text"])
    for name in FOLD_PROPS:
        v = props.get(name)
        if isinstance(v, str):
            out[f"{name}_fold"] = index_text(v)
        elif isinstance(v, list):
            out[f"{name}_fold"] = index_list(v)
    return out
