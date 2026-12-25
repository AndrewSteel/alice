"""Writes the rows of one document into alice.doc_* — always the complete state in one transaction
(AK-14–19) — and determines the duplicate marks of the bookings of the affected accounts (AK-22–26).
"""
from __future__ import annotations

import asyncio
import json

import asyncpg

from . import finance
from .convert import DETAIL, DETAIL_TABLE, LINE_ITEM, TRANSACTION, Document

# Errors that mean "PostgreSQL not reachable right now" (AK-30): no failed attempt.
UNAVAILABLE = (OSError, asyncio.TimeoutError, asyncpg.PostgresConnectionError, asyncpg.InterfaceError,
               asyncpg.CannotConnectNowError, asyncpg.TooManyConnectionsError)

_IBAN_SQL = "upper(regexp_replace(bs.iban, '\\s', '', 'g'))"

# Duplicate marks of all bookings of one account (IBAN), from scratch. A booking is a possible duplicate
# if another statement of the same IBAN that was captured earlier (tie: smaller id) has a booking with
# the same booking date, amount and purpose (both missing counts as equal, EC-8); it points to the
# matching booking of the earliest such statement. Bookings without date or amount are never compared.
_DEDUP_SQL = f"""
WITH t AS (
    SELECT bt.id, bt.document_id, bt.position, bt.booking_date, bt.amount, COALESCE(bt.purpose, '') AS purpose,
           COALESCE(d.captured, 'infinity'::timestamptz) AS captured
      FROM alice.doc_bank_transactions bt
      JOIN alice.doc_bank_statements bs ON bs.document_id = bt.document_id
      JOIN alice.doc_documents d ON d.id = bt.document_id
     WHERE {_IBAN_SQL} = $1
), marks AS (
    SELECT t.id,
           (SELECT o.id FROM t o
             WHERE o.document_id <> t.document_id
               AND o.booking_date = t.booking_date AND o.amount = t.amount AND o.purpose = t.purpose
               AND (o.captured, o.document_id) < (t.captured, t.document_id)
             ORDER BY o.captured, o.document_id, o.position
             LIMIT 1) AS original
      FROM t
)
UPDATE alice.doc_bank_transactions bt
   SET duplicate_of = marks.original
  FROM marks
 WHERE bt.id = marks.id AND bt.duplicate_of IS DISTINCT FROM marks.original
"""

_DOC_COLS = ("id", "type", "title", "summary", "tags", "document_date", "document_period", "sender", "sender_original", "recipient",
             "recipient_original", "language",
             "classification_confidence", "classification_uncertain", "summary_language_uncertain",
             "modified", "captured", "markdown_path", "locations")
_LINE_COLS = ("position", *LINE_ITEM)
_TX_COLS = ("position", *TRANSACTION, "currency")
_PG_TYPES = {"text": "text", "number": "numeric", "date": "date", "bool": "boolean", "int": "int"}
_LINE_TYPES = ["int"] + [LINE_ITEM[c] for c in LINE_ITEM]
_TX_TYPES = ["int"] + [TRANSACTION[c] for c in TRANSACTION] + ["text"]


def _insert(table: str, cols) -> str:
    return (f"INSERT INTO alice.{table} ({', '.join(cols)}) "
            f"VALUES ({', '.join(f'${i + 1}' for i in range(len(cols)))})")


def _insert_many(table: str, cols, types) -> str:
    """One statement for all rows (thousands of bookings, EC-6): unnest of one array per column."""
    arrays = ", ".join(f"${i + 2}::{_PG_TYPES[t]}[]" for i, t in enumerate(types))
    return (f"INSERT INTO alice.{table} (document_id, {', '.join(cols)}) "
            f"SELECT $1, * FROM unnest({arrays})")


_FIN_COLS = ("document_id", "depot_id", "isin", "action", "quantity", "price", "price_currency", "trade_date",
             "value_date", "exchange", "gross_amount", "gross_currency", "exchange_rate", "exchange_rate_currency",
             "dividend_per_unit", "dividend_currency", "dividend_per_unit_exempt", "dividend_exempt_currency",
             "order_number", "cancelled_order_number", "captured", "amount_mismatch",
             "amount_difference")

_OLD_KEYS_SQL = """SELECT d.bank, d.depot_number, t.isin FROM alice.fin_transactions t
                     JOIN alice.fin_depots d ON d.id = t.depot_id WHERE t.document_id = $1"""

_GROUP_SQL = """SELECT t.id, t.action, t.order_number, t.cancelled_order_number, t.captured, t.document_id FROM alice.fin_transactions t
                  JOIN alice.fin_depots d ON d.id = t.depot_id
                 WHERE COALESCE(d.bank, '') = COALESCE($1, '') AND d.depot_number = $2 AND t.isin = $3"""

