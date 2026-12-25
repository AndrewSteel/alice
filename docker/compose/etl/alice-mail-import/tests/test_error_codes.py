"""PROJ-140 AK-27: errors of the import are the shared codes, never a sentence."""
import imaplib
import socket
import ssl

import pytest

from app.imap import ConnectionLost, ImapError, ImapSession, _cause


@pytest.mark.parametrize("exc,code", [
    (socket.gaierror(), "server_not_found"), (socket.timeout(), "connection_timeout"),
    (TimeoutError(), "connection_timeout"), (ConnectionRefusedError(), "server_unreachable"),
    (ssl.SSLError(), "tls_failed"), (imaplib.IMAP4.abort("x"), "connection_lost"),
    (OSError(), "server_unreachable"), (ValueError(), "imap_error"),
])
def test_cause_codes(exc, code):
    assert _cause(exc)[0] == code


def test_error_str_is_code_and_detail_separate():
    e = ImapError("login_rejected", "detail")
    assert str(e) == "login_rejected" and e.detail == "detail"
    assert isinstance(ConnectionLost("connection_lost"), ImapError)


def test_login_failure_raises_code():
    s = ImapSession("127.0.0.1", 1, False, "u", "secret-pw", 1)
    with pytest.raises(ImapError) as e:
        s.open()
    assert str(e.value) == "server_unreachable" and "secret-pw" not in str(e.value) + e.value.detail
