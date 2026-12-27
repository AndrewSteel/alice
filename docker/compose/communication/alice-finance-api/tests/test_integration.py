"""Against a throwaway PostgreSQL with sql/init-schema.sql (TEST_POSTGRES_DSN); invented data."""
import asyncio
from datetime import date

import asyncpg
import pytest

from tests.conftest import DSN, auth

pytestmark = pytest.mark.skipif(not DSN, reason="TEST_POSTGRES_DSN not set")
ISIN = "XX0000000011"


async def seed():
    con = await asyncpg.connect(DSN)
    try:
        await con.execute("DELETE FROM alice.fin_transactions WHERE document_id LIKE 'zz174%'")
        await con.execute("DELETE FROM alice.fin_depots WHERE depot_number = 'ZZ174-1'")
        await con.execute("INSERT INTO alice.fin_instruments (isin, wkn, name) VALUES ($1, 'A00001', 'Alpha Test') "
                          "ON CONFLICT DO NOTHING", ISIN)
        depot = await con.fetchval("INSERT INTO alice.fin_depots (bank, depot_number, account_holder) "
                                   "VALUES ('Testbank', 'ZZ174-1', 'Erika Muster') RETURNING id")
        for i, (action, qty, gross, day, fee, tax) in enumerate([
                ("buy", 10, 1000, "2024-01-10", 10, 0), ("buy", 10, 1200, "2024-02-10", 10, 0),
                ("sell", 15, 1800, "2024-03-10", 12, 0), ("dividend", 5, 40, "2024-06-01", 0, 10)]):
            did = f"zz174{i:02d}"
            await con.execute("INSERT INTO alice.doc_documents (id, type, markdown_path) "
                              "VALUES ($1, 'SecuritySettlement', 'x') ON CONFLICT DO NOTHING", did)
            tid = await con.fetchval(
                "INSERT INTO alice.fin_transactions (document_id, depot_id, isin, action, quantity, trade_date, "
                "gross_amount) VALUES ($1, $2, $3, $4, $5, $6, $7) RETURNING id",
                did, depot, ISIN, action, qty, date.fromisoformat(day), gross)
            if fee:
                await con.execute("INSERT INTO alice.fin_fees VALUES ($1, 1, 'commission', $2, 'EUR')", tid, fee)
            if tax:
                await con.execute("INSERT INTO alice.fin_taxes VALUES ($1, 1, 'capital_gains_tax', 25, $2, 'EUR')",
                                  tid, tax)
        return depot
    finally:
        await con.close()


async def cleanup():
    con = await asyncpg.connect(DSN)
    try:
        await con.execute("DELETE FROM alice.fin_transactions WHERE document_id LIKE 'zz174%'")
        await con.execute("DELETE FROM alice.fin_depots WHERE depot_number = 'ZZ174-1'")
        await con.execute("DELETE FROM alice.doc_documents WHERE id LIKE 'zz174%'")
    finally:
        await con.close()


def test_real_rows_through_the_api():
    from fastapi.testclient import TestClient

    from app import main
    from tests.conftest import FakeQuotes

    depot = asyncio.run(seed())
    try:
        main.app.state.quotes = FakeQuotes({ISIN: 130})
        with TestClient(main.app) as c:
            r = c.get(f"/finance/depots/{depot}/positions", headers=auth())
            assert r.status_code == 200, r.text
            p = r.json()["positions"][0]
            assert (p["realized_gain"], p["cost_basis"], p["fees"], p["taxes"], p["total_result_before_tax"]) == \
                   ("173.00", "605.00", "32.00", "10.00", "258.00")
            t = c.get(f"/finance/depots/{depot}/instruments/{ISIN}", headers=auth()).json()["transactions"]
            assert len(t) == 4 and t[0]["trade_date"] == "2024-06-01" and t[0]["taxes"][0]["amount"] == "10.00"
            assert t[2]["fees"][0]["type"] == "commission" or t[3]["fees"][0]["type"] == "commission"
            assert c.get(f"/finance/depots/{depot}/instruments/{ISIN}/years", headers=auth()).status_code == 200
            assert c.get(f"/finance/depots/{depot + 1000}/years", headers=auth()).status_code == 404
    finally:
        asyncio.run(cleanup())


def test_connection_is_read_only():
    async def run():
        from app import repo
        pool = await repo.get_pool()
        with pytest.raises(asyncpg.ReadOnlySQLTransactionError):
            await pool.execute("INSERT INTO alice.fin_depots (depot_number) VALUES ('x')")
        await repo.close_pool()
    asyncio.run(run())
