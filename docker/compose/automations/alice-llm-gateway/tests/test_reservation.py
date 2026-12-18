"""PROJ-154: chat reservations — abort of running background requests, exclusivity, release, timeout."""
import asyncio
import json
import logging

import httpx
import pytest

from app import config
from app.config import parse_clients
from app.scheduler import BACKGROUND, INTERACTIVE, SlotScheduler
from tests.conftest import auth, body

CHAT = "/v1/chat/completions"


def _post(client, caller, rid, reservation=None, **kw):
    headers = {**auth(caller), "Content-Type": "application/json"}
    if reservation:
        headers["X-Alice-Reservation"] = reservation
    return client.post(CHAT, content=body(rid, **kw), headers=headers)


async def _wait_until(cond, timeout=3.0):
    deadline = asyncio.get_running_loop().time() + timeout
    while not cond():
        assert asyncio.get_running_loop().time() < deadline, "condition not reached"
        await asyncio.sleep(0.01)


def _value(text, series):
    line = next(ln for ln in text.splitlines() if ln.startswith(series + " "))
    return float(line.rsplit(" ", 1)[1])


async def _end(client, caller, reservation):
    return await client.delete(f"/v1/reservations/{reservation}", headers=auth(caller))


# --- AK-1 / AK-11 / EC-8 -------------------------------------------------------
async def test_running_background_is_aborted_and_agent_starts_fast(gateway, llama):
    async with httpx.AsyncClient(base_url=gateway, timeout=10) as c:
        bg = asyncio.create_task(_post(c, "extractor", "bg", delay=2))
        await llama.started.wait()
        t0 = asyncio.get_running_loop().time()
        agent = await _post(c, "agent", "chat1", reservation="r1")
        assert asyncio.get_running_loop().time() - t0 < 1.0
        bg_resp = await bg
        await _end(c, "agent", "r1")
    assert agent.status_code == 200
    assert bg_resp.status_code == 503
    err = bg_resp.json()["error"]
    assert err["type"] == "preempted" and err["code"] == "preempted_by_chat"
    assert bg_resp.headers["x-alice-preempted"] == "1"
    assert llama.order == ["bg", "chat1"]


async def test_streamed_background_gets_error_frame_and_no_clean_end(gateway, llama):
    async with httpx.AsyncClient(base_url=gateway, timeout=10) as c:
        chunks: list[bytes] = []
        failed = False

        async def background():
            nonlocal failed
            try:
                async with c.stream("POST", CHAT, content=body("long", stream=True, delay=3),
                                    headers=auth("n8n")) as r:
                    async for chunk in r.aiter_raw():
                        chunks.append(chunk)
            except httpx.HTTPError:
                failed = True

        task = asyncio.create_task(background())
        await _wait_until(lambda: chunks)
        agent = await _post(c, "agent", "chat1", reservation="r1")
        await task
        await _end(c, "agent", "r1")
    assert agent.status_code == 200
    data = b"".join(chunks).decode()
    assert '"type": "preempted"' in data and "[DONE]" not in data
    assert failed  # the stream is not terminated cleanly
    await _wait_until(lambda: "long" in llama.aborted)  # EC-8: upstream run is closed


# --- AK-2 / AK-3 / AK-16 -------------------------------------------------------
async def test_background_waits_in_tool_gap_until_reservation_ends(gateway, llama):
    async with httpx.AsyncClient(base_url=gateway, timeout=10) as c:
        await _post(c, "agent", "chat1", reservation="r1")  # call 1, then a tool gap
        bg = asyncio.create_task(_post(c, "n8n", "bg"))
        await asyncio.sleep(0.3)
        assert llama.order == ["chat1"]  # the background request did not get the LLM
        health = (await c.get("/health")).json()
        assert health["reserved"] is True and health["queue"]["background"] == 1
        await _post(c, "agent", "chat2", reservation="r1")  # second call of the same request
        assert llama.order == ["chat1", "chat2"]
        await _end(c, "agent", "r1")
        resp = await bg
    assert resp.status_code == 200 and llama.order == ["chat1", "chat2", "bg"]


