"""Fixtures: throwaway PostgreSQL (TEST_POSTGRES_DSN, schema of production), in-memory stand-ins for Weaviate and
the source register (same interface as the real clients, errors can be injected), test markdowns.
No LLM, no real index: tests against a real Weaviate are in test_weaviate_live.py (TEST_WEAVIATE_URL)."""
from __future__ import annotations

import os
import re
import uuid
from datetime import date

import asyncpg
import pytest

from app import fold
from app.config import Settings
from app.errors import Unavailable
from app.main import App
from app.register import RegistryDown, RegistryLocked, RegistryNotFound
from app.store import Store

DSN = os.environ.get("TEST_POSTGRES_DSN")
FOLD_PROPS = {"title", "sender", "recipient", "tags", "from_name", "from_address", "to_names", "to_addresses",
              "cc_names", "cc_addresses", "city", "district", "country"}
COLLECTIONS = {"document": "DocumentChunk", "email": "EmailChunk", "image": "ImageChunk"}


# ---------------------------------------------------------------- fake Weaviate
def _values(v):
    return v if isinstance(v, list) else [v]


def _tokens(v) -> list[str]:
    return [t for x in _values(v) if x is not None for t in re.findall(r"\w+", str(x).lower())]


def matches(obj: dict, f) -> bool:
    kind = f[0]
    if kind == "and":
        return all(matches(obj, x) for x in f[1])
    if kind == "or":
        return any(matches(obj, x) for x in f[1])
    path, op, value = f
    have = obj.get(path)
    if op == "Equal":
        return have is not None and value in _values(have)
    if op == "NotEqual":
        return have is None or value not in _values(have)
    if op == "Like":
        needle = value.strip("*").lower()
        if not value.startswith("*"):    # "word*": prefix of a token, like Weaviate
            return have is not None and any(t.startswith(needle) for t in _tokens(have))
        return have is not None and any(needle in t for t in _tokens(have))
    if have is None:
        return False
    if op == "GreaterThan":
        return have > value
    if op == "GreaterThanEqual":
        return have >= value
    if op == "LessThan":
        return have < value
    if op == "LessThanEqual":
        return have <= value
    raise AssertionError(f"operator {op} not supported by the fake")


class FakeWeaviate:
    def __init__(self):
        self.data: dict[str, list[dict]] = {c: [] for c in COLLECTIONS.values()}
        self.down = False
        self.calls = 0
        self.unfolded: set[str] = set()   # properties whose `_fold` twin is missing (bestand not migrated yet)

    def check(self):
        self.calls += 1
        if self.down:
            raise Unavailable("Die Suche ist gerade nicht verfügbar (Weaviate nicht erreichbar).")

    async def ping(self):
        self.check()

    def add(self, kind: str, source_id: str, head: str, texts=(), **meta):
        """Head chunk + text chunks [(text, page|None)] of one source."""
        rows = self.data[COLLECTIONS[kind]]
        meta = {**meta, **{f"{k}_fold": (fold.index_list(v) if isinstance(v, list) else fold.index_text(v))
                           for k, v in meta.items() if isinstance(v, (str, list)) and k in FOLD_PROPS
                           and k not in self.unfolded}}
        rows.append({"source_id": source_id, "chunk_kind": "head", "chunk_index": 0, "text": head,
                     "text_fold": fold.index_text(head), **meta})
        for i, t in enumerate(texts, 1):
            text, page = (t, None) if isinstance(t, str) else t
            row = {"source_id": source_id, "chunk_kind": "text", "chunk_index": i, "text": text,
                   "text_fold": fold.index_text(text), **meta}
            if page:
                row.update(page=page, page_type="Seite", page_number=int(page) if page.isdigit() else None)
            if kind == "image":
                row["section"] = "Beschreibung"
            rows.append(row)

    async def get(self, collection, props, *, flt=None, query=None, sort=None, limit=10, offset=0,
                  search_props=("text",)):
        self.check()
        rows = [dict(r) for r in self.data[collection] if flt is None or matches(r, flt)]
        if query:
            words = re.findall(r"\w+", query.lower())
            for r in rows:
                hay = f"{r['text']} {r.get('text_fold', '')}".lower() if "text_fold" in search_props else r["text"].lower()
                r["_score"] = float(sum(hay.count(w) for w in words))
            rows = sorted((r for r in rows if r["_score"] > 0), key=lambda r: -r["_score"])
        else:
            for r in rows:
                r["_score"] = 0.0
            if sort:
                prop, desc = sort
                have = sorted((r for r in rows if r.get(prop)), key=lambda r: r[prop], reverse=desc)
                rows = have + [r for r in rows if not r.get(prop)]
        rows = rows[offset: offset + limit]
        keep = set(props) | {"_score"}
        return [{k: v for k, v in r.items() if k in keep} for r in rows]

    async def count(self, collection, flt=None):
        self.check()
        return sum(1 for r in self.data[collection] if flt is None or matches(r, flt))


