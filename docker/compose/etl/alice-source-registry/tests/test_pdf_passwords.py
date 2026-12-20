"""PDF password list (PROJ-155): encryption, validation, duplicates, retry, counters, events."""
import asyncio
import logging

import pytest
from cryptography.fernet import Fernet

from app.pdfpasswords import Duplicate, KeyProblem
from app.service import Invalid

from .test_registry import claim_one, register, stages

KEY = Fernet.generate_key().decode()
PROTECTED = "PDF ist passwortgeschützt"


@pytest.fixture
async def pw(make_registry, pool):
    async with pool.acquire() as con:
        await con.execute("TRUNCATE alice.pdf_passwords CASCADE")
    return await make_registry(pdf_password_key=KEY)


async def events(pool, sid):
    async with pool.acquire() as con:
        return [dict(r) for r in await con.fetch(
            "SELECT event, message FROM alice.source_events WHERE source_id = $1 ORDER BY id", sid)]


async def blocked(reg, n, h="b"):
    """n sources whose extract and thumbnail stages ended with the password error."""
    ids = []
    for i in range(n):
        sid = (await register(reg, h=f"sha256:{h}{i:015d}", title=f"s{i}.pdf", path=f"/nas/{h}{i}.pdf"))["id"]
        for stage in ("extract", "thumbnail"):
            tok = await claim_one(reg, stage, sid)
            await reg.fail(sid, stage, tok, PROTECTED, permanent=True)
        ids.append(sid)
    return ids


async def test_create_list_no_plain_text_and_encrypted(pw, pool):  # AK-4, AK-5, AK-12
    await pw.pdf_pw_create("Geheim1", "Bank", "alice")
    out = await pw.pdf_pw_list()
    assert out["key_ok"] and len(out["items"]) == 1
    item = out["items"][0]
    assert item["label"] == "Bank" and item["decrypted_count"] == 0
    assert "Geheim1" not in repr(out)
    async with pool.acquire() as con:
        row = await con.fetchrow("SELECT * FROM alice.pdf_passwords")
    assert "Geheim1" not in repr(dict(row))
    assert (await pw.pdf_pw_reveal(item["id"]))["password"] == "Geheim1"  # AK-6


async def test_validation(pw):  # AK-7
    with pytest.raises(Invalid):
        await pw.pdf_pw_create("", None, "a")
    with pytest.raises(Invalid):
        await pw.pdf_pw_create("x" * 257, None, "a")
    await pw.pdf_pw_create("x" * 256, None, "a")
    with pytest.raises(Invalid):
        await pw.pdf_pw_create("ok", "l" * 101, "a")


async def test_duplicates_exact_compare(pw):  # AK-8, AK-9
    first = (await pw.pdf_pw_create("Geheim1", "Bank", "a"))["id"]
    with pytest.raises(Duplicate) as e:
        await pw.pdf_pw_create("Geheim1", None, "a")
    assert e.value.label == "Bank"
    await pw.pdf_pw_create("geheim1", None, "a")
    other = (await pw.pdf_pw_create(" Geheim1", None, "a"))["id"]
    assert (await pw.pdf_pw_reveal(other))["password"] == " Geheim1"
    with pytest.raises(Duplicate):
        await pw.pdf_pw_update(other, "Geheim1", None, False, "a")
    assert first


async def test_parallel_create_exactly_one(pw):  # EC-6
    res = await asyncio.gather(*[pw.pdf_pw_create("same", None, "a") for _ in range(4)], return_exceptions=True)
    assert sum(1 for r in res if isinstance(r, dict)) == 1
    assert sum(1 for r in res if isinstance(r, Duplicate)) == 3


async def test_umlaut_password_roundtrip(pw):  # EC-4
    pid = (await pw.pdf_pw_create("Pässwörd€ß", None, "a"))["id"]
    assert (await pw.pdf_pw_reveal(pid))["password"] == "Pässwörd€ß"


async def test_new_password_retries_only_blocked_stages(pw, pool):  # AK-21, AK-22, AK-25
    ids = await blocked(pw, 3)
    broken = (await register(pw, h="sha256:" + "c" * 16, title="x.pdf", path="/nas/c.pdf"))["id"]
    tok = await claim_one(pw, "extract", broken)
    await pw.fail(broken, "extract", tok, "PDF ist beschädigt", permanent=True)
    out = await pw.pdf_pw_create("Zq9-pw", None, "Anna")
    assert out["retried"] == 3
    for sid in ids:
        st = await stages(pw, sid)
        for stage in ("extract", "thumbnail"):
            assert st[stage]["state"] == "pending" and st[stage]["attempts"] == 0
        evs = await events(pool, sid)
        assert [e["message"] for e in evs if e["event"] == "pdf_password_retry"] == \
            ["Neuversuch nach neuem PDF-Passwort (von Anna)"]
    assert (await stages(pw, broken))["extract"]["state"] == "failed_permanent"
    assert "Zq9-pw" not in repr([await events(pool, s) for s in ids])


