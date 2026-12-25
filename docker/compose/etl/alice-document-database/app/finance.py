"""Pure rules of the finance data (PROJ-173): which transaction is a duplicate, which cancellation
cancels which settlement. No database access; `store.py` applies the result.

Input: all transactions of one depot + ISIN as dicts with `id`, `action`, `order_number`,
`cancelled_order_number` (only cancellations), `captured`
(datetime or None), `document_id`. Order of "earlier": (captured, document id); no capture time counts
as latest.

Rules:
- Duplicate: same order number + action, a later source of the group points to the earliest one.
  Without an order number never.
- Cancellation (`cancellation`) cancels the earliest not yet cancelled original (no cancellation, no
  duplicate) whose order number is the cancelled order number of the cancellation (the cancellation has
  its own, new order number), in whatever order the sources arrived.
- A cancellation without cancelled order number, of an original that was already cancelled or has none,
  and a cancellation that is a duplicate of another cancellation (same own order number) is
  `cancellation_unmatched`.
- A correction (same order number, captured after the cancellation and its original) is no duplicate of
  the cancelled original.
"""
from __future__ import annotations

from datetime import datetime, timezone

_LATEST = datetime.max.replace(tzinfo=timezone.utc)


def _key(tx: dict):
    return (tx["captured"] or _LATEST, tx["document_id"])


def resolve(txs: list[dict]) -> dict[int, dict]:
    """id -> {duplicate_of, cancelled, cancelled_by, cancels, cancellation_unmatched} for every transaction."""
    out = {t["id"]: {"duplicate_of": None, "cancelled": False, "cancelled_by": None, "cancels": None,
                     "cancellation_unmatched": t["action"] == "cancellation"} for t in txs}
    by_id = {t["id"]: t for t in txs}
    stornos = sorted((t for t in txs if t["action"] == "cancellation"), key=_key)
    # cancellations are duplicates only among themselves
    first_storno: dict[str, dict] = {}
    open_stornos = []
    for s in stornos:
        order = s["order_number"]
        if order:
            if order in first_storno:
                out[s["id"]]["duplicate_of"] = first_storno[order]["id"]
                continue
            first_storno[order] = s
        if s.get("cancelled_order_number"):  # without it the cancellation stays unmatched
            open_stornos.append(s)

    round_txs = sorted((t for t in txs if t["action"] != "cancellation"), key=_key)
    while round_txs:
        originals: dict[tuple, dict] = {}
        dups: list[tuple[dict, dict]] = []  # (duplicate, its original)
        for t in round_txs:
            if not t["order_number"]:
                continue
            group = (t["order_number"], t["action"])
            if group in originals:
                out[t["id"]]["duplicate_of"] = originals[group]["id"]
                dups.append((t, originals[group]))
            else:
                originals[group] = t
        cancelled_by: dict[int, dict] = {}  # original id -> cancellation
        still_open = []
        for s in open_stornos:
            cands = sorted((o for (order, _), o in originals.items()
                            if order == s["cancelled_order_number"] and o["id"] not in cancelled_by), key=_key)
            if cands:
                cancelled_by[cands[0]["id"]] = s
                out[cands[0]["id"]].update(cancelled=True, cancelled_by=s["id"])
                out[s["id"]].update(cancelled=True, cancels=cands[0]["id"], cancellation_unmatched=False)
            else:
                still_open.append(s)
        open_stornos = still_open
        # corrections after a cancellation start a new round
        nxt = []
        for dup, orig in dups:
            s = cancelled_by.get(orig["id"])
            if s and _key(orig) < _key(s) < _key(dup):
                out[dup["id"]]["duplicate_of"] = None
                nxt.append(by_id[dup["id"]])
        round_txs = sorted(nxt, key=_key)
    for t in txs:  # a duplicate of a cancellation never counts as matched
        if out[t["id"]]["duplicate_of"] is not None and t["action"] == "cancellation":
            out[t["id"]]["cancellation_unmatched"] = True
    return out
