"""PROJ-154: the agent reserves the LLM per request (header on every chat LLM call) and releases it once."""
import asyncio

from app import streaming
from tests.test_streaming_calendar import _Exc, _FakeLLMClient, _text_round


class _Client(_FakeLLMClient):
    headers_seen: list = []
    deleted: list = []

    def stream(self, method, url, json=None, headers=None):
        _Client.headers_seen.append(headers)
        return super().stream(method, url, json=json, headers=headers)

    async def delete(self, url, headers=None):
        _Client.deleted.append(url)


def _run(monkeypatch, reservation):
    monkeypatch.setattr(streaming.httpx, "AsyncClient", _Client, raising=False)
    monkeypatch.setattr(streaming.httpx, "TimeoutException", _Exc, raising=False)
    monkeypatch.setattr(streaming.httpx, "HTTPError", _Exc, raising=False)
    _FakeLLMClient.rounds, _FakeLLMClient.payloads = [_text_round("Hallo")], []
    _Client.headers_seen, _Client.deleted = [], []

    async def go():
        async for _ in streaming.stream_chat(user_message="x", history=[], system_prompt="s", user_id="u",
                                             reservation=reservation):
            pass
        if reservation:
            await reservation.release()
    asyncio.run(go())


def test_llm_call_carries_reservation_and_release_deletes_it(monkeypatch):
    res = streaming.Reservation()
    _run(monkeypatch, res)
    assert [h["X-Alice-Reservation"] for h in _Client.headers_seen] == [res.id]
    assert len(_Client.deleted) == 1 and _Client.deleted[0].endswith(f"/v1/reservations/{res.id}")


def test_no_llm_call_means_no_release(monkeypatch):
    res = streaming.Reservation()
    monkeypatch.setattr(streaming.httpx, "AsyncClient", _Client, raising=False)
    _Client.deleted = []
    asyncio.run(res.release())
    assert _Client.deleted == []


def test_without_reservation_no_header(monkeypatch):
    _run(monkeypatch, None)
    assert "X-Alice-Reservation" not in _Client.headers_seen[0] and _Client.deleted == []


def test_title_request_never_reserves():
    import inspect
    from app import memory
    assert "Reservation" not in inspect.getsource(memory._generate_title)
    assert "Reservation" not in inspect.getsource(memory._llm_headers)