_FIN_UPDATE_SQL = """
UPDATE alice.fin_transactions t
   SET duplicate_of = m.duplicate_of, cancelled = m.cancelled, cancelled_by = m.cancelled_by,
       cancels = m.cancels, cancellation_unmatched = m.unmatched
  FROM unnest($1::bigint[], $2::bigint[], $3::boolean[], $4::bigint[], $5::bigint[], $6::boolean[])
       AS m(id, duplicate_of, cancelled, cancelled_by, cancels, unmatched)
 WHERE t.id = m.id"""

# Master data from the settlement with the latest trade date (tie: later captured, then id)
_STAMM_SQL = """
UPDATE alice.fin_instruments i
   SET wkn = l.wkn, name = l.security_name
  FROM (SELECT DISTINCT ON (t.isin) t.isin, s.wkn, s.security_name FROM alice.fin_transactions t
          JOIN alice.doc_security_settlements s ON s.document_id = t.document_id
         WHERE t.isin = ANY($1::text[])
         ORDER BY t.isin, t.trade_date DESC, t.captured DESC NULLS LAST, t.document_id DESC) l
 WHERE i.isin = l.isin;
"""
_DEPOT_STAMM_SQL = """
UPDATE alice.fin_depots d SET account_holder = l.account_holder
  FROM (SELECT DISTINCT ON (t.depot_id) t.depot_id, s.account_holder FROM alice.fin_transactions t
          JOIN alice.doc_security_settlements s ON s.document_id = t.document_id
         WHERE t.depot_id = ANY($1::bigint[])
         ORDER BY t.depot_id, t.trade_date DESC, t.captured DESC NULLS LAST, t.document_id DESC) l
 WHERE d.id = l.depot_id
"""


