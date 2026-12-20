"""PROJ-156: keep-alive in the stream, limit per LLM round (no progress), wait notice behind another chat request."""
import asyncio
import json

from app import liveness, streaming


class _Exc(Exception):
    pass


class _Resp:
    status_code = 200

    def __init__(self, script):
        self.script = script  # list of (delay_s, line | None); None = hang forever

    async def aiter_lines(self):
        for delay, line in self.script:
            if line is None:
                await asyncio.sleep(3600)
            await asyncio.sleep(delay)
            yield line


class _Stream:
    def __init__(self, header_delay, script, log):
        self.header_delay, self.script, self.log = header_delay, script, log

    async def __aenter__(self):
        try:
            await asyncio.sleep(self.header_delay)
        except asyncio.CancelledError:
            self.log.append("header-wait-cancelled")
            raise
        return _Resp(self.script)

    async def __aexit__(self, *a):
        self.log.append("closed")
        return False


class _Status:
    status_code = 200

    def __init__(self, data):
        self._data = data

    def json(self):
        return self._data


class _Client:
    header_delay = 0.0
    script: list = []
    status_fn = staticmethod(lambda elapsed: {"phase": "running", "behind_chat": False, "running_s": elapsed})
    log: list = []
    t0 = 0.0

    def __init__(self, *a, **k):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    def stream(self, method, url, json=None, headers=None):
        _Client.t0 = asyncio.get_running_loop().time()
        return _Stream(_Client.header_delay, _Client.script, _Client.log)

    async def get(self, url, headers=None, timeout=None):
        return _Status(_Client.status_fn(asyncio.get_running_loop().time() - _Client.t0))


def _frame(content):
    return "data: " + json.dumps({"choices": [{"delta": {"content": content}}]})


def _run(monkeypatch, header_delay=0.0, script=(), status_fn=None, stall=0.4):
    monkeypatch.setattr(streaming.httpx, "AsyncClient", _Client, raising=False)
    monkeypatch.setattr(streaming.httpx, "TimeoutException", _Exc, raising=False)
    monkeypatch.setattr(streaming.httpx, "HTTPError", _Exc, raising=False)
    monkeypatch.setattr(streaming, "LLM_STALL_SECONDS", stall)
    monkeypatch.setattr(streaming, "LLM_STATUS_POLL_SECONDS", 0.05)
    monkeypatch.setattr(streaming, "QUEUE_NOTICE_SECONDS", 0.1)
    streaming.tools.tool_schema.return_value = []
    _Client.header_delay, _Client.script, _Client.log = header_delay, list(script), []
    _Client.status_fn = staticmethod(status_fn or (lambda e: {"phase": "running", "behind_chat": False, "running_s": e}))
    reservation = streaming.Reservation()
    reservation.used = True

    async def go():
        out = []
        async for sse, _ in streaming.stream_chat(user_message="x", history=[], system_prompt="s", user_id="u",
                                                  reservation=reservation):
            out.append(sse.decode())
        return out
    return asyncio.run(go())


def _types(events):
    return [json.loads(e[6:])["type"] for e in events if e.startswith("data: {")]


# --- limit per LLM round ---------------------------------------------------------------------------------------
def test_round_without_progress_is_aborted_with_own_error_code(monkeypatch):
    events = _run(monkeypatch, header_delay=3600)
    errors = [json.loads(e[6:]) for e in events if '"type": "error"' in e]
    assert len(errors) == 1 and errors[0]["code"] == "llm_stalled"
    assert events[-1] == "data: [DONE]\n\n" and events[-2:].count("data: [DONE]\n\n") == 1
    assert "done" not in _types(events)
    assert "header-wait-cancelled" in _Client.log  # the open call is cancelled -> the gateway frees the slot
    streaming.metrics.CHAT_LLM_STALLED_TOTAL.inc.assert_called()


