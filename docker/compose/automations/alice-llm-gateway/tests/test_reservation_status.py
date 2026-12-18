"""PROJ-156: status of a chat call — waiting behind another chat request vs. handed to the LLM."""
import asyncio

import httpx

from tests.conftest import auth
from tests.test_reservation import CHAT, _end, _post, _wait_until


async def _status(client, rid, caller="agent"):
    return await client.get(f"/v1/reservations/{rid}", headers=auth(caller))


async def test_waiting_behind_other_chat_then_running(gateway, llama):
    async with httpx.AsyncClient(base_url=gateway, timeout=10) as c:
        first = asyncio.create_task(_post(c, "agent", "a", reservation="r1", delay=1.0))
        await llama.started.wait()
        second = asyncio.create_task(_post(c, "agent", "b", reservation="r2"))
        await asyncio.sleep(0.2)
        st = (await _status(c, "r2")).json()
        assert st["phase"] == "queued" and st["behind_chat"] is True
        assert (await _status(c, "r1")).json()["phase"] == "running"
        assert "r1" not in str(st)  # nothing about the other request
        await first
        await second
        assert (await _status(c, "r2")).json()["phase"] == "idle"
        await _end(c, "agent", "r1")
        await _end(c, "agent", "r2")


async def test_waiting_behind_openwebui_is_not_behind_chat(gateway, llama):
    async with httpx.AsyncClient(base_url=gateway, timeout=10) as c:
        webui = asyncio.create_task(_post(c, "webui", "w", delay=0.8))
        await llama.started.wait()
        agent = asyncio.create_task(_post(c, "agent", "b", reservation="r2"))
        await asyncio.sleep(0.2)
        st = (await _status(c, "r2")).json()
        assert st["phase"] == "queued" and st["behind_chat"] is False
        await webui
        await agent
        await _end(c, "agent", "r2")


async def test_status_needs_reserve_right(gateway):
    async with httpx.AsyncClient(base_url=gateway, timeout=10) as c:
        assert (await _status(c, "r1", "webui")).status_code == 403
        assert (await c.get("/v1/reservations/r1")).status_code == 401