# ---------------------------------------------------------------- fake register
class FakeRegistry:
    def __init__(self):
        self.entries: dict[str, dict] = {}
        self.docs: dict[str, dict] = {}
        self.down = False
        self.locked: set[str] = set()
        self.calls = 0

    async def source(self, sid):
        self.calls += 1
        if self.down:
            raise RegistryDown("down")
        if sid not in self.entries:
            raise RegistryNotFound(sid)
        return self.entries[sid]

    async def document(self, sid):
        if self.down:
            raise RegistryDown("down")
        if sid in self.locked:
            raise RegistryLocked("invalid yaml")
        if sid not in self.docs:
            raise RegistryNotFound(sid)
        return self.docs[sid]


# ---------------------------------------------------------------- database
@pytest.fixture
async def pool():
    if not DSN:
        pytest.skip("TEST_POSTGRES_DSN not set")
    pool = await asyncpg.create_pool(DSN, min_size=1, max_size=4)
    await pool.execute("TRUNCATE alice.sources, alice.doc_documents RESTART IDENTITY CASCADE")
    await pool.execute("DELETE FROM alice.user_profiles WHERE user_id LIKE 'st-%'")
    await pool.execute("DELETE FROM alice.users WHERE username LIKE 'st-%'")
    yield pool
    await pool.close()


