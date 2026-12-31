"""Keep a tool result within TOOL_RESULT_MAX_CHARS (PROJ-183).

Order, each step only if the previous one was not enough: (1) shorten the texts of all entries equally,
(2) shorten the secondary texts / lists, (3) leave out whole entries (the weakest first). An entry is never
cut in the middle; the result is never empty. Measured like alice-agent measures: the JSON as it goes to the model.
Identical copies in alice-search-tools, alice-wiki-view and alice-agent (separate containers).
"""
from __future__ import annotations

import copy
import json
import os
from typing import Callable

DEFAULT_LIMIT = 12000
REF_RESERVE = 16  # alice-agent adds `"ref": "S12"` to every hit (PROJ-151)


def result_limit() -> int:
    try:
        return max(500, int(os.environ.get("TOOL_RESULT_MAX_CHARS") or DEFAULT_LIMIT))
    except ValueError:
        return DEFAULT_LIMIT


def size(obj) -> int:
    return len(json.dumps(obj, ensure_ascii=False))


def clip(text, cap: int):
    """At most `cap` characters, marked with an ellipsis; cap <= 0 removes the text."""
    if not isinstance(text, str) or len(text) <= cap:
        return text
    return text[: cap - 1].rstrip() + "…" if cap > 1 else ""


def clip_passages(item: dict, cap: int) -> None:
    if item.get("passages"):
        item["passages"] = [dict(p, text=clip(p.get("text"), cap)) for p in item["passages"]] if cap > 0 else []


def clip_field(*names: str) -> Callable[[dict, int], None]:
    def apply(item: dict, cap: int) -> None:
        for n in names:
            if isinstance(item.get(n), str):
                item[n] = clip(item[n], cap) or None
    return apply


def longest(items: list[dict], *names: str, passages: bool = False) -> int:
    n = 0
    for it in items:
        for name in names:
            if isinstance(it.get(name), str):
                n = max(n, len(it[name]))
        if passages:
            n = max([n] + [len(p.get("text") or "") for p in it.get("passages") or []])
    return n


class Step:
    """A shortening step: `apply(item, cap)` on every entry, `top` = the largest cap that can matter."""

    def __init__(self, apply: Callable[[dict, int], None], top: Callable[[list[dict]], int]):
        self.apply, self.top = apply, top


def passage_step() -> Step:
    return Step(clip_passages, lambda items: longest(items, passages=True))


def field_step(*names: str) -> Step:
    return Step(clip_field(*names), lambda items: longest(items, *names))


def count_step(name: str) -> Step:
    """Shorten a list field to at most `cap` elements."""
    def apply(item, cap):
        if isinstance(item.get(name), list):
            item[name] = item[name][:cap]
    return Step(apply, lambda items: max([len(i.get(name) or []) for i in items] + [0]))


def fit_list(out: dict, limit: int, key: str = "results", steps: list[Step] = (),
             drop_index: Callable[[list[dict]], int] | None = None, reserve: int = REF_RESERVE,
             keep_full: bool = False, use_total: bool = True) -> dict:
    """Shrink `out[key]` until the result fits (in place). Returns `out`."""
    items = out.get(key)
    if not isinstance(items, list) or not items:
        return out

    def total(its) -> int:
        return size({**out, key: its}) + reserve * len(its) + 40  # 40: `texts_shortened`

    if total(items) <= limit:
        return out
    original = copy.deepcopy(items)
    found = len(items)
    changed_texts = False
    for step in steps:
        if total(items) <= limit:
            break
        hi = step.top(items)

        def trial(cap, base=items):
            cand = copy.deepcopy(base)
            for it in cand:
                step.apply(it, cap)
            return cand

        if hi <= 0:
            continue
        lo, best = 0, trial(0)
        if total(best) <= limit:   # find the largest cap that fits
            lo2, hi2 = 0, hi
            while lo2 < hi2:
                mid = (lo2 + hi2 + 1) // 2
                if total(trial(mid)) <= limit:
                    lo2 = mid
                else:
                    hi2 = mid - 1
            best = trial(lo2)
        items = best
        changed_texts = True
    dropped = 0
    pick = drop_index or (lambda its: len(its) - 1)
    note = 420  # room for `incomplete` and its note, added below
    while total(items) + (note if dropped else 0) > limit and len(items) > 1:
        items.pop(pick(items))
        dropped += 1
    if total(items) + (note if dropped else 0) > limit:   # one entry alone is too large: shorten its longest texts (EC-2)
        _squeeze(items[0], lambda: total(items) + (note if dropped else 0) - limit)
        changed_texts = True
    out[key] = items
    if "count" in out:
        out["count"] = len(items)
    if dropped:
        exact = use_total and isinstance(out.get("total"), int) and out["total"] >= found
        out["incomplete"] = {"shown": len(items), "found": out["total"] if exact else found,
                             "found_at_least": bool(out.get("more_available")) and not exact}
        out["incomplete_note"] = (f"Nur {len(items)} von {'mindestens ' if out['incomplete']['found_at_least'] else ''}"
                                  f"{out['incomplete']['found']} Einträgen sind hier enthalten (Größenlimit). Sage dem "
                                  "Nutzer nicht, die Liste sei vollständig; er kann genauer fragen.")
        if "more_available" in out:
            out["more_available"] = True
    elif changed_texts:
        out["texts_shortened"] = True
    if (dropped or changed_texts) and keep_full:
        out["_meta"] = {**(out.get("_meta") or {}), "full_results": original}
    return out


def _squeeze(item: dict, excess: Callable[[], int]) -> None:
    for _ in range(40):
        over = excess()
        if over <= 0:
            return
        slots = []

        def walk(node):
            for k, v in (node.items() if isinstance(node, dict) else enumerate(node)):
                if isinstance(v, str) and len(v) > 40:
                    slots.append((node, k))
                elif isinstance(v, (dict, list)):
                    walk(v)
        walk(item)
        if not slots:
            return
        node, k = max(slots, key=lambda s: len(s[0][s[1]]))
        node[k] = clip(node[k], max(30, len(node[k]) - over - 5))
