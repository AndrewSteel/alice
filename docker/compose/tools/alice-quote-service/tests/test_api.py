import httpx
import pytest

from app.main import create_app
from tests.conftest import SAP, SIE, series


@pytest.fixture
async def client(service):
    transport = httpx.ASGITransport(app=create_app(service))
    async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
        yield c


async def test_current_json(client):
    r = await client.post("/quotes/current", json={"isins": [SAP, SAP.lower(), "DE000BASF111"]})
    assert r.status_code == 200
    q = r.json()["quotes"]
    assert len(q) == 2  # duplicates count once
    assert q[0]["price"] == "171.23" and q[0]["currency"] == "EUR" and q[0]["stale"] is False
    assert q[0]["source"] == "FakeSource" and q[0]["quoted_at"].endswith("+00:00")
    assert q[1]["status"] == "no_price" and q[1]["reason"] == "unknown_isin" and q[1]["price"] is None


async def test_close_json(client, provider):
    provider.series_data[SAP] = series(("2025-12-30", "11.50"))
    r = await client.post("/quotes/close", json={"isins": [SAP], "dates": ["2025-12-31"]})
    assert r.json()["quotes"][0] == {"isin": SAP, "date": "2025-12-31", "status": "ok", "price": "11.50",
                                     "currency": "EUR", "price_date": "2025-12-30", "source": "FakeSource",
                                     "reason": None}


@pytest.mark.parametrize("path,body,code", [
    ("/quotes/current", {"isins": ["DE0007164601"]}, "invalid_isin"),       # check digit
    ("/quotes/current", {"isins": ["XYZ"]}, "invalid_isin"),
    ("/quotes/current", {"isins": [123]}, "invalid_isin"),
    ("/quotes/current", {"isins": []}, "invalid_isin_count"),
    ("/quotes/current", {"isins": ["DE0007164600"] * 101}, "invalid_isin_count"),
    ("/quotes/current", {}, "invalid_request"),
    ("/quotes/close", {"isins": [SAP], "dates": []}, "invalid_date_count"),
    ("/quotes/close", {"isins": [SAP], "dates": ["2025-01-01"] * 51}, "invalid_date_count"),
    ("/quotes/close", {"isins": [SAP], "dates": ["31.12.2025"]}, "invalid_date"),
    ("/quotes/close", {"isins": [SAP], "dates": ["2025-02-30"]}, "invalid_date"),
    ("/quotes/close", {"isins": [SAP], "dates": ["2026-12-27"]}, "date_not_in_past"),  # today
    ("/quotes/close", {"isins": [SAP], "dates": ["2027-01-01"]}, "date_not_in_past"),
])
async def test_validation_400(client, provider, path, body, code):  # AK-22
    r = await client.post(path, json=body)
    assert r.status_code == 400 and r.json() == {"error": code}
    assert provider.calls == []


async def test_not_json_400(client):
    r = await client.post("/quotes/current", content=b"nope")
    assert r.status_code == 400 and r.json() == {"error": "invalid_request"}


async def test_50_dates_ok(client, provider):
    provider.series_data[SAP] = series(("2000-01-01", "1"))
    dates = [f"2025-{m:02d}-{d:02d}" for m in range(1, 6) for d in range(1, 11)]
    r = await client.post("/quotes/close", json={"isins": [SIE, SAP], "dates": dates})
    assert r.status_code == 200 and len(r.json()["quotes"]) == 100


async def test_health_independent_of_provider(client, provider):  # AK-24
    provider.mode[SAP] = "down"
    assert (await client.get("/health")).json() == {"status": "ok"}


async def test_error_logged_with_isin_and_cause(client, provider, caplog):  # AK-24
    provider.mode[SAP] = "down"
    with caplog.at_level("WARNING"):
        await client.post("/quotes/current", json={"isins": [SAP]})
    lines = [r.getMessage() for r in caplog.records if "provider error" in r.getMessage()]
    assert lines == [f"provider error isin={SAP} cause=http 503"]