async def test_background_sent_right_after_abort_waits_instead_of_looping(gateway, llama):
    async with httpx.AsyncClient(base_url=gateway, timeout=10) as c:
        bg = asyncio.create_task(_post(c, "n8n", "bg1", delay=2))
        await llama.started.wait()
        await _post(c, "agent", "chat1", reservation="r1")
        assert (await bg).status_code == 503
        retry = asyncio.create_task(_post(c, "n8n", "bg2"))
        await asyncio.sleep(0.3)
        assert not retry.done() and llama.order == ["bg1", "chat1"]
        await _end(c, "agent", "r1")
        assert (await retry).status_code == 200


# --- AK-4 / EC-4 -----------------------------------------------------------------
async def test_reservation_expires_by_itself_and_does_not_come_back(gateway, llama, caplog):
    from app import main
    caplog.set_level(logging.INFO, logger="alice-llm-gateway")
    main.state.scheduler._max_seconds = 0.3
    async with httpx.AsyncClient(base_url=gateway, timeout=10) as c:
        await _post(c, "agent", "chat1", reservation="r1")
        bg = asyncio.create_task(_post(c, "n8n", "bg"))
        resp = await asyncio.wait_for(bg, 3)
        assert resp.status_code == 200
        # EC-4: the chat request continues after expiry, no new reservation, no abort
        bg2 = asyncio.create_task(_post(c, "n8n", "bg2", delay=0.3))
        await llama.started.wait()
        await _wait_until(lambda: "bg2" in llama.order)
        again = await _post(c, "agent", "chat2", reservation="r1")
        assert again.status_code == 200
        assert (await bg2).status_code == 200
    ends = [json.loads(r.message) for r in caplog.records if '"llm_reservation_end"' in r.message]
    assert ends and ends[0]["end"] == "timeout" and ends[0]["llm_calls"] == 1


# --- AK-5 ------------------------------------------------------------------------
async def test_two_reservations_in_arrival_order_background_after_both(gateway, llama):
    async with httpx.AsyncClient(base_url=gateway, timeout=10) as c:
        first = await _post(c, "agent", "a1", reservation="ra")
        bg = asyncio.create_task(_post(c, "n8n", "bg"))
        second = await _post(c, "agent", "b1", reservation="rb")
        await _end(c, "agent", "ra")
        await asyncio.sleep(0.2)
        assert llama.order == ["a1", "b1"]  # rb still active
        await _end(c, "agent", "rb")
        assert (await bg).status_code == 200
    assert first.status_code == second.status_code == 200
    assert llama.order == ["a1", "b1", "bg"]


# --- AK-6 / AK-7 -----------------------------------------------------------------
async def test_call_without_reservation_header_reserves_nothing(gateway, llama):
    async with httpx.AsyncClient(base_url=gateway, timeout=10) as c:
        bg = asyncio.create_task(_post(c, "n8n", "bg", delay=0.4))
        await llama.started.wait()
        title = await _post(c, "agent", "title")  # no header: priority only, as in PROJ-111
        assert (await bg).status_code == 200
        health = (await c.get("/health")).json()
    assert title.status_code == 200 and health["reserved"] is False
    assert llama.order == ["bg", "title"]


# --- AK-8 / AK-9 -----------------------------------------------------------------
async def test_other_interactive_callers_wait_but_never_reserve(gateway, llama):
    async with httpx.AsyncClient(base_url=gateway, timeout=10) as c:
        await _post(c, "agent", "a1", reservation="r1")
        bg = asyncio.create_task(_post(c, "n8n", "bg"))
        web = await _post(c, "webui", "web")  # interactive: served despite the reservation
        await _end(c, "agent", "r1")
        await bg
    assert web.status_code == 200 and llama.order == ["a1", "web", "bg"]


