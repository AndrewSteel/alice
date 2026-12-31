"""Fixed, parameterised queries on the structured document data (PROJ-119) — no free SQL (PROJ-128).

Each tool returns a list (`mode` = list, with source id of the document) or an exact evaluation (`mode` = summary:
sum, count, average computed by PostgreSQL as NUMERIC, always per currency, never across currencies).
"""
from __future__ import annotations

from datetime import date

from . import fit
from . import fold as F
from . import params as P
from .details import plain
from .errors import InvalidParameter
from .search import backlog_note, _esc, _fold_patterns

MODES = ("list", "summary")
EVIDENCE_MAX = 10  # PROJ-151: documents named as evidence of a sum / count
TYPE_ALIASES = {"kauf": "buy", "purchase": "buy", "verkauf": "sell", "sale": "sell",
                "dividende": "dividend", "ausschüttung": "distribution"}
DIRECTIONS = {"credit": "credit", "eingang": "credit", "gutschrift": "credit", "in": "credit",
              "debit": "debit", "ausgang": "debit", "lastschrift": "debit", "out": "debit"}


class Q:
    """WHERE builder with numbered parameters ($1 is the list of spam mail ids)."""

    def __init__(self, spam: list[str]):
        self.conds: list[str] = []
        self.vals: list = [spam]

    def add(self, sql: str, *values) -> None:
        self.conds.append(sql.format(*[f"${len(self.vals) + i + 1}" for i in range(len(values))]))
        self.vals.extend(values)

    def add_fold(self, exprs, term: str) -> None:
        """PROJ-185: `term` as substring of any of the SQL expressions, in every spelling of the rule (fold.py)."""
        self.add(fold_cond(exprs, "{0}"), _fold_patterns(term))

    def where(self) -> str:
        return " AND ".join(["NOT s.deleted", *self.conds])


NOT_SPAM_ATTACHMENT = (" AND (NOT EXISTS (SELECT 1 FROM alice.source_parents p WHERE p.source_id = d.id) OR EXISTS "
                       "(SELECT 1 FROM alice.source_parents p WHERE p.source_id = d.id AND NOT (p.parent_id = ANY($1::text[]))))")
DOC_JOIN = "JOIN alice.doc_documents d ON d.id = {k} JOIN alice.sources s ON s.id = d.id"


def like(term: str) -> str:
    return f"%{_esc(term)}%"


def fold_cond(exprs, placeholder: str) -> str:
    """SQL condition: any expression (str or list) contains one of the patterns in `placeholder` (a text[])."""
    exprs = [exprs] if isinstance(exprs, str) else list(exprs)
    parts = [f"alice.fold_search({e}) LIKE ANY({placeholder}::text[])" for e in exprs]
    return parts[0] if len(parts) == 1 else "(" + " OR ".join(parts) + ")"


def group_sql(group_by: str | None, columns: dict[str, str]) -> str | None:
    if group_by in (None, "none"):
        return None
    if group_by not in columns:
        raise InvalidParameter("group_by", group_by, f"erlaubt: none, {', '.join(columns)}")
    return columns[group_by]


def month(col: str) -> str:
    return f"to_char({col}, 'YYYY-MM')"


def year(col: str) -> str:
    return f"to_char({col}, 'YYYY')"