class Store:
    def __init__(self, dsn: str, pool=None):
        self.dsn = dsn
        self.pool = pool

    async def connect(self):
        if self.pool is None:
            self.pool = await asyncpg.create_pool(dsn=self.dsn, min_size=0, max_size=5, command_timeout=300,
                                                  init=_init_connection)
        return self.pool

    async def close(self) -> None:
        if self.pool is not None:
            await self.pool.close()

    async def ping(self) -> None:
        pool = await self.connect()
        await pool.fetchval("SELECT 1")

    # ---------------------------------------------------------------- per document
    async def _lock_document(self, con, source_id: str) -> None:
        await con.execute("SELECT pg_advisory_xact_lock(hashtext('alice.doc:' || $1))", source_id)

    async def _lock_accounts(self, con, ibans) -> None:
        """Same account strictly one statement after the other, also across processes (EC-4).
        Locks in sorted order: no deadlocks between two statements."""
        for key in sorted({i for i in ibans if i}):
            await con.execute("SELECT pg_advisory_xact_lock(hashtext('alice.iban:' || $1))", key)

    async def _old_ibans(self, con, source_id: str) -> set[str]:
        rows = await con.fetch(f"SELECT {_IBAN_SQL} AS iban FROM alice.doc_bank_statements bs "
                               "WHERE bs.document_id = $1", source_id)
        return {r["iban"] for r in rows if r["iban"]}

    async def _dedup(self, con, ibans) -> None:
        for key in sorted({i for i in ibans if i}):
            await con.execute(_DEDUP_SQL, key)

    # ---------------------------------------------------------------- finance data (PROJ-173)
    async def _lock_finance(self, con) -> None:
        """Finance data of all sources strictly one write after the other (links between sources)."""
        await con.execute("SELECT pg_advisory_xact_lock(hashtext('alice.fin'))")

    async def _fin_keys(self, con, source_id: str) -> set[tuple]:
        return {(r["bank"], r["depot_number"], r["isin"]) for r in await con.fetch(_OLD_KEYS_SQL, source_id)}

    async def _fin_insert(self, con, doc: Document) -> tuple:
        f = doc.finance
        depot_id = await con.fetchval(
            """INSERT INTO alice.fin_depots (bank, depot_number, account_holder) VALUES ($1, $2, $3)
               ON CONFLICT (COALESCE(bank, ''), depot_number) DO UPDATE SET depot_number = EXCLUDED.depot_number
               RETURNING id""", f["bank"], f["depot_number"], f["account_holder"])
        await con.execute("INSERT INTO alice.fin_instruments (isin, wkn, name) VALUES ($1, $2, $3) "
                          "ON CONFLICT (isin) DO NOTHING", f["isin"], f["wkn"], f["name"])
        values = {**f, "document_id": doc.id, "depot_id": depot_id}
        tx_id = await con.fetchval(_insert("fin_transactions", _FIN_COLS) + " RETURNING id",
                                   *[values[c] for c in _FIN_COLS])
        for fee in doc.fees:
            await con.execute("INSERT INTO alice.fin_fees (transaction_id, position, fee_type, amount, currency) "
                              "VALUES ($1, $2, $3, $4, $5)", tx_id, fee["position"], fee["fee_type"], fee["amount"],
                              fee["currency"])
        for tax in doc.taxes:
            await con.execute("INSERT INTO alice.fin_taxes (transaction_id, position, tax_type, rate, amount, currency) "
                              "VALUES ($1, $2, $3, $4, $5, $6)", tx_id, tax["position"], tax["tax_type"], tax["rate"],
                              tax["amount"], tax["currency"])
        return depot_id, tx_id

    async def _fin_resolve(self, con, keys: set[tuple]) -> None:
        """Duplicate/cancellation marks of the affected depot + ISIN groups from scratch, master data of
        the instruments and depots, and removal of depots and instruments nothing refers to any more."""
        for bank, depot_number, isin in sorted(keys, key=lambda k: tuple(x or "" for x in k)):
            rows = [dict(r) for r in await con.fetch(_GROUP_SQL, bank, depot_number, isin)]
            if not rows:
                continue
            res = finance.resolve(rows)
            ids = [r["id"] for r in rows]
            await con.execute(_FIN_UPDATE_SQL, ids, [res[i]["duplicate_of"] for i in ids],
                              [res[i]["cancelled"] for i in ids], [res[i]["cancelled_by"] for i in ids],
                              [res[i]["cancels"] for i in ids], [res[i]["cancellation_unmatched"] for i in ids])
        isins = sorted({k[2] for k in keys})
        await con.execute("DELETE FROM alice.fin_instruments i WHERE i.isin = ANY($1::text[]) "
                          "AND NOT EXISTS (SELECT 1 FROM alice.fin_transactions t WHERE t.isin = i.isin)", isins)
        await con.execute(_STAMM_SQL, isins)
        await con.execute("DELETE FROM alice.fin_depots d WHERE NOT EXISTS "
                          "(SELECT 1 FROM alice.fin_transactions t WHERE t.depot_id = d.id)")
        depots = await con.fetch("SELECT d.id FROM alice.fin_depots d WHERE d.depot_number = ANY($1::text[])",
                                 sorted({k[1] for k in keys}))
        await con.execute(_DEPOT_STAMM_SQL, [r["id"] for r in depots])

    async def replace(self, doc: Document, before_commit=None) -> None:
        """Replace everything of this document with `doc` in one transaction (AK-15, AK-16, AK-18, AK-19).
        `before_commit` (tests): awaited inside the transaction after all writes."""
        pool = await self.connect()
        async with pool.acquire() as con, con.transaction():
            await self._lock_document(con, doc.id)
            ibans = await self._old_ibans(con, doc.id) | {doc.iban}
            await self._lock_accounts(con, ibans)
            fin_keys = await self._fin_keys(con, doc.id)
            if fin_keys or doc.finance is not None:
                await self._lock_finance(con)
            # detail rows, bookings and line items go with the document row (ON DELETE CASCADE)
            await con.execute("DELETE FROM alice.doc_documents WHERE id = $1", doc.id)
            await con.execute(_insert("doc_documents", _DOC_COLS), *[doc.row[c] for c in _DOC_COLS])
            if doc.detail is not None:
                cols = ("document_id", *DETAIL[doc.type])
                await con.execute(_insert(DETAIL_TABLE[doc.type], cols), doc.id,
                                  *[doc.detail[c] for c in DETAIL[doc.type]])
            if doc.line_items:
                await con.execute(_insert_many("doc_invoice_line_items", _LINE_COLS, _LINE_TYPES), doc.id,
                                  *[[r[c] for r in doc.line_items] for c in _LINE_COLS])
            if doc.transactions:
                await con.execute(_insert_many("doc_bank_transactions", _TX_COLS, _TX_TYPES), doc.id,
                                  *[[r[c] for r in doc.transactions] for c in _TX_COLS])
            await self._dedup(con, ibans)
            if doc.finance is not None:
                await self._fin_insert(con, doc)
                fin_keys.add((doc.finance["bank"], doc.finance["depot_number"], doc.finance["isin"]))
            if fin_keys:
                await self._fin_resolve(con, fin_keys)
            if before_commit is not None:
                await before_commit()

    async def remove(self, source_id: str) -> bool:
        """Deleted source: all its rows go (AK-20); marks of its account are determined anew (AK-24)."""
        pool = await self.connect()
        async with pool.acquire() as con, con.transaction():
            await self._lock_document(con, source_id)
            ibans = await self._old_ibans(con, source_id)
            await self._lock_accounts(con, ibans)
            fin_keys = await self._fin_keys(con, source_id)
            if fin_keys:
                await self._lock_finance(con)
            n = await con.fetchval("WITH d AS (DELETE FROM alice.doc_documents WHERE id = $1 RETURNING 1) "
                                   "SELECT count(*) FROM d", source_id)
            await self._dedup(con, ibans)
            if fin_keys:
                await self._fin_resolve(con, fin_keys)
        return bool(n)


async def _init_connection(con) -> None:
    await con.set_type_codec("jsonb", encoder=lambda v: json.dumps(v, default=str), decoder=json.loads, schema="pg_catalog")
