"""PROJ-134: the home_assistant tool without n8n (AK-18..25): intent match like the fast path, permission check per
sub-command through alice.check_ha_permission, confirmation domains, HA errors."""
import asyncio

import pytest

import app.ha_path as ha_path
from app import ha_tool
from app.ha_path import IntentMatch
from tests.test_agent_core import real_tools


class _Resp:
    def __init__(self, status=200):
        self.status_code = status

    def json(self):
        return {}


class FakeHA:
    def __init__(self, status=200, exc=None):
        self.posts, self.status, self.exc = [], status, exc

    async def post(self, url, json=None, headers=None, timeout=None):
        if self.exc:
            raise self.exc
        self.posts.append((url, json))
        return _Resp(self.status)

    async def get(self, url, headers=None, timeout=None):
        return _Resp(404)


class FakePool:
    def __init__(self, allowed):
        self.allowed, self.checks = allowed, []

    async def fetchval(self, sql, *args):
        assert "alice.check_ha_permission" in sql and "'control'" in sql
        self.checks.append(args)
        return (args[1], args[2]) in self.allowed


def _m(**kw):
    return IntentMatch(matched=True, certainty=0.9, **kw)


LIGHT = _m(entity_id="light.wohnzimmer", domain="light", service="light.turn_on")
HEAT = _m(entity_id="climate.heizung", domain="climate", service="climate.turn_off")
LOCK = _m(entity_id="lock.haustuer", domain="lock", service="lock.unlock", requires_confirmation=True)


@pytest.fixture
def ha(monkeypatch):
    table = {"licht": LIGHT, "heizung": HEAT, "schloss": LOCK}

    async def lookup(part, client):
        for k, v in table.items():
            if k in part.lower():
                return v
        return IntentMatch(matched=False, certainty=0.3)

    async def none(*a, **k):
        return []

    async def names(ids):
        return {"light.wohnzimmer": "Wohnzimmerlicht", "climate.heizung": "Heizung"}

    monkeypatch.setattr(ha_path, "lookup_intent", lookup)
    monkeypatch.setattr(ha_path, "_load_area_names", none)
    monkeypatch.setattr(ha_path, "_load_entity_name_index",
                        lambda: _idx())
    monkeypatch.setattr(ha_path, "_load_friendly_names", names)
    monkeypatch.setattr(ha_path, "HA_TOKEN", "t")
    monkeypatch.setattr(ha_path, "HA_URL", "http://ha.test")

    def install(allowed):
        pool = FakePool(allowed)
        monkeypatch.setattr(ha_tool.memory, "pool", lambda: pool)
        return pool
    return install


async def _idx():
    return [("licht", "light.wohnzimmer"), ("heizung", "climate.heizung"), ("schloss", "lock.haustuer")]


def run(command, client=None):
    client = client or FakeHA()
    return asyncio.run(ha_tool.execute({"command": command}, "11111111-1111-1111-1111-111111111111", client)), client


def test_tool_is_listed_with_the_same_definition_without_n8n(monkeypatch):
    """AK-18"""
    monkeypatch.setattr(ha_path, "HA_TOKEN", "t")
    t = {x["function"]["name"]: x["function"] for x in real_tools.tool_schema(False)}["home_assistant"]
    assert t["parameters"]["required"] == ["command"] and list(t["parameters"]["properties"]) == ["command"]
    monkeypatch.setattr(ha_path, "HA_TOKEN", "")
    assert "home_assistant" not in {x["function"]["name"] for x in real_tools.tool_schema(False)}


def test_allowed_command_calls_ha_and_names_device_and_action(ha):
    """AK-19"""
    pool = ha({("light", "light.wohnzimmer")})
    res, client = run("Wohnzimmerlicht einschalten")
    assert client.posts == [("http://ha.test/api/services/light/turn_on", {"entity_id": "light.wohnzimmer"})]
    r = res["results"][0]
    assert r["status"] == "executed" and "Wohnzimmerlicht" in r["message"] and "eingeschaltet" in r["message"]
    assert "error" not in res and pool.checks[0][1:3] == ("light", "light.wohnzimmer")


def test_no_permission_means_no_ha_call(ha):
    """AK-20, EC-6"""
    ha(set())
    res, client = run("Licht an")
    assert client.posts == []
    r = res["results"][0]
    assert r["status"] == "denied" and "Wohnzimmerlicht" in r["message"] and "Berechtigung" in r["message"]


def test_permission_lookup_failure_denies(ha, monkeypatch):
    class Broken:
        async def fetchval(self, *a):
            raise RuntimeError("db down")
    ha(set())
    monkeypatch.setattr(ha_tool.memory, "pool", lambda: Broken())
    res, client = run("Licht an")
    assert client.posts == [] and res["results"][0]["status"] == "denied"


def test_partly_allowed_command_runs_only_the_allowed_part(ha):
    """AK-21"""
    ha({("light", "light.wohnzimmer")})
    res, client = run("Licht an und Heizung aus")
    assert [u for u, _ in client.posts] == ["http://ha.test/api/services/light/turn_on"]
    assert [r["status"] for r in res["results"]] == ["executed", "denied"]
    assert "Heizung" in res["results"][1]["message"]


def test_unrecognised_command_does_nothing(ha):
    """AK-22"""
    ha({("light", "light.wohnzimmer")})
    res, client = run("Erzähl mir einen Witz")
    assert client.posts == [] and res["results"][0]["status"] == "not_recognized"
    assert "nicht erkannt" in res["results"][0]["message"]


def test_confirmation_domain_is_not_executed(ha):
    """AK-23"""
    pool = ha({("lock", "lock.haustuer")})
    res, client = run("Schloss öffnen")
    assert client.posts == [] and res["results"][0]["status"] == "confirmation_required"
    assert "Bestätigung" in res["results"][0]["message"]


@pytest.mark.parametrize("client", [FakeHA(status=500), FakeHA(exc=RuntimeError("unreachable"))])
def test_ha_failure_is_an_error_result_not_a_crash(ha, client):
    """AK-24"""
    ha({("light", "light.wohnzimmer")})
    res, _ = run("Licht an", client)
    assert res["error"] == "ha_failed" and res["results"][0]["status"] == "failed"


def test_missing_command(ha):
    """EC-5"""
    ha({("light", "light.wohnzimmer")})
    client = FakeHA()
    res = asyncio.run(ha_tool.execute({}, "u", client))
    assert res["error"] == "Befehl fehlt" and client.posts == []


def test_no_n8n_call_in_tool_dispatch(ha):
    """AK-25"""
    ha({("light", "light.wohnzimmer")})
    client = FakeHA()
    res = asyncio.run(real_tools.execute_tool("home_assistant", {"command": "Licht an"}, "11111111-1111-1111-1111-111111111111", client))
    assert res["results"][0]["status"] == "executed"
    assert all("n8n" not in u and "webhook" not in u for u, _ in client.posts)
