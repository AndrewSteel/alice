"""
Review needs (PROJ-176): documents that were processed without error but whose content is
conspicuous. The flags are derived on every call from the document and finance tables (never
stored); only the admin's checks are stored (alice.etl_review_checks).

A flag has a comparison value. A check is valid while its stored value equals the current one, so a
changed value makes the case open again by itself and a rebuild of the document data keeps the check.
Nothing here writes document data, finance data or stage states (AK-23).
"""
from __future__ import annotations

import json
from datetime import datetime

from .queries import like_pattern

FLAGS = ("balance_mismatch", "line_items_mismatch", "amount_mismatch", "settlement_without_transaction",
         "cancellation_unmatched", "classification_uncertain", "summary_language_uncertain")
STATUSES = ("open", "checked", "all")
MAX_VALUE_CHARS = 2000

# Mirror of REQUIRED/ACTIONS in alice-document-database (convert.py): what a transaction needs.
_ACTIONS = "'buy', 'sell', 'reinvest', 'dividend', 'distribution', 'cancellation', 'advance_lump_sum'"
_MISSING = f"""array_remove(ARRAY[
    CASE WHEN lower(btrim(coalesce(x.transaction_type, ''))) NOT IN ({_ACTIONS}) THEN 'action' END,
    CASE WHEN nullif(btrim(coalesce(x.depot_number, '')), '') IS NULL THEN 'depot_number' END,
    CASE WHEN nullif(btrim(coalesce(x.isin, '')), '') IS NULL THEN 'isin' END,
    CASE WHEN x.transaction_date IS NULL THEN 'transaction_date' END,
    CASE WHEN x.quantity IS NULL THEN 'quantity' END,
    CASE WHEN x.gross_amount IS NULL THEN 'gross_amount' END], NULL)"""

# (source_id, flag, compare, vals) per flag; `vals` holds the short information of the list.
FLAGS_SQL = f"""(
    SELECT x.document_id AS source_id, 'balance_mismatch'::text AS flag,
           coalesce(trim_scale(x.balance_difference)::text, '') AS compare,
           jsonb_build_object('difference', x.balance_difference, 'currency', x.currency) AS vals
      FROM alice.doc_bank_statements x WHERE x.balance_mismatch
    UNION ALL
    SELECT x.document_id, 'line_items_mismatch', coalesce(trim_scale(x.line_items_difference)::text, ''),
           jsonb_build_object('difference', x.line_items_difference, 'currency', x.currency)
      FROM alice.doc_invoices x WHERE x.line_items_mismatch
    UNION ALL
    SELECT x.document_id, 'amount_mismatch', coalesce(trim_scale(x.amount_difference)::text, ''),
           jsonb_build_object('difference', x.amount_difference, 'currency', coalesce(x.gross_currency, x.currency))
      FROM alice.doc_security_settlements x WHERE x.amount_mismatch
    UNION ALL
    SELECT x.document_id, 'settlement_without_transaction', array_to_string({_MISSING}, ','),
           jsonb_build_object('missing', to_jsonb({_MISSING}))
      FROM alice.doc_security_settlements x
     WHERE EXISTS (SELECT 1 FROM alice.source_stages st WHERE st.source_id = x.document_id
                      AND st.stage = 'database' AND st.state = 'done')
       AND NOT EXISTS (SELECT 1 FROM alice.fin_transactions t WHERE t.document_id = x.document_id)
    UNION ALL
    SELECT x.document_id, 'cancellation_unmatched', coalesce(x.cancelled_order_number, ''),
           jsonb_build_object('order_number', x.order_number, 'cancelled_order_number', x.cancelled_order_number,
                              'depot_number', dp.depot_number, 'isin', x.isin)
      FROM alice.fin_transactions x JOIN alice.fin_depots dp ON dp.id = x.depot_id WHERE x.cancellation_unmatched
    UNION ALL
    SELECT x.id, 'classification_uncertain', coalesce(x.type, ''),
           jsonb_build_object('type', x.type, 'confidence', x.classification_confidence)
      FROM alice.doc_documents x WHERE x.classification_uncertain
    UNION ALL
    SELECT x.id, 'summary_language_uncertain', md5(coalesce(x.summary, '')),
           jsonb_build_object('summary', left(x.summary, {MAX_VALUE_CHARS}))
      FROM alice.doc_documents x WHERE x.summary_language_uncertain
) f"""

