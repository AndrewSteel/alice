"""Fixtures: throwaway RSA key pair, fake database snapshot and fake quote service (invented data)."""
import os
import tempfile
import time
from datetime import date
from decimal import Decimal

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

DSN = os.environ.get("TEST_POSTGRES_DSN")


def _keypair():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    priv = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                             serialization.NoEncryption()).decode()
    pub = key.public_key().public_bytes(serialization.Encoding.PEM,
                                        serialization.PublicFormat.SubjectPublicKeyInfo).decode()
    return priv, pub


PRIVATE, PUBLIC = _keypair()
OTHER_PRIVATE, _ = _keypair()
_f = tempfile.NamedTemporaryFile("w", suffix=".pem", delete=False)
_f.write(PUBLIC)
_f.close()
os.environ["JWT_PUBLIC_KEY_PATH"] = _f.name
os.environ.setdefault("POSTGRES_DSN", DSN or "postgresql://unused")

ISIN_A = "XX0000000011"
ISIN_B = "XX0000000029"


def token(role="haushalt", key=None, exp=300):
    return jwt.encode({"sub": "c0000000-0000-0000-0000-00000000000a", "role": role,
                       "exp": int(time.time()) + exp}, key or PRIVATE, algorithm="RS256")


def auth(role="haushalt", **kw):
    return {"Authorization": f"Bearer {token(role, **kw)}"}


_next_id = [0]


def tx(action, qty, gross, day, depot=1, isin=ISIN_A, fees=0, taxes=0, **kw):
    _next_id[0] += 1
    d = date.fromisoformat(day)
    row = dict(id=_next_id[0], document_id=f"doc{_next_id[0]:04d}", depot_id=depot, isin=isin, action=action,
               quantity=Decimal(str(qty)), price=None, price_currency=None, trade_date=d, value_date=None,
               exchange=None, gross_amount=Decimal(str(gross)), gross_currency="EUR", exchange_rate=None,
               exchange_rate_currency=None, dividend_per_unit=None, dividend_currency=None, order_number=None,
               captured=None, duplicate_of=None, cancelled=False, cancelled_by=None, cancels=None,
               cancellation_unmatched=False, amount_mismatch=False, amount_difference=None,
               fees_total=Decimal(str(fees)), taxes_total=Decimal(str(taxes)))
    row.update(kw)
    return row


class FakeQuotes:
    def __init__(self, current=None, closes=None, fail=False):
        from app.calc import Price
        self.current = {k: Price(Decimal(str(v))) if not isinstance(v, Price) else v
                        for k, v in (current or {}).items()}
        self.closes = {(i, date.fromisoformat(d)): Decimal(str(p)) for (i, d), p in (closes or {}).items()}
        self.fail = fail
        self.calls = []

    async def fetch(self, current, closes):
        self.calls.append((list(current), {k: set(v) for k, v in closes.items()}))
        if self.fail:
            return {}, {}
        return ({i: self.current[i] for i in current if i in self.current},
                {k: v for k, v in self.closes.items() if k[0] in closes and k[1] in closes[k[0]]})

    async def close(self):
        pass


@pytest.fixture
def world(monkeypatch):
    """world.set(txs, depots, quotes) -> TestClient-ready app."""
    from fastapi.testclient import TestClient
    from app import main, repo

    class World:
        depots = [dict(id=1, bank="Testbank", depot_number="TEST-1", account_holder="Erika Muster")]
        instruments = {ISIN_A: dict(isin=ISIN_A, wkn="A00001", name="Alpha Test Fonds"),
                       ISIN_B: dict(isin=ISIN_B, wkn="B00002", name="Beta Test Aktie")}
        txs: list = []
        fees: dict = {}
        taxes: dict = {}
        quotes = FakeQuotes()

    w = World()

    async def fake_load(depot_id=None, isin=None, details=False):
        s = repo.Snapshot()
        s.depots = [d for d in w.depots if depot_id is None or d["id"] == depot_id]
        s.instruments = {k: v for k, v in w.instruments.items() if isin is None or k == isin}
        s.transactions = [t for t in w.txs if (depot_id is None or t["depot_id"] == depot_id)
                          and (isin is None or t["isin"] == isin)]
        if details:
            s.fees, s.taxes = w.fees, w.taxes
        return s

    monkeypatch.setattr(repo, "load", fake_load)
    monkeypatch.setattr(main, "today", lambda: date(2026, 12, 27))
    main.app.state.quotes = w.quotes
    with TestClient(main.app, raise_server_exceptions=False) as client:
        w.client = client

        def refresh():
            main.app.state.quotes = w.quotes
        w.refresh = refresh
        yield w
