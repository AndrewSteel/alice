"""Bugfix context overflow (PROJ-129 AK-62 … AK-65, EC-12, EC-13): the whole request fits the context window."""
import re

import pytest

from app.ingest import ContextTooLarge
from app.llm import ContextOverflow

from .test_e2e import add, page, processed_id

pytestmark = pytest.mark.asyncio


def tokens(env, call):  # same pessimistic estimate as the service
    text = "".join(m["content"] for m in call["messages"])
    return env.worker.ingest.estimate(text) + env.settings.max_tokens


async def seed_big_page(env, n=80):
    """An organisation page with many long statements (the candidate that blows up the request)."""
    sid = await env.document(title="Rechnung Stadtwerke Musterstadt GmbH")
    env.gateway.script = lambda req: {"pages": [page(ops=[
        add(f"Aussage {i} " + "Zahlung mit längerem Text zur Rechnung. " * 4, processed_id(req)) for i in range(n)])]}
    await env.run()
    assert (await env.stage(sid))["state"] == "done"


async def test_request_fits_context_with_big_candidates(env):  # AK-62, EC-12
    await seed_big_page(env)
    before = {s.text for p in env.store.pages.values() for s in p.statements()}
    env.settings.context_tokens, env.settings.max_tokens = 12000, 500
    env.gateway.calls.clear()
    sid = await env.document(content="Rechnung der Stadtwerke Musterstadt GmbH über 30 EUR.\n",
                             title="Stadtwerke Musterstadt GmbH Rechnung")
    env.gateway.script = lambda req: {"pages": [page(ops=[add("Neue Rechnung 30 EUR", processed_id(req))])]}
    await env.run()
    assert (await env.stage(sid))["state"] == "done"
    assert env.gateway.calls and all(tokens(env, c) <= 12000 for c in env.gateway.calls)
    texts = {s.text for p in env.store.pages.values() for s in p.statements()}
    assert before <= texts and "Neue Rechnung 30 EUR" in texts  # nothing of the others is lost


async def test_context_window_is_configurable(env):  # AK-63
    await seed_big_page(env)
    src = await env.document(content="Rechnung der Stadtwerke Musterstadt GmbH.\n", title="Stadtwerke Musterstadt GmbH")
    sizes = {}
    for ctx in (12000, 65536):
        env.settings.context_tokens, env.settings.max_tokens = ctx, 500
        env.gateway.calls.clear()
        env.gateway.script = lambda req: None
        await env.client.retry(src)
        await env.run()
        sizes[ctx] = max(len(c["messages"][1]["content"]) for c in env.gateway.calls)
    assert sizes[12000] < sizes[65536]


async def test_gateway_overflow_shrinks_and_retries(env):  # AK-64
    await seed_big_page(env)
    env.settings.context_tokens, env.settings.max_tokens = 12000, 500
    sid = await env.document(content="Rechnung Stadtwerke Musterstadt GmbH.\n", title="Stadtwerke Musterstadt GmbH")
    real, seen = env.llm.chat, []

    async def chat(system, user):
        seen.append(len(user))
        if len(seen) <= 2:
            raise ContextOverflow("request (40000 tokens) exceeds the available context size (32768 tokens)")
        return await real(system, user)

    env.llm.chat = chat
    env.gateway.script = lambda req: None
    await env.run()
    assert (await env.stage(sid))["state"] == "done"
    assert len(seen) >= 3 and seen[2] < seen[0]


async def test_overflow_never_permanent(env):  # AK-64
    sid = await env.document(content="Rechnung Stadtwerke Musterstadt GmbH.\n")

    async def chat(system, user):
        raise ContextOverflow("exceeds the available context size")

    env.llm.chat = chat
    await env.worker.step(); await env.worker.wait_idle()
    st = await env.stage(sid)
    assert st["state"] == "failed" and st["attempts"] == 1 and "Kontext" in st["last_error"]
    # even at the last attempt the stage does not become failed_permanent
    await env.pool.execute("UPDATE alice.source_stages SET attempts = 4, next_retry_at = NOW() "
                           "WHERE source_id = $1 AND stage = 'wiki'", sid)
    await env.worker.step(); await env.worker.wait_idle()
    assert (await env.stage(sid))["state"] != "failed_permanent"


async def test_overflow_in_one_section_only_shrinks_that_section(env):  # EC-13
    env.settings.source_chars = 2000
    body = "".join(f"## Abschnitt {i}\n\n{'Satz mit Inhalt. ' * 20}MARKE{i:03d}\n\n" for i in range(4))
    sid = await env.document(content=body)
    real, state = env.llm.chat, {"n": 0}

    async def chat(system, user):
        if "part 2 of" in user and state["n"] == 0:
            state["n"] = 1
            raise ContextOverflow("exceeds the available context size")
        return await real(system, user)

    env.llm.chat = chat
    env.gateway.script = lambda req: None
    await env.run()
    assert (await env.stage(sid))["state"] == "done"
    sent = "".join(c["messages"][1]["content"] for c in env.gateway.calls)
    assert all(f"MARKE{i:03d}" in sent for i in range(4))


async def test_unshrinkable_request_raises(env):
    env.settings.context_tokens, env.settings.max_tokens = 12000, 11900
    ing = env.worker.ingest
    with pytest.raises(ContextTooLarge):
        await ing._ask_part("system " * 100, type("S", (), {"id": "x", "kind": "document", "title": "t",
                            "frontmatter": {}, "parents": [], "parent_ids": []})(), "kurz", 1, 1, [], 4096)


async def test_reset_context_overflow_once(env):  # AK-65
    a = await env.document(); b = await env.document(); c = await env.document()
    for sid, state, err in ((a, "failed_permanent", "LLM-Gateway lehnt die Anfrage ab (400): request exceeds the available context size"),
                            (b, "failed", "request exceeds the available context size"),
                            (c, "failed_permanent", "Antwort ist kein JSON-Objekt")):
        await env.pool.execute("UPDATE alice.source_stages SET state = $3, attempts = 5, last_error = $4 "
                               "WHERE source_id = $1 AND stage = $2", sid, "wiki", state, err)
    assert await env.worker.reset_context_overflows() == 2
    assert [(await env.stage(s))["state"] for s in (a, b, c)] == ["pending", "pending", "failed_permanent"]
    assert (await env.stage(a))["attempts"] == 0
    await env.pool.execute("UPDATE alice.source_stages SET state = 'failed', last_error = 'anderer Fehler' "
                           "WHERE source_id = $1 AND stage = 'wiki'", a)
    assert await env.worker.reset_context_overflows() == 0
    assert (await env.stage(a))["state"] == "failed"