def test_stall_after_first_tokens_keeps_text_and_sends_one_error(monkeypatch):
    events = _run(monkeypatch, script=[(0, _frame("Hallo ")), (0, None)])
    assert _types(events).count("error") == 1
    assert _types(events).index("token") < _types(events).index("error")
    assert "closed" in _Client.log


def test_wait_in_gateway_does_not_count(monkeypatch):
    # queued for 0.9 s (> 0.4 s limit), then handed to the LLM and answered at once
    def status(elapsed):
        return {"phase": "queued", "behind_chat": True, "running_s": 0} if elapsed < 0.9 else \
            {"phase": "running", "behind_chat": False, "running_s": elapsed - 0.9}
    events = _run(monkeypatch, header_delay=1.0, script=[(0, _frame("ok"))], status_fn=status)
    assert "error" not in _types(events)
    assert _types(events).count("queue_wait") == 1  # AK-13: once
    assert _types(events)[-1:] == [] or events[-1] == "data: [DONE]\n\n"


def test_no_wait_notice_behind_other_callers(monkeypatch):
    def status(elapsed):
        return {"phase": "queued", "behind_chat": False, "running_s": 0} if elapsed < 0.5 else \
            {"phase": "running", "behind_chat": False, "running_s": 0}
    events = _run(monkeypatch, header_delay=0.6, script=[(0, _frame("ok"))], status_fn=status)
    assert "queue_wait" not in _types(events) and "error" not in _types(events)


def test_notice_carries_nothing_about_the_other_request(monkeypatch):
    def status(elapsed):
        return {"phase": "queued", "behind_chat": True, "running_s": 0} if elapsed < 0.5 else \
            {"phase": "running", "behind_chat": False, "running_s": 0}
    events = _run(monkeypatch, header_delay=0.6, script=[(0, _frame("ok"))], status_fn=status)
    notice = next(e for e in events if "queue_wait" in e)
    assert json.loads(notice[6:]) == {"type": "queue_wait", "anrede": "du"}


def test_long_round_with_progress_is_not_aborted(monkeypatch):
    script = [(0.15, _frame(str(i))) for i in range(6)]  # 0.9 s in total, limit 0.4 s
    events = _run(monkeypatch, script=script)
    assert "error" not in _types(events) and _types(events).count("token") == 6


def test_without_gateway_status_limit_counts_from_call_start(monkeypatch):
    def broken(elapsed):
        raise RuntimeError("no status")
    events = _run(monkeypatch, header_delay=3600, status_fn=broken)
    assert _types(events).count("error") == 1


# --- sign of life ----------------------------------------------------------------------------------------------
async def _slow(delays):
    for i, d in enumerate(delays):
        await asyncio.sleep(d)
        yield i


def test_heartbeat_between_slow_items_and_nothing_after_the_end():
    async def go():
        out = [x async for x in liveness.with_heartbeat(_slow([0.35, 0.05]), 0.1)]
        before = len(asyncio.all_tasks())
        await asyncio.sleep(0.3)
        return out, before, len(asyncio.all_tasks())
    out, before, after = asyncio.run(go())
    assert out.count(None) >= 3 and [x for x in out if x is not None] == [0, 1]
    assert out[-1] == 1 and before == 1 and after == 1  # only the test's own task is left


def test_fast_source_gets_no_heartbeat():
    async def go():
        return [x async for x in liveness.with_heartbeat(_slow([0.01, 0.01]), 0.5)]
    assert asyncio.run(go()) == [0, 1]


def test_closing_stops_the_source():
    closed = []

    async def src():
        try:
            await asyncio.sleep(3600)
            yield 1
        finally:
            closed.append(True)

    async def go():
        gen = liveness.with_heartbeat(src(), 0.05)
        assert await gen.__anext__() is None
        await gen.aclose()
        return len(asyncio.all_tasks())
    assert asyncio.run(go()) == 1 and closed == [True]


def test_interval_zero_passes_through():
    async def go():
        return [x async for x in liveness.with_heartbeat(_slow([0.05, 0.05]), 0)]
    assert asyncio.run(go()) == [0, 1]