# Live flags of not deleted sources with their check (valid only for an equal comparison value).
BASE = f"""
    FROM {FLAGS_SQL}
    JOIN alice.sources s ON s.id = f.source_id AND NOT s.deleted
    JOIN alice.doc_documents d ON d.id = f.source_id
    LEFT JOIN alice.etl_review_checks c
           ON c.source_id = f.source_id AND c.flag = f.flag AND c.compare_value = f.compare
"""


def _iso(v):
    return v.isoformat() if isinstance(v, datetime) else v


def _item(r) -> dict:
    out = {"id": r["source_id"], "title": r["title"], "type": r["type"], "document_date": _iso(r["document_date"]),
           "flag": r["flag"], "compare_value": r["compare"], "checked": r["checked_at"] is not None,
           "checked_by": r["checked_by"], "checked_at": _iso(r["checked_at"]),
           "values": json.loads(r["vals"])}
    conf = out["values"].get("confidence")
    if conf is not None:  # fraction 0..1 → percent
        c = float(conf)
        out["values"]["confidence"] = round(c * 100 if c <= 1 else c, 1)
    return out


async def counts(con) -> dict:
    """Open and checked cases per flag (all seven, also 0) and the open total (AK-2)."""
    rows = await con.fetch(f"SELECT f.flag, (c.source_id IS NOT NULL) AS checked, count(*) AS n {BASE} "
                           f"GROUP BY 1, 2")
    flags = {k: {"open": 0, "checked": 0} for k in FLAGS}
    for r in rows:
        flags[r["flag"]]["checked" if r["checked"] else "open"] = r["n"]
    return {"open": sum(v["open"] for v in flags.values()), "flags": flags}


async def open_total(con) -> int:
    return await con.fetchval(f"SELECT count(*) {BASE} WHERE c.source_id IS NULL")


async def items(con, flag: str | None, status: str, q: str | None, limit: int, offset: int) -> dict:
    """One page of cases, newest document date first, without date last (AK-3–7, AK-17)."""
    conds, args = [], []

    def add(cond: str, value):
        args.append(value)
        conds.append(cond % len(args))

    if flag:
        add("f.flag = $%d", flag)
    if status == "open":
        conds.append("c.source_id IS NULL")
    elif status == "checked":
        conds.append("c.source_id IS NOT NULL")
    q = (q or "").strip()
    if q:
        args.append(q.lower())
        args.append(like_pattern(q))
        conds.append(f"(s.id = ${len(args) - 1} OR s.title ILIKE ${len(args)} ESCAPE '\\')")
    where = ("WHERE " + " AND ".join(conds)) if conds else ""
    total = await con.fetchval(f"SELECT count(*) {BASE} {where}", *args)
    n = len(args)
    rows = await con.fetch(
        f"SELECT f.source_id, f.flag, f.compare, f.vals::text AS vals, s.title, d.type, d.document_date, "
        f"c.checked_by, c.checked_at {BASE} {where} "
        f"ORDER BY d.document_date DESC NULLS LAST, f.source_id, f.flag LIMIT ${n + 1} OFFSET ${n + 2}",
        *args, limit, offset)
    return {"total": total, "items": [_item(r) for r in rows]}


async def _current(con, source_id: str, flag: str):
    return await con.fetchrow(
        f"SELECT f.source_id, f.flag, f.compare, f.vals::text AS vals, s.title, d.type, d.document_date, "
        f"c.checked_by, c.checked_at {BASE} WHERE f.source_id = $1 AND f.flag = $2", source_id, flag)


class NotFlagged(Exception):
    """The source has no such flag any more (or never had)."""


class Changed(Exception):
    """The comparison value changed since the admin looked at it (EC-2)."""


async def check(pool, source_id: str, flag: str, compare_value: str, admin: str) -> dict:
    """Mark one case as checked. Only the value the admin saw can be checked; a second identical call
    changes nothing (EC-3)."""
    async with pool.acquire() as con, con.transaction():
        cur = await _current(con, source_id, flag)
        if cur is None:
            raise NotFlagged(f"Quelle {source_id} hat keinen Prüfbedarf {flag}")
        if cur["compare"] != compare_value:
            raise Changed("Der Wert hat sich geändert, bitte neu prüfen")
        res = await con.execute(
            "INSERT INTO alice.etl_review_checks (source_id, flag, compare_value, checked_by) VALUES ($1, $2, $3, $4) "
            "ON CONFLICT (source_id, flag) DO UPDATE SET compare_value = EXCLUDED.compare_value, "
            "checked_by = EXCLUDED.checked_by, checked_at = NOW() "
            "WHERE alice.etl_review_checks.compare_value IS DISTINCT FROM EXCLUDED.compare_value",
            source_id, flag, compare_value, admin)
        changed = res.endswith(" 1")
        if changed:
            await _event(con, source_id, "review_checked", f"Review need {flag} marked as checked by {admin}")
    return {"id": source_id, "flag": flag, "checked": True, "changed": changed}