async def test_deleted_source_not_retried(pw, pool):  # AK-25
    sid = (await blocked(pw, 1, h="d"))[0]
    async with pool.acquire() as con:
        await con.execute("UPDATE alice.sources SET deleted = TRUE, deleted_at = NOW() WHERE id = $1", sid)
    assert (await pw.pdf_pw_create("neu", None, "a"))["retried"] == 0
    assert (await stages(pw, sid))["extract"]["state"] == "failed_permanent"


async def test_change_password_retries_label_only_does_not(pw):  # AK-23, AK-24
    pid = (await pw.pdf_pw_create("alt", "A", "a"))["id"]
    sid = (await blocked(pw, 1, h="e"))[0]
    assert (await pw.pdf_pw_update(pid, None, "Neu", True, "a"))["retried"] == 0
    assert (await stages(pw, sid))["extract"]["state"] == "failed_permanent"
    assert (await pw.pdf_pw_update(pid, "alt", "Neu2", True, "a"))["retried"] == 0  # same password
    assert (await pw.pdf_pw_update(pid, "anders", None, False, "a"))["retried"] == 1
    assert (await stages(pw, sid))["thumbnail"]["state"] == "pending"
    assert (await pw.pdf_pw_reveal(pid))["password"] == "anders"
    assert (await pw.pdf_pw_list())["items"][0]["label"] == "Neu2"  # AK-10


async def test_used_counter_events_and_order(pw, pool):  # AK-16, AK-30, AK-31
    a = (await pw.pdf_pw_create("A", "Bank", "x"))["id"]
    b = (await pw.pdf_pw_create("B", None, "x"))["id"]
    sid = (await register(pw))["id"]
    assert [c["id"] for c in (await pw.pdf_pw_candidates(sid))["items"]] == [a, b]
    await pw.pdf_pw_used(sid, b, "extract")
    await pw.pdf_pw_used(sid, b, "thumbnail")
    assert [c["id"] for c in (await pw.pdf_pw_candidates(sid))["items"]] == [b, a]  # remembered entry first
    counts = {i["id"]: i["decrypted_count"] for i in (await pw.pdf_pw_list())["items"]}
    assert counts == {a: 0, b: 1}
    msgs = [e["message"] for e in await events(pool, sid) if e["event"] == "pdf_decrypted"]
    assert msgs == ["Mit gespeichertem PDF-Passwort entschlüsselt"]  # one event, only for extract
    await pw.pdf_pw_used(sid, a, "extract")
    msgs = [e["message"] for e in await events(pool, sid) if e["event"] == "pdf_decrypted"]
    assert msgs[-1] == "Mit PDF-Passwort ‚Bank‘ entschlüsselt"


async def test_delete_keeps_derived_data(pw):  # AK-27, AK-28
    a = (await pw.pdf_pw_create("A", None, "x"))["id"]
    sid = (await register(pw))["id"]
    tok = await claim_one(pw, "extract", sid)
    await pw.complete(sid, "extract", tok)
    await pw.pdf_pw_used(sid, a, "extract")
    before = await stages(pw, sid)
    assert (await pw.pdf_pw_delete(a))["decrypted_count"] == 1
    assert (await pw.pdf_pw_list())["items"] == []
    assert await stages(pw, sid) == before


async def test_key_problems(make_registry, pool, caplog):  # EC-8
    async with pool.acquire() as con:
        await con.execute("TRUNCATE alice.pdf_passwords CASCADE")
    good = await make_registry(pdf_password_key=KEY)
    pid = (await good.pdf_pw_create("secretpw", None, "a"))["id"]
    sid = (await register(good))["id"]
    bad = await make_registry(pdf_password_key=Fernet.generate_key().decode())
    with caplog.at_level(logging.DEBUG):
        with pytest.raises(KeyProblem):
            await bad.pdf_pw_candidates(sid)
        with pytest.raises(KeyProblem):
            await bad.pdf_pw_reveal(pid)
    assert "secretpw" not in caplog.text
    none = await make_registry(pdf_password_key="")
    assert (await none.pdf_pw_list())["key_ok"] is False
    with pytest.raises(KeyProblem):
        await none.pdf_pw_create("x", None, "a")