async def test_only_agent_key_may_reserve_or_end(gateway, llama):
    async with httpx.AsyncClient(base_url=gateway, timeout=10) as c:
        bg = asyncio.create_task(_post(c, "n8n", "bg", delay=0.5))
        await llama.started.wait()
        # webui sends the header: the request is served, but nothing is aborted or reserved
        resp = asyncio.create_task(_post(c, "webui", "web", reservation="x1"))
        await asyncio.sleep(0.1)
        assert (await c.get("/health")).json()["reserved"] is False
        assert (await bg).status_code == 200 and (await resp).status_code == 200
        await _post(c, "agent", "a1", reservation="r1")
        for caller in ("webui", "n8n", "chat", "extractor"):
            assert (await _end(c, caller, "r1")).status_code == 403
        assert (await c.delete("/v1/reservations/r1")).status_code == 401
        assert (await c.get("/health")).json()["reserved"] is True  # still held
        assert (await _end(c, "agent", "r1")).json() == {"ended": True}
        assert (await _end(c, "agent", "r1")).json() == {"ended": False}  # idempotent


# --- AK-17 / AK-18 ---------------------------------------------------------------
async def test_log_and_metrics(gateway, llama, caplog):
    caplog.set_level(logging.INFO, logger="alice-llm-gateway")
    async with httpx.AsyncClient(base_url=gateway, timeout=10) as c:
        bg = asyncio.create_task(_post(c, "n8n", "bg", delay=2))
        await llama.started.wait()
        await _post(c, "agent", "a1", reservation="r1")
        await bg
        active = (await c.get("/metrics")).text
        await _post(c, "agent", "a2", reservation="r1")
        await _end(c, "agent", "r1")
        text = (await c.get("/metrics")).text
    assert "llm_gateway_reservation_active 1.0" in active
    assert "llm_gateway_reservation_active 0.0" in text
    # counters are process-wide (other tests count too): at least this test's events
    assert _value(text, 'llm_gateway_preempted_total{caller="n8n"}') >= 1
    assert _value(text, 'llm_gateway_requests_total{outcome="preempted",tier="background"}') >= 1
    assert _value(text, 'llm_gateway_reservations_total{end="reported"}') >= 1
    assert "llm_gateway_reservation_seconds_count" in text
    lines = [json.loads(r.message) for r in caplog.records if r.message.startswith("{")]
    pre = next(entry for entry in lines if entry.get("outcome") == "preempted")
    assert pre["caller"] == "n8n" and pre["upstream_ms"] >= 0
    end = next(entry for entry in lines if entry.get("event") == "llm_reservation_end")
    assert end["llm_calls"] == 2 and end["end"] == "reported" and end["duration_ms"] >= 0


# --- EC-7 ------------------------------------------------------------------------
async def test_finished_background_request_is_never_cut(gateway, llama):
    async with httpx.AsyncClient(base_url=gateway, timeout=10) as c:
        bg = await _post(c, "n8n", "bg")  # completes before any reservation
        await _post(c, "agent", "a1", reservation="r1")
        await _end(c, "agent", "r1")
    assert bg.status_code == 200 and bg.json()["id"] == "bg"


# --- config + scheduler units ------------------------------------------------------
def test_clients_file_reserve_flag():
    clients = parse_clients("agent interactive k1 reserve\nweb interactive k2\nn8n background k3\n")
    assert [c.reserve for c in clients] == [True, False, False]
    for bad in ("a interactive k1 other\n", "a background k1 reserve\n", "a interactive k1 reserve x\n"):
        with pytest.raises(ValueError):
            parse_clients(bad)


async def test_scheduler_blocks_background_while_reserved_and_resumes_in_order():
    s = SlotScheduler(reservation_max_seconds=60)
    s.reserve("r", "agent")
    order = []

    async def run(name, tier):
        await s.acquire(tier)
        order.append(name)
        await asyncio.sleep(0)
        s.release()

    tasks = [asyncio.create_task(run(f"bg{i}", BACKGROUND)) for i in range(3)]
    await asyncio.sleep(0.05)
    assert order == []
    await asyncio.create_task(run("chat", INTERACTIVE))
    assert order == ["chat"]
    s.end("r")
    await asyncio.gather(*tasks)
    assert order == ["chat", "bg0", "bg1", "bg2"]
    s.close()