class Structured:
    def __init__(self, settings, store, searcher):
        self.s = settings
        self.store = store
        self.searcher = searcher

    def _fit(self, out: dict, steps=()) -> dict:
        """PROJ-183: keep the result within the limit; lists lose whole entries only, evaluations whole groups
        (the totals are computed over all data before and stay correct)."""
        limit = self.s.result_max_chars - 400  # room for notes added after the fit
        if out.get("mode") == "summary":
            by_time = out.get("group_by") in ("month", "year")
            drop = (lambda g: 0) if by_time else (lambda g: min(range(len(g)), key=lambda i: g[i].get("count") or 0))
            out["groups_total"] = len(out.get("groups") or [])
            fit.fit_list(out, limit, "groups", drop_index=drop, reserve=0, use_total=False)
            out["groups_shown"] = len(out.get("groups") or [])
            if "incomplete" not in out:
                out.pop("groups_total"), out.pop("groups_shown")
            return out
        return fit.fit_list(out, limit, "results", steps)

    async def _spam(self, args: dict) -> list[str]:
        if P.boolean(args, "include_spam_attachments", False):
            return []
        return sorted(await self.searcher.spam_ids())

    async def _run(self, tool: str, kind: str, args: dict, *, base: str, q: Q, list_cols: str, order: str,
                   group_cols: dict[str, str], agg: str, agg_keys: list[str], defer_fit: bool = False) -> dict:
        """Shared list/summary execution. `base` = FROM ... part, `agg` = aggregate select list."""
        mode = P.choice(args, "mode", MODES, "list")
        where = q.where()
        out: dict = {"kind": kind, "mode": mode}
        if mode == "list":
            limit = P.limit(args, self.s.list_limit)
            rows = await self.store.fetch(f"SELECT {list_cols} {base} WHERE {where} ORDER BY {order} LIMIT {limit + 1}",
                                          *q.vals)
            out["results"] = [plain(dict(r)) for r in rows[:limit]]
            out["count"] = len(out["results"])
            out["more_available"] = len(rows) > limit
        else:
            gcol = group_sql(P.text(args, "group_by"), group_cols)
            sel = f"{gcol} AS grp, " if gcol else ""
            tail = "GROUP BY 1, 2 ORDER BY 1, 2" if gcol else "GROUP BY 1 ORDER BY 1"
            rows = await self.store.fetch(f"SELECT {sel}{agg} {base} WHERE {where} {tail}", *q.vals)
            out["group_by"] = P.text(args, "group_by") or "none"
            out["groups"] = [plain({("group" if k == "grp" else k): v for k, v in dict(r).items()}) for r in rows]
            totals: dict[str, dict] = {}
            for r in rows:
                t = totals.setdefault(r["currency"] or "", {"currency": r["currency"], **{k: 0 for k in agg_keys}})
                for k in agg_keys:
                    t[k] = t[k] + (r[k] or 0)
            out["totals"] = plain(list(totals.values()))
            if not rows:
                out["totals"] = []
                out["note"] = "Keine passenden Daten: Summe 0, Anzahl 0."
            else:
                out.update(await self._evidence(base, where, order, q.vals))
        backlog = backlog_note(await self.store.backlog("database", ["document"]), "Datenbank unvollständig")
        if backlog:
            out["database_backlog"] = backlog
        return out if defer_fit else self._fit(out)

    async def _evidence(self, base: str, where: str, order: str, vals: list) -> dict:
        """PROJ-151: the documents behind a sum / count (title and source id, at most EVIDENCE_MAX) and their
        total number, so the answer can name its sources."""
        total = await self.store.fetchval(f"SELECT count(DISTINCT d.id) {base} WHERE {where}", *vals)
        rows = await self.store.fetch(
            f"SELECT d.id AS source_id, d.title {base} WHERE {where} ORDER BY {order} LIMIT {EVIDENCE_MAX * 8}", *vals)
        seen: dict[str, str | None] = {}
        for r in rows:
            seen.setdefault(r["source_id"], r["title"])
        return {"evidence": [{"source_id": k, "title": v} for k, v in list(seen.items())[:EVIDENCE_MAX]],
                "evidence_total": int(total or 0)}

    # ------------------------------------------------------------ bookings
    async def bookings(self, user_id: str, args: dict) -> dict:
        q = Q(await self._spam(args))
        d_from, d_to = P.day_range(args)
        if d_from:
            q.add("t.booking_date >= {}", d_from)
        if d_to:
            q.add("t.booking_date <= {}", d_to)
        direction = P.choice(args, "direction", ("credit", "debit"), None, aliases=DIRECTIONS)
        if direction == "credit":
            q.conds.append("t.amount > 0")
        elif direction == "debit":
            q.conds.append("t.amount < 0")
        if (v := P.text(args, "counterparty")):
            q.add_fold("t.counterparty", v)
        if (v := P.text(args, "purpose")):
            q.add_fold("t.purpose", v)
        lo, hi = P.amount(args, "amount_min"), P.amount(args, "amount_max")
        if lo is not None:
            q.add("abs(t.amount) >= {}", lo)
        if hi is not None:
            q.add("abs(t.amount) <= {}", hi)
        if (v := P.text(args, "account")):
            q.add_fold(["b.iban", "b.bank_name"], v)
        if not P.boolean(args, "include_duplicates", False):
            q.conds.append("t.duplicate_of IS NULL")
        q.conds.append("TRUE" + NOT_SPAM_ATTACHMENT)
        base = ("FROM alice.doc_bank_transactions t JOIN alice.doc_bank_statements b ON b.document_id = t.document_id "
                + DOC_JOIN.format(k="t.document_id"))
        return await self._run(
            "query_bookings", "booking", args, base=base, q=q,
            list_cols="d.id AS source_id, t.booking_date, t.counterparty, t.purpose, t.amount, t.currency, b.iban",
            order="t.booking_date DESC NULLS LAST, t.id",
            group_cols={"month": month("t.booking_date"), "year": year("t.booking_date"),
                        "counterparty": "t.counterparty"},
            agg="t.currency AS currency, sum(t.amount) AS sum, count(*) AS count, round(avg(t.amount), 4) AS average",
            agg_keys=["sum", "count"])

    # ------------------------------------------------------------ statements
    async def statements(self, user_id: str, args: dict) -> dict:
        q = Q(await self._spam(args))
        d_from, d_to = P.day_range(args)
        if d_from:
            q.add("b.period_to >= {}", d_from)
        if d_to:
            q.add("b.period_from <= {}", d_to)
        if (v := P.text(args, "account")):
            q.add_fold(["b.iban", "b.bank_name"], v)
        q.conds.append("TRUE" + NOT_SPAM_ATTACHMENT)
        base = "FROM alice.doc_bank_statements b " + DOC_JOIN.format(k="b.document_id")
        return await self._run(
            "query_statements", "statement", args, base=base, q=q,
            list_cols="d.id AS source_id, b.bank_name, b.iban, b.period_from, b.period_to, b.opening_balance, "
                      "b.closing_balance, b.currency",
            order="b.period_from DESC NULLS LAST, d.id",
            group_cols={"month": month("b.period_from"), "year": year("b.period_from"), "account": "b.iban"},
            agg="b.currency AS currency, count(*) AS count", agg_keys=["count"])

    # ------------------------------------------------------------ invoices
    async def invoices(self, user_id: str, args: dict) -> dict:
        q = Q(await self._spam(args))
        d_from, d_to = P.day_range(args)
        if d_from:
            q.add("i.invoice_date >= {}", d_from)
        if d_to:
            q.add("i.invoice_date <= {}", d_to)
        if (v := P.text(args, "sender")):
            q.add_fold("d.sender", v)
        lo, hi = P.amount(args, "amount_min"), P.amount(args, "amount_max")
        if lo is not None:
            q.add("i.amount_gross >= {}", lo)
        if hi is not None:
            q.add("i.amount_gross <= {}", hi)
        item = P.text(args, "item")
        if item:
            q.add("EXISTS (SELECT 1 FROM alice.doc_invoice_line_items li WHERE li.document_id = i.document_id AND "
                  + fold_cond("li.description", "{0}") + ")", _fold_patterns(item))
        q.conds.append("TRUE" + NOT_SPAM_ATTACHMENT)
        base = "FROM alice.doc_invoices i " + DOC_JOIN.format(k="i.document_id")
        out = await self._run(
            "query_invoices", "invoice", args, base=base, q=q,
            list_cols="d.id AS source_id, d.title, d.sender, i.invoice_number, i.invoice_date, i.amount_gross, "
                      "i.amount_net, i.currency",
            order="i.invoice_date DESC NULLS LAST, d.id",
            group_cols={"month": month("i.invoice_date"), "year": year("i.invoice_date"), "sender": "d.sender"},
            agg="i.currency AS currency, sum(i.amount_gross) AS sum, count(*) AS count, round(avg(i.amount_gross), 4) AS average",
            agg_keys=["sum", "count"], defer_fit=True)
        if out["mode"] == "list" and out["results"]:  # positions of the listed invoices
            ids = [r["source_id"] for r in out["results"]]
            rows = await self.store.fetch(
                "SELECT document_id, position, description, quantity, amount FROM alice.doc_invoice_line_items "
                "WHERE document_id = ANY($1::text[]) ORDER BY document_id, position", ids)
            by: dict[str, list] = {}
            for r in rows:
                by.setdefault(r["document_id"], []).append(plain({k: r[k] for k in ("position", "description",
                                                                                    "quantity", "amount")}))
            for r in out["results"]:
                items = by.get(r["source_id"], [])
                if item:  # PROJ-183: positions that match the searched item stay in front when they are cut
                    needles = F.forms(item)
                    items = sorted(items, key=lambda x: not any(n in F.base(x.get("description")) or n in F.expanded(x.get("description")) for n in needles))
                r["line_items"] = items
                r["line_items_total"] = len(items)
        out = self._fit(out, [fit.count_step("line_items")])
        for r in out.get("results") or []:
            if "line_items_total" in r and len(r["line_items"]) == r["line_items_total"]:
                del r["line_items_total"]
        return out

    # ------------------------------------------------------------ contracts
    async def contracts(self, user_id: str, args: dict) -> dict:
        q = Q(await self._spam(args))
        today = P.day(args, "running_on") or date.today()
        if not P.boolean(args, "include_expired", False):
            q.add("(c.start_date IS NULL OR c.start_date <= {})", today)
            q.add("(c.end_date IS NULL OR c.end_date >= {})", today)
        if (v := P.text(args, "contract_type")):
            q.add_fold("c.contract_type", v)
        if (v := P.text(args, "partner")):
            q.add_fold("c.contract_partner", v)
        for name, col, op in (("start_from", "c.start_date", ">="), ("start_to", "c.start_date", "<="),
                              ("end_from", "c.end_date", ">="), ("end_to", "c.end_date", "<=")):
            if (v := P.day(args, name)):
                q.add(f"{col} {op} {{}}", v)
        q.conds.append("TRUE" + NOT_SPAM_ATTACHMENT)
        base = "FROM alice.doc_contracts c " + DOC_JOIN.format(k="c.document_id")
        out = await self._run(
            "query_contracts", "contract", args, base=base, q=q,
            list_cols="d.id AS source_id, d.title, c.contract_type, c.contract_partner, c.start_date, c.end_date, "
                      "c.notice_period, c.monthly_cost, c.annual_cost, c.currency",
            order="c.end_date ASC NULLS LAST, d.id",
            group_cols={"contract_type": "c.contract_type", "partner": "c.contract_partner"},
            agg="c.currency AS currency, count(*) AS count, count(c.monthly_cost) AS with_monthly_cost, "
                "sum(c.monthly_cost) AS monthly_cost_sum, count(c.annual_cost) AS with_annual_cost, "
                "sum(c.annual_cost) AS annual_cost_sum, "
                "count(*) FILTER (WHERE c.monthly_cost IS NULL AND c.annual_cost IS NULL) AS without_amount",
            agg_keys=["count", "with_monthly_cost", "monthly_cost_sum", "with_annual_cost", "annual_cost_sum",
                      "without_amount"])
        out["running_on"] = today.isoformat()
        if out["mode"] == "summary":
            out["without_amount"] = sum(g.get("without_amount") or 0 for g in out["groups"])
            out["note"] = ("Nur Verträge mit angegebenem Monats- bzw. Jahresbetrag fließen in die Summen ein "
                           "(without_amount = Verträge ohne Betrag). Monats- und Jahresbeträge sind getrennt "
                           "summiert, nicht ineinander umgerechnet.")
        return out

    # ------------------------------------------------------------ securities
    async def securities(self, user_id: str, args: dict) -> dict:
        q = Q(await self._spam(args))
        d_from, d_to = P.day_range(args)
        if d_from:
            q.add("x.transaction_date >= {}", d_from)
        if d_to:
            q.add("x.transaction_date <= {}", d_to)
        if (v := P.text(args, "security")):
            q.add_fold(["x.security_name", "x.isin"], v)
        if (v := P.text(args, "transaction_type")):
            q.add("lower(x.transaction_type) = lower({})", TYPE_ALIASES.get(v.lower(), v))
        if (v := P.text(args, "depot")):
            q.add_fold(["x.depot_number", "x.bank"], v)
        q.conds.append("TRUE" + NOT_SPAM_ATTACHMENT)
        base = "FROM alice.doc_security_settlements x " + DOC_JOIN.format(k="x.document_id")
        return await self._run(
            "query_securities", "security_settlement", args, base=base, q=q,
            list_cols="d.id AS source_id, x.transaction_date, x.security_name, x.isin, x.transaction_type, "
                      "x.quantity, x.price, x.settlement_amount, x.currency",
            order="x.transaction_date DESC NULLS LAST, d.id",
            group_cols={"month": month("x.transaction_date"), "year": year("x.transaction_date"),
                        "security": "COALESCE(x.isin, x.security_name)"},
            agg="x.currency AS currency, sum(x.settlement_amount) AS sum, sum(x.quantity) AS quantity_sum, "
                "count(*) AS count, round(avg(x.settlement_amount), 4) AS average",
            agg_keys=["sum", "count"])

    # ------------------------------------------------------------ documents
    async def documents(self, user_id: str, args: dict) -> dict:
        mode = P.choice(args, "mode", MODES, "list")
        if mode == "list":
            out = await self.searcher.documents(user_id, {**{k: v for k, v in args.items() if k != "query"},
                                                          "limit": args.get("limit") or self.s.list_limit})
            out["mode"] = "list"
            return out
        q = Q(await self._spam(args))
        dtype = P.doc_type(args)
        d_from, d_to = P.day_range(args)
        if dtype:
            q.add("d.type = {}", dtype)
        if d_from:
            q.add("d.document_date >= {}", d_from)
        if d_to:
            q.add("d.document_date <= {}", d_to)
        if (v := P.text(args, "sender")):
            q.add_fold("d.sender", v)
        if (v := P.text(args, "recipient")):
            q.add_fold("d.recipient", v)
        for t in P.tags(args):
            q.add("EXISTS (SELECT 1 FROM unnest(d.tags) x WHERE " + fold_cond("x", "{0}") + ")", _fold_patterns(t))
        q.conds.append("TRUE" + NOT_SPAM_ATTACHMENT)
        gcol = group_sql(P.text(args, "group_by"), {"type": "d.type", "month": month("d.document_date"),
                                                    "year": year("d.document_date"), "sender": "d.sender"})
        base = "FROM alice.doc_documents d JOIN alice.sources s ON s.id = d.id"
        sel = f"{gcol} AS grp, " if gcol else ""
        tail = "GROUP BY grp ORDER BY grp" if gcol else ""
        rows = await self.store.fetch(f"SELECT {sel}count(*) AS count {base} WHERE {q.where()} {tail}", *q.vals)
        out = {"kind": "document", "mode": "summary", "group_by": P.text(args, "group_by") or "none",
               "groups": [plain({("group" if k == "grp" else k): v for k, v in dict(r).items()}) for r in rows],
               "total": sum(r["count"] for r in rows)}
        if rows:
            out.update(await self._evidence(base, q.where(), "d.document_date DESC NULLS LAST, d.id", q.vals))
        backlog = backlog_note(await self.store.backlog("database", ["document"]), "Datenbank unvollständig")
        if backlog:
            out["database_backlog"] = backlog
        return self._fit(out)
