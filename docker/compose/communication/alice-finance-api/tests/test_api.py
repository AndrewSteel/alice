"""Authentication, errors, methods, logging (AK-27 to AK-32)."""
import logging

import pytest

from tests.conftest import ISIN_A, OTHER_PRIVATE, auth, token, tx, FakeQuotes

PATHS = ["/finance/depots", "/finance/depots/1/positions", f"/finance/depots/1/instruments/{ISIN_A}",
         "/finance/years", "/finance/depots/1/years", f"/finance/depots/1/instruments/{ISIN_A}/years"]


@pytest.mark.parametrize("path", PATHS)
def test_ak27_401(world, path):
    c = world.client
    assert c.get(path).status_code == 401
    assert c.get(path, headers=auth(exp=-10)).status_code == 401
    assert c.get(path, headers=auth(key=OTHER_PRIVATE)).status_code == 401
    assert c.get(path, headers={"Authorization": "Bearer junk"}).json() == {"error": "unauthorized"}


@pytest.mark.parametrize("path", PATHS)
def test_ak28_roles(world, path):
    world.txs = [tx("buy", 1, 10, "2024-01-01")]
    for role in ("admin", "haushalt"):
        assert world.client.get(path, headers=auth(role)).status_code == 200
    for role in ("guest", "user", "x"):
        r = world.client.get(path, headers=auth(role))
        assert r.status_code == 403 and r.json() == {"error": "forbidden"}


def test_ak29_errors(world):
    world.txs = [tx("buy", 1, 10, "2024-01-01")]
    g = lambda p: world.client.get(p, headers=auth())
    assert (g("/finance/depots/99/positions").status_code, g("/finance/depots/99/positions").json()) == \
           (404, {"error": "depot_not_found"})
    assert g("/finance/depots/1/instruments/XX0000000987").json() == {"error": "instrument_not_found"}
    assert g("/finance/depots/abc/positions").json() == {"error": "invalid_id"}
    assert g("/finance/depots/0/years").status_code == 400
    assert g("/finance/depots/1/instruments/bad/years").json() == {"error": "invalid_id"}
    assert g("/finance/nothing").json() == {"error": "not_found"}


def test_ak32_only_get(world):
    for m in ("post", "put", "patch", "delete"):
        r = getattr(world.client, m)("/finance/depots", headers=auth())
        assert r.status_code == 405 and r.json() == {"error": "method_not_allowed"}


def test_ec2_database_down(world, monkeypatch):
    from app import repo

    async def boom(*a, **k):
        raise OSError("secret host details")
    monkeypatch.setattr(repo, "load", boom)
    r = world.client.get("/finance/depots", headers=auth())
    assert r.status_code == 503 and r.json() == {"error": "database_unavailable"}


def test_health_open(world):
    assert world.client.get("/health").json() == {"status": "ok"}


def test_ak31_logs_free_of_data(world, caplog):
    world.txs = [tx("buy", 12345, 98765.43, "2024-01-01")]
    world.quotes = FakeQuotes({ISIN_A: 100})
    world.refresh()
    with caplog.at_level(logging.DEBUG):
        t = token()
        world.client.get("/finance/depots/1/positions", headers={"Authorization": f"Bearer {t}"})
        world.client.get("/finance/depots/1/positions", headers={"Authorization": "Bearer bad"})
    text = caplog.text
    for secret in ("98765", "12345", "TEST-1", "Erika", t, "bad"):
        assert secret not in text


def test_ak19_transactions_newest_first_with_flags(world):
    world.txs = [tx("buy", 10, 1000, "2024-01-01", order_number="O1"),
                 tx("buy", 10, 1000, "2024-01-01", duplicate_of=1, order_number="O1"),
                 tx("buy", 3, 300, "2024-02-01", cancelled=True, cancelled_by=4),
                 tx("cancellation", 3, 300, "2024-02-02", cancelled=True, cancels=3),
                 tx("advance_lump_sum", 10, 5, "2025-01-02", taxes=1)]
    world.fees = {1: [dict(fee_type="commission", amount=world.txs[0]["fees_total"], currency="EUR")]}
    r = world.client.get(f"/finance/depots/1/instruments/{ISIN_A}", headers=auth()).json()
    t = r["transactions"]
    assert [x["trade_date"] for x in t] == sorted([x["trade_date"] for x in t], reverse=True)
    ids = sorted(x["id"] for x in t)
    by = {i - ids[0] + 1: x for i, x in zip(ids, sorted(t, key=lambda x: x["id"]))}
    assert by[2]["duplicate"] and by[2]["duplicate_of"] == 1 and not by[2]["counted"]
    assert by[3]["cancelled"] and by[3]["cancelled_by"] == 4 and not by[3]["counted"]
    assert by[1]["counted"] and by[1]["document_id"].startswith("doc") and by[5]["counted"]
    assert len(t) == 5 and "isin" in r["position"] and r["position"]["name"] == "Alpha Test Fonds"
