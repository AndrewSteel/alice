"""Session titles: a failed attempt (e.g. LLM timeout under GPU load) must not
leave the session as "Neuer Chat" forever, and only one attempt runs at a time."""
import asyncio

from app import memory


class _Pool:
    def __init__(self, needs_title=True):
        self.needs_title, self.executed = needs_title, []

    async def fetchrow(self, sql, *args):
        return None if self.needs_title is None else {"needs_title": self.needs_title}

    async def execute(self, sql, *args):
        self.executed.append(args)


def test_session_needs_title(monkeypatch):
    for state, expected in [(True, True), (False, False), (None, False)]:
        monkeypatch.setattr(memory, "pool", lambda p=_Pool(state): p)
        assert asyncio.run(memory.session_needs_title("s")) is expected


class _Resp:
    def json(self):
        return {"choices": [{"message": {"content": "Wärmepumpe enercity"}}]}


def _client(calls, gate=None, exc=None):
    class _Client:
        def __init__(self, timeout):
            calls.append(timeout)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, *a, **kw):
            if gate:
                await gate.wait()
            if exc:
                raise exc
            return _Resp()
    return _Client


def test_failed_attempt_is_logged_and_retry_writes_title(monkeypatch):
    pool, calls = _Pool(), []
    monkeypatch.setattr(memory, "pool", lambda: pool)
    monkeypatch.setattr(memory.httpx, "AsyncClient", _client(calls, exc=TimeoutError()))
    asyncio.run(memory.generate_title_async("s", "frage", "antwort"))  # must not raise
    assert pool.executed == []
    monkeypatch.setattr(memory.httpx, "AsyncClient", _client(calls))
    asyncio.run(memory.generate_title_async("s", "frage", "antwort"))
    assert pool.executed == [("Wärmepumpe enercity", "s")]
    assert calls == [memory.TITLE_TIMEOUT_S] * 2 and memory.TITLE_TIMEOUT_S >= 60


def test_only_one_attempt_per_session_in_flight(monkeypatch):
    pool, calls = _Pool(), []
    monkeypatch.setattr(memory, "pool", lambda: pool)

    async def run():
        gate = asyncio.Event()
        monkeypatch.setattr(memory.httpx, "AsyncClient", _client(calls, gate=gate))
        first = asyncio.create_task(memory.generate_title_async("s", "f", "a"))
        await asyncio.sleep(0)
        await memory.generate_title_async("s", "f", "a")  # skipped, first still running
        gate.set()
        await first

    asyncio.run(run())
    assert len(calls) == 1 and len(pool.executed) == 1
    assert "s" not in memory._titles_in_flight
