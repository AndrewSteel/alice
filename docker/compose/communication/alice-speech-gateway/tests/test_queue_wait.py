"""PROJ-156: keep-alive comments are ignored, queue_wait is spoken once instead of the waiting message,
the agent's stall error is announced like a timeout."""
import httpx
import pytest

from app import chat_client, config, pipeline
from app.chat_client import ChatError, ChatEvent, ChatTimeout
from tests.test_thinking_start import FakeSTT, _fake_stream, captured, make_pipeline  # noqa: F401


_REAL_CLIENT = httpx.AsyncClient


def _use_stream(monkeypatch, body: str):
    transport = httpx.MockTransport(lambda request: httpx.Response(
        200, headers={"content-type": "text/event-stream"}, content=body.encode()))
    monkeypatch.setattr(chat_client.httpx, "AsyncClient", lambda **kw: _REAL_CLIENT(transport=transport, **kw))


async def _events(monkeypatch, body):
    _use_stream(monkeypatch, body)
    return [(e.kind, e.text) async for e in chat_client.stream_reply("s", "1", "hi", "tok")]


async def test_keepalive_comments_are_ignored(monkeypatch):
    body = ('data: {"type":"path","path":"LLM_ONLY"}\n\n: keepalive\n\n: keepalive\n\n'
            'data: {"type":"token","content":"Hallo"}\n\n: keepalive\n\ndata: [DONE]\n\n')
    assert await _events(monkeypatch, body) == [("path", "LLM_ONLY"), ("token", "Hallo"), ("done", "")]


async def test_queue_wait_event_is_decoded(monkeypatch):
    body = 'data: {"type":"queue_wait","anrede":"sie"}\n\ndata: [DONE]\n\n'
    assert await _events(monkeypatch, body) == [("queue_wait", "sie"), ("done", "")]


async def test_stalled_error_is_a_timeout_other_errors_are_not(monkeypatch):
    stalled = 'data: {"type":"error","message":"x","code":"llm_stalled"}\n\ndata: [DONE]\n\n'
    with pytest.raises(ChatTimeout):
        await _events(monkeypatch, stalled)
    other = 'data: {"type":"error","message":"LLM error 500"}\n\ndata: [DONE]\n\n'
    with pytest.raises(ChatError) as exc:
        await _events(monkeypatch, other)
    assert not isinstance(exc.value, ChatTimeout)


async def test_queue_wait_spoken_once_instead_of_waiting_message(make_pipeline, captured, monkeypatch):  # noqa: F811
    monkeypatch.setattr(pipeline, "stream_reply", _fake_stream([
        ChatEvent("queue_wait", "du"),
        ChatEvent("thinking_start", "du"),
        ChatEvent("token", "Es ist 10 Uhr."),
        ChatEvent("done"),
    ]))
    await make_pipeline().run_turn(b"x" * 100)
    spoken = [c.decode() for c in captured["audio"]]
    assert f"AUDIO[{config.SPEECH_QUEUE_WAIT['du']}]" in spoken
    assert not any(config.SPEECH_THINKING["du"] in s for s in spoken)
    assert sum(1 for s in spoken if "andere Anfrage" in s) == 1
    assert any("10 Uhr" in s for s in spoken)


async def test_queue_wait_sie_variant(make_pipeline, captured, monkeypatch):  # noqa: F811
    monkeypatch.setattr(pipeline, "stream_reply", _fake_stream([
        ChatEvent("queue_wait", "sie"), ChatEvent("token", "Antwort."), ChatEvent("done")]))
    await make_pipeline().run_turn(b"x" * 100)
    assert f"AUDIO[{config.SPEECH_QUEUE_WAIT['sie']}]" in [c.decode() for c in captured["audio"]]