class Data:
    """Test data helpers on the throwaway database."""

    def __init__(self, pool):
        self.pool = pool
        self.n = 0

    async def user(self, role="haushalt", active=True) -> str:
        uid = str(uuid.uuid4())
        await self.pool.execute("INSERT INTO alice.users (id, username, role, is_active) VALUES ($1, $2, $3, $4)",
                                uuid.UUID(uid), f"st-{uid[:8]}", role, active)
        return uid

    async def source(self, sid, kind="document", title=None, deleted=False, parents=()):
        self.n += 1
        await self.pool.execute(
            "INSERT INTO alice.sources (id, kind, hash, title, path, deleted) VALUES ($1, $2, $3, $4, $5, $6) "
            "ON CONFLICT (id) DO NOTHING", sid, kind, f"hash{self.n}-{sid}", title or sid, f"{kind}/{sid}.md", deleted)
        for p in parents:
            await self.pool.execute("INSERT INTO alice.source_parents (source_id, parent_id) VALUES ($1, $2)", sid, p)

    async def stage(self, sid, stage, state):
        await self.pool.execute("INSERT INTO alice.source_stages (source_id, stage, state) VALUES ($1, $2, $3) "
                                "ON CONFLICT (source_id, stage) DO UPDATE SET state = EXCLUDED.state", sid, stage, state)

    async def doc(self, sid, type_="Document", title=None, sender=None, recipient=None, dated=None, tags=None,
                  summary=None, parents=(), deleted=False, kind="document"):
        await self.source(sid, "document", title, deleted, parents)
        await self.pool.execute(
            "INSERT INTO alice.doc_documents (id, type, title, summary, tags, document_date, sender, recipient, "
            "markdown_path) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)",
            sid, type_, title or sid, summary, tags or [], dated, sender, recipient, f"documents/{sid}.md")

    async def invoice(self, sid, number, dated, gross, items=(), currency="EUR", sender="Vodafone", parents=()):
        await self.doc(sid, "Invoice", f"Rechnung {number}", sender, "Familie", dated, parents=parents)
        await self.pool.execute("INSERT INTO alice.doc_invoices (document_id, invoice_number, invoice_date, amount_gross, "
                                "currency) VALUES ($1, $2, $3, $4, $5)", sid, number, dated, gross, currency)
        for i, (desc, amount) in enumerate(items, 1):
            await self.pool.execute("INSERT INTO alice.doc_invoice_line_items (document_id, position, description, "
                                    "amount) VALUES ($1, $2, $3, $4)", sid, i, desc, amount)

    async def statement(self, sid, iban, start, end, opening, closing, bank="Sparkasse", currency="EUR", txs=(),
                        parents=()):
        await self.doc(sid, "BankStatement", f"Kontoauszug {sid}", bank, "Familie", end, parents=parents)
        await self.pool.execute(
            "INSERT INTO alice.doc_bank_statements (document_id, bank_name, iban, period_from, period_to, "
            "opening_balance, closing_balance, currency) VALUES ($1, $2, $3, $4, $5, $6, $7, $8)",
            sid, bank, iban, start, end, opening, closing, currency)
        ids = []
        for i, (dt, cp, purpose, amount, *rest) in enumerate(txs, 1):
            dup = rest[0] if rest else None
            ids.append(await self.pool.fetchval(
                "INSERT INTO alice.doc_bank_transactions (document_id, position, booking_date, counterparty, purpose, "
                "amount, currency, duplicate_of) VALUES ($1, $2, $3, $4, $5, $6, $7, $8) RETURNING id",
                sid, i, dt, cp, purpose, amount, currency, dup))
        return ids

    async def contract(self, sid, ctype, partner, start, end, monthly=None, annual=None, currency="EUR"):
        await self.doc(sid, "Contract", f"Vertrag {partner}", partner, "Familie", start)
        await self.pool.execute("INSERT INTO alice.doc_contracts (document_id, contract_type, contract_partner, "
                                "start_date, end_date, monthly_cost, annual_cost, currency) VALUES "
                                "($1, $2, $3, $4, $5, $6, $7, $8)", sid, ctype, partner, start, end, monthly, annual,
                                currency)

    async def security(self, sid, dated, name, isin, ttype, qty, price, amount, currency="EUR"):
        await self.doc(sid, "SecuritySettlement", f"Abrechnung {name}", "Depotbank", "Familie", dated)
        await self.pool.execute(
            "INSERT INTO alice.doc_security_settlements (document_id, bank, depot_number, transaction_date, "
            "security_name, isin, transaction_type, quantity, price, settlement_amount, currency) "
            "VALUES ($1, 'Depotbank', 'D1', $2, $3, $4, $5, $6, $7, $8, $9)",
            sid, dated, name, isin, ttype, qty, price, amount, currency)


@pytest.fixture
def data(pool):
    return Data(pool)


@pytest.fixture
def weaviate():
    return FakeWeaviate()


@pytest.fixture
def registry():
    return FakeRegistry()


@pytest.fixture
def settings():
    return Settings(collections=dict(COLLECTIONS))


@pytest.fixture
async def app(pool, weaviate, registry, settings):
    store = Store(pool, 5)
    return App(settings, store, weaviate, registry)


@pytest.fixture
async def user(data):
    return await data.user("haushalt")


def dt(y, m, d) -> str:
    return date(y, m, d).isoformat() + "T00:00:00Z"
