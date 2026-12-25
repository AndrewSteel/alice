"""Connection test: log in and log out, nothing else. TLS is verified exactly like in alice-mail-import
(ssl.create_default_context()), so both come to the same result. Error codes are shared with the import."""
from __future__ import annotations

import asyncio
import imaplib
import logging
import socket
import ssl

logger = logging.getLogger("alice-mailbox-api.imap")

# Total budget of a test (AK-8: the API answers within 15 seconds at the latest).
DEADLINE_SECONDS = 13.0
SOCKET_TIMEOUT = 10.0

CODES = frozenset({
    "login_rejected", "server_not_found", "server_unreachable", "connection_timeout",
    "tls_failed", "connection_lost", "password_unreadable", "imap_error",
})


class ConnectionTestFailed(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _code(exc: BaseException) -> str:
    if isinstance(exc, socket.gaierror):
        return "server_not_found"
    if isinstance(exc, (socket.timeout, TimeoutError)):
        return "connection_timeout"
    if isinstance(exc, ConnectionRefusedError):
        return "server_unreachable"
    if isinstance(exc, ssl.SSLError):
        return "tls_failed"
    if isinstance(exc, (imaplib.IMAP4.abort, EOFError)):
        return "connection_lost"
    if isinstance(exc, OSError):
        return "server_unreachable"
    return "imap_error"


def _test(host: str, port: int, use_ssl: bool, username: str, password: str) -> None:
    c = None
    try:
        if use_ssl:
            c = imaplib.IMAP4_SSL(host, port, timeout=SOCKET_TIMEOUT, ssl_context=ssl.create_default_context())
        else:
            c = imaplib.IMAP4(host, port, timeout=SOCKET_TIMEOUT)
        try:
            c.login(username, password)
        except imaplib.IMAP4.abort:
            raise
        except imaplib.IMAP4.error:
            raise ConnectionTestFailed("login_rejected") from None
        try:
            c.logout()
        except Exception:
            pass
        c = None
    except ConnectionTestFailed:
        raise
    except Exception as exc:
        logger.info("Connection test failed: %s", exc.__class__.__name__)
        raise ConnectionTestFailed(_code(exc)) from None
    finally:
        if c is not None:
            try:
                c.shutdown()
            except Exception:
                pass


async def test_connection(host: str, port: int, use_ssl: bool, username: str, password: str) -> None:
    """Raises ConnectionTestFailed(code). Runs in a worker thread so other requests keep being served."""
    try:
        await asyncio.wait_for(asyncio.to_thread(_test, host, port, use_ssl, username, password), DEADLINE_SECONDS)
    except asyncio.TimeoutError:
        raise ConnectionTestFailed("connection_timeout") from None
