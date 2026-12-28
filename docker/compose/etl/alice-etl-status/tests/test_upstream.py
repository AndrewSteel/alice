"""Connections to the internal services."""
from app.upstream import Client


async def test_idle_connections_are_dropped_before_the_server_closes_them():
    c = Client("Register", "http://registry", 3)
    try:
        assert c.http._transport._pool._keepalive_expiry < 5  # uvicorn: timeout-keep-alive 5 s
    finally:
        await c.close()
