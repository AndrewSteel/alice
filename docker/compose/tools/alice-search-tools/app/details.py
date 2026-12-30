"""get_source_details: head + structured data + text of one source by its source id (PROJ-128)."""
from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal

from . import fit
from . import params as P
from .errors import Deleted, InvalidParameter, NotFound, ToolError, Unavailable
from .register import RegistryDown, RegistryLocked, RegistryNotFound
from .search import summary_of
from .weaviate import all_of

SOURCE_ID = re.compile(r"^[a-z0-9]{12}$")
PAGE_LINE = re.compile(r"^## (Seite|Folie) (\d+)[ \t]*$|^## (Blatt) (.+?)[ \t]*$", re.MULTILINE)
SKIP_META = {"title", "summary", "locations", "attachments", "parents", "extraction", "from", "to", "cc", "date",
             "category"}


def plain(value):
    """JSON-safe, exact: Decimal as text, dates as ISO strings."""
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, dict):
        return {k: plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [plain(v) for v in value]
    return value


def split_pages(text: str) -> tuple[str, list[dict]]:
    """(text before the first page marker, [{label, type, start, end}])."""
    marks = list(PAGE_LINE.finditer(text))
    pages = []
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
        kind = m.group(1) or m.group(3)
        label = m.group(2) or m.group(4)
        pages.append({"label": label, "type": kind, "start": m.start(), "end": end})
    return (text[: marks[0].start()] if marks else text), pages


def cut(text: str, limit: int) -> int:
    """Length of `text` to deliver: at most `limit`, at a paragraph, else a line boundary."""
    if len(text) <= limit:
        return len(text)
    n = limit
    for sep in ("\n\n", "\n"):
        i = text.rfind(sep, 0, limit)
        if i > 0:
            n = i
            break
    last = text[:n].rstrip().rsplit("\n", 1)[-1]
    if PAGE_LINE.fullmatch(last.strip()):  # never end with a bare page heading
        n = text[:n].rstrip().rfind(last)
    return n


def parse_pages(args: dict, pages: list[dict]) -> list[str] | None:
    raw = args.get("pages", args.get("page"))
    if P.blank(raw):
        return None
    labels = [p["label"] for p in pages]
    s = str(raw).strip()
    m = re.match(r"^(\d+)\s*[-–]\s*(\d+)$", s)
    if m:
        a, b = int(m.group(1)), int(m.group(2))
        if a > b:
            a, b = b, a
        wanted = [str(n) for n in range(a, b + 1)]
    else:
        wanted = [s]
    if not pages:
        raise InvalidParameter("pages", raw, "Quelle hat keine Seiten")
    missing = [w for w in wanted if w not in labels]
    if len(missing) == len(wanted):
        raise InvalidParameter("pages", raw, f"Seite nicht vorhanden. Vorhandene Seiten: {', '.join(labels)}")
    return [w for w in wanted if w in labels]


class Details:
    def __init__(self, settings, weaviate, store, registry):
        self.s = settings
        self.w = weaviate
        self.store = store
        self.reg = registry

    async def get(self, user_id: str, args: dict) -> dict:
        sid = P.text(args, "source_id")
        if not sid:
            raise InvalidParameter("source_id", args.get("source_id"), "Quell-id erforderlich")
        if not SOURCE_ID.match(sid):
            raise NotFound(f"Quelle {sid!r} nicht gefunden (keine gültige Quell-id).", source_id=sid)
        notes: list[str] = []
        entry = None
        try:
            entry = await self.reg.source(sid)
        except RegistryNotFound:
            raise NotFound(f"Quelle {sid} nicht gefunden.", source_id=sid) from None
        except (RegistryDown, RegistryLocked) as exc:
            notes.append("Das Quellen-Register ist gerade nicht erreichbar; Stand aus Index und Datenbank.")
        if entry is not None and entry.get("deleted"):
            raise Deleted(f"Quelle {sid} wurde gelöscht.", source_id=sid)

        doc = None
        if entry is not None:
            try:
                doc = await self.reg.document(sid)
            except RegistryLocked:
                notes.append("Die Quell-Markdown ist gesperrt (ungültige Handänderung); Stand aus Register und Index, "
                             "ohne Volltext.")
            except RegistryNotFound:
                raise NotFound(f"Quelle {sid} nicht gefunden.", source_id=sid) from None
            except RegistryDown:
                notes.append("Die Quell-Markdown ist gerade nicht lesbar; Stand aus Register und Index, ohne Volltext.")

        if entry is None:  # register away: kind from the database
            try:
                st = (await self.store.source_states([sid])).get(sid)
            except Unavailable:
                raise Unavailable("Die Suche ist gerade nicht verfügbar (Register und Datenbank nicht erreichbar).",
                                  source_id=sid) from None
            if st is None:
                raise NotFound(f"Quelle {sid} nicht gefunden.", source_id=sid)
            if st["deleted"]:
                raise Deleted(f"Quelle {sid} wurde gelöscht.", source_id=sid)
            kind = st["kind"]
        else:
            kind = entry["kind"]
        if kind not in ("document", "email", "image"):
            raise NotFound(f"Quelle {sid} ({kind}) ist weder Dokument, Mail noch Bild.", source_id=sid)

        out: dict = {"source_id": sid, "kind": kind}
        fm = (doc or {}).get("frontmatter") or {}
        title = fm.get("title") or (entry or {}).get("title")
        out["title"] = title
        summary = fm.get("summary")
        if doc is None:  # state from the index
            head = await self._head(kind, sid)
            if head:
                title = out["title"] = title or head.get("title")
                summary = summary_of(head.get("text"), head.get("title"))
                out["metadata"] = {k: v for k, v in head.items() if v not in (None, [], "") and k in
                                   ("doc_type", "document_date", "sender", "recipient", "tags", "from_name",
                                    "from_address", "date", "category", "taken", "city", "district", "country")}
        out["summary"] = summary
        if doc is not None:
            out["metadata"] = {k: plain(v) for k, v in fm.items() if k not in SKIP_META and v not in (None, {}, [])}
            if kind == "email":
                out["mail"] = {k: plain(fm.get(k)) for k in ("from", "to", "cc", "date", "category") if fm.get(k)}
                out["attachments"] = [{"filename": a.get("filename"), "type": a.get("mime_type"),
                                       "source_id": a.get("id")} for a in fm.get("attachments") or []
                                      if isinstance(a, dict)]
        locs = fm.get("locations") or [{k: v for k, v in l.items() if k in ("path", "mailbox", "folder", "message_id")
                                         and v} for l in (entry or {}).get("locations", []) if l.get("present", True)]
        if locs:
            out["locations"] = plain(locs)

        parents = (entry or {}).get("parents") or fm.get("parents") or []
        if parents:
            try:
                rows = await self.store.fetch("SELECT id, title FROM alice.sources WHERE id = ANY($1::text[])", parents)
                out["parent_mails"] = [{"source_id": r["id"], "title": r["title"]} for r in rows]
            except Unavailable:
                out["parent_mails"] = [{"source_id": p} for p in parents]

        if kind == "document":
            try:
                structured = await self._structured(sid)
                if structured:
                    out["structured"] = structured
            except Unavailable:
                notes.append("Die strukturierten Daten sind gerade nicht verfügbar (Datenbank); Kopf und Text "
                             "stammen aus der Quell-Markdown.")

        if notes:
            out["notes"] = notes
        if doc is not None:
            self._fit_text(out, kind, doc.get("content") or "", args)
        return out

    def _fit_text(self, out: dict, kind: str, content: str, args: dict) -> None:
        """PROJ-183: the text keeps its usual part (detail_max_chars); invoice positions are cut first, only then
        the text part gets smaller (and offers the rest via next_offset / pages as before)."""
        limit = self.s.result_max_chars
        text_limit = self.s.detail_max_chars
        part: dict = {}
        self._text(part, kind, content, args, text_limit)
        inv = ((out.get("structured") or {}).get("invoice") or {})
        items = inv.get("line_items") or []
        if items and fit.size({**out, **part}) > limit:
            full = list(items)

            def total(n):
                inv["line_items"] = full[:n]
                return fit.size({**out, **part})
            lo, hi = 0, len(full)
            while lo < hi:
                mid = (lo + hi + 1) // 2
                if total(mid) <= limit:
                    lo = mid
                else:
                    hi = mid - 1
            total(lo)
            if lo < len(full):
                inv["line_items_shown"], inv["line_items_total"] = lo, len(full)
        for _ in range(8):
            over = fit.size({**out, **part}) - limit
            if over <= 0:
                break
            text_limit = max(200, text_limit - over - 60)
            part = {}
            self._text(part, kind, content, args, text_limit)
        out.update(part)

    async def _head(self, kind: str, sid: str) -> dict | None:
        try:
            rows = await self.w.get(self.s.collections[kind], self._head_props(kind),
                                    flt=all_of([("source_id", "Equal", sid), ("chunk_kind", "Equal", "head")]), limit=1)
        except Unavailable:
            return None
        return rows[0] if rows else None

    @staticmethod
    def _head_props(kind: str) -> list[str]:
        return {"document": ["title", "text", "doc_type", "document_date", "sender", "recipient", "tags"],
                "email": ["title", "text", "from_name", "from_address", "date", "category"],
                "image": ["title", "text", "taken", "city", "district", "country"]}[kind]

    # ---------------------------------------------------------------- text
    @staticmethod
    def _offset(args: dict, total: int) -> int:
        """Optional `offset` (characters into the text) to read on after a truncated part; not offered to the LLM."""
        raw = args.get("offset")
        if P.blank(raw):
            return 0
        try:
            value = int(str(raw).strip())
        except ValueError:
            raise InvalidParameter("offset", raw, "ganze Zahl erwartet") from None
        if value < 0 or value > total:
            raise InvalidParameter("offset", raw, f"zwischen 0 und {total} erwartet")
        return value

    def _text(self, out: dict, kind: str, content: str, args: dict, limit: int) -> None:
        if kind == "email" and "\n## Anhänge" in "\n" + content:
            content = ("\n" + content).split("\n## Anhänge", 1)[0].lstrip("\n")
        content = content.replace("\r\n", "\n")
        pre, pages = split_pages(content)
        if pages:
            out["pages"] = [p["label"] for p in pages]
            out["page_type"] = pages[0]["type"]
        wanted = parse_pages(args, pages)
        if wanted is None:
            full = content.strip("\n")
            offset = self._offset(args, len(full))
            text = full[offset:].lstrip("\n") if offset else full
            lead = len(full) - len(text)
            n = cut(text, limit)
            out["text"] = text[:n].rstrip()
            if offset:  # continuation read (PROJ-131): `text_offset` of this part, `next_offset` of the next
                out["text_offset"] = lead
            if n < len(text):
                out["next_offset"] = lead + n
                out["text_total"] = len(full)
                out["text_truncated"] = True
                out["max_chars"] = limit
                base = len(content) - len(full) + lead
                not_delivered = [p["label"] for p in pages if p["start"] - base >= n]
                if pages:
                    out["pages_not_delivered"] = not_delivered
                    cutpage = [p["label"] for p in pages if p["start"] - base < n
                               and p["end"] - base > n]
                    if cutpage:
                        out["partially_delivered_page"] = cutpage[0]
                out["note"] = ("Der Text wurde gekürzt." + (f" Nicht geliefert: {', '.join(not_delivered)}. "
                               "Mit dem Parameter pages gezielt nachladen." if pages else ""))
            return
        parts = [content[p["start"]:p["end"]].strip("\n") for p in pages if p["label"] in wanted]
        text = "\n\n".join(parts)
        n = cut(text, limit)
        out["text"] = text[:n].rstrip()
        out["pages_delivered"] = wanted
        if n < len(text):
            out["text_truncated"] = True
            out["max_chars"] = limit
            out["note"] = "Der Text der gewählten Seiten wurde gekürzt; kleineren Seitenbereich wählen."

    # ---------------------------------------------------------------- structured data
    async def _structured(self, sid: str) -> dict | None:
        doc = await self.store.fetchrow(
            "SELECT type, title, summary, tags, document_date, sender, recipient, language, "
            "classification_uncertain FROM alice.doc_documents WHERE id = $1", sid)
        if doc is None:
            return None
        res: dict = {"type": doc["type"], "document_date": plain(doc["document_date"]),
                     "sender": doc["sender"], "recipient": doc["recipient"], "tags": list(doc["tags"] or [])}
        t = doc["type"]
        if t == "Invoice":
            row = await self.store.fetchrow("SELECT invoice_number, invoice_date, due_date, amount_gross, amount_net, "
                                            "vat_rate, currency FROM alice.doc_invoices WHERE document_id = $1", sid)
            if row:
                res["invoice"] = plain(dict(row))
                items = await self.store.fetch(
                    "SELECT position, description, quantity, amount FROM alice.doc_invoice_line_items "
                    "WHERE document_id = $1 ORDER BY position", sid)
                res["invoice"]["line_items"] = [plain(dict(r)) for r in items]
        elif t == "BankStatement":
            row = await self.store.fetchrow(
                "SELECT bank_name, account_holder, iban, period_from, period_to, opening_balance, closing_balance, "
                "currency, balance_mismatch, (SELECT count(*) FROM alice.doc_bank_transactions x WHERE x.document_id = "
                "b.document_id) AS transaction_count FROM alice.doc_bank_statements b WHERE document_id = $1", sid)
            if row:
                res["bank_statement"] = plain(dict(row))
        elif t == "SecuritySettlement":
            row = await self.store.fetchrow(
                "SELECT bank, depot_number, transaction_date, security_name, isin, transaction_type, quantity, price, "
                "settlement_amount, currency FROM alice.doc_security_settlements WHERE document_id = $1", sid)
            if row:
                res["security_settlement"] = plain(dict(row))
        elif t == "Contract":
            row = await self.store.fetchrow(
                "SELECT contract_type, contract_partner, sign_date, start_date, end_date, notice_period, monthly_cost, "
                "annual_cost, currency FROM alice.doc_contracts WHERE document_id = $1", sid)
            if row:
                res["contract"] = plain(dict(row))
        return res