async def uncheck(pool, source_id: str, flag: str, admin: str) -> dict:
    """Take a check back; nothing to take back is no error (EC-3)."""
    async with pool.acquire() as con, con.transaction():
        res = await con.execute("DELETE FROM alice.etl_review_checks WHERE source_id = $1 AND flag = $2",
                                source_id, flag)
        changed = res.endswith(" 1")
        if changed:
            await _event(con, source_id, "review_unchecked", f"Check of review need {flag} taken back by {admin}")
    return {"id": source_id, "flag": flag, "checked": False, "changed": changed}


async def _event(con, source_id: str, event: str, message: str):
    await con.execute("INSERT INTO alice.source_events (source_id, level, event, message) VALUES ($1, 'info', $2, $3)",
                      source_id, event, message)


# ---------------------------------------------------------------- detail
async def detail(con, source_id: str) -> list[dict]:
    """Flags of one source with all values behind them (AK-10–13); [] without flags."""
    rows = await con.fetch(
        f"SELECT f.source_id, f.flag, f.compare, f.vals::text AS vals, s.title, d.type, d.document_date, "
        f"c.checked_by, c.checked_at {BASE} WHERE f.source_id = $1 ORDER BY array_position($2::text[], f.flag)",
        source_id, list(FLAGS))
    out = []
    for r in rows:
        it = _item(r)
        it["values"] = await _values(con, source_id, r["flag"], it["values"])
        out.append(it)
    return out


async def _values(con, sid: str, flag: str, vals: dict) -> dict:
    if flag == "balance_mismatch":
        r = await con.fetchrow(
            "SELECT bs.opening_balance, bs.closing_balance, bs.balance_difference, bs.currency, "
            "(SELECT sum(amount) FROM alice.doc_bank_transactions t WHERE t.document_id = bs.document_id) AS booked "
            "FROM alice.doc_bank_statements bs WHERE bs.document_id = $1", sid)
        opening, booked = r["opening_balance"], r["booked"] if r["booked"] is not None else 0
        return {"opening_balance": opening, "booked_sum": booked,
                "expected_closing": None if opening is None else opening + booked,
                "closing_balance": r["closing_balance"], "difference": r["balance_difference"],
                "currency": r["currency"]}
    if flag == "line_items_mismatch":
        r = await con.fetchrow(
            "SELECT i.amount_net, i.amount_gross, i.line_items_difference, i.currency, "
            "(SELECT sum(amount) FROM alice.doc_invoice_line_items l WHERE l.document_id = i.document_id) AS items "
            "FROM alice.doc_invoices i WHERE i.document_id = $1", sid)
        return {"items_sum": r["items"], "net": r["amount_net"], "gross": r["amount_gross"],
                "difference": r["line_items_difference"], "currency": r["currency"]}
    if flag == "amount_mismatch":
        r = await con.fetchrow(
            "SELECT x.transaction_type, x.quantity, x.price, x.price_currency, x.exchange_rate, "
            "x.exchange_rate_currency, x.gross_amount, x.gross_currency, x.settlement_amount, x.currency, "
            "x.amount_difference, "
            "(SELECT sum(f.amount) FROM alice.fin_fees f JOIN alice.fin_transactions t ON t.id = f.transaction_id "
            "  WHERE t.document_id = x.document_id) AS fees, "
            "(SELECT sum(f.amount) FROM alice.fin_taxes f JOIN alice.fin_transactions t ON t.id = f.transaction_id "
            "  WHERE t.document_id = x.document_id) AS taxes "
            "FROM alice.doc_security_settlements x WHERE x.document_id = $1", sid)
        return {"action": r["transaction_type"], "quantity": r["quantity"], "price": r["price"],
                "price_currency": r["price_currency"], "exchange_rate": r["exchange_rate"],
                "exchange_rate_currency": r["exchange_rate_currency"], "gross": r["gross_amount"],
                "gross_currency": r["gross_currency"], "fees": r["fees"], "taxes": r["taxes"],
                "final_amount": r["settlement_amount"], "difference": r["amount_difference"],
                "currency": r["currency"]}
    return vals
