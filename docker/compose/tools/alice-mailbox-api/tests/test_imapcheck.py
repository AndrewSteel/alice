"""Connection test against a fake IMAP server: error codes, timeout, log in/out only (AK-6–8)."""
import time

import pytest

from app import imapcheck
from app.imapcheck import ConnectionTestFailed
from app.imapcheck import test_connection as check_connection
from tests.fakeimap import FakeImap


@pytest.fixture
def imap():
    s = FakeImap()
    yield s
    s.close()


async def code(*args):
    with pytest.raises(ConnectionTestFailed) as e:
        await check_connection(*args)
    return e.value.code


async def test_success_only_logs_in_and_out(imap):
    await check_connection("127.0.0.1", imap.port, False, "user@example.invalid", "secret")
    assert imap.commands == ["CAPABILITY", "LOGIN", "LOGOUT"] or imap.commands == ["LOGIN", "LOGOUT"]


async def test_special_characters_in_password():
    s = FakeImap(password="P ss\"wort\\ss")
    try:
        await check_connection("127.0.0.1", s.port, False, "user@example.invalid", "P ss\"wort\\ss")
    finally:
        s.close()


async def test_login_rejected(imap):
    assert await code("127.0.0.1", imap.port, False, "user@example.invalid", "wrong") == "login_rejected"


async def test_server_not_found():
    assert await code("does-not-exist.invalid", 993, True, "u", "p") == "server_not_found"


async def test_refused():
    s = FakeImap()
    port = s.port
    s.close()
    assert await code("127.0.0.1", port, False, "u", "p") == "server_unreachable"


async def test_tls_failed(imap):  # plain server, TLS requested
    assert await code("127.0.0.1", imap.port, True, "u", "p") in ("tls_failed", "connection_lost", "connection_timeout")


async def test_hanging_server_times_out_within_15_seconds(monkeypatch):
    monkeypatch.setattr(imapcheck, "DEADLINE_SECONDS", 1.0)
    monkeypatch.setattr(imapcheck, "SOCKET_TIMEOUT", 5.0)
    s = FakeImap(hang=True)
    try:
        t = time.monotonic()
        assert await code("127.0.0.1", s.port, False, "u", "p") == "connection_timeout"
        assert time.monotonic() - t < 3
    finally:
        s.close()


def test_deadline_below_15_seconds():
    assert imapcheck.DEADLINE_SECONDS < 15
