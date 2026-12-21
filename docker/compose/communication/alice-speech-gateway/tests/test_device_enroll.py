"""PROJ-103 — re-enrollment at a device (AK-4..AK-11, AK-20) with fake STT, TTS and embeddings."""
from __future__ import annotations

import asyncio
import logging

import numpy as np
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from wyoming.audio import AudioChunk, AudioStart, AudioStop

from app import config, device_enroll, enroll_router, samples as smp, speaker_db, speaker_id
from app.wyoming_transport import GatewayWyomingHandler

_IP = "192.0.2.10"
_DEV = config.Device(name="Office", room="Office", id="office", speaker_threshold=0.6)
_OTHER = config.Device(name="Kitchen", room="Kitchen", id="kitchen")


class _Handler(GatewayWyomingHandler):
    def __init__(self, ip=_IP, device=_DEV):
        self._device_mapping = {ip: device}
        self._info = None
        self._client_ip = ip
        self._event_queue = asyncio.Queue()
        self._loop_task = None
        self.events = []

        class _W:
            def close(self): pass
            async def wait_closed(self): pass
        self.writer = _W()

    async def write_event(self, event):
        self.events.append(event)

    async def _announce_expired_timers(self, *a, **k):
        return None, False

    async def feed(self, seconds=2.0):
        await self.handle_event(AudioStart(rate=16000, width=2, channels=1).event())
        await self.handle_event(
            AudioChunk(rate=16000, width=2, channels=1, audio=b"\0" * int(32000 * seconds)).event()
        )
        await self.handle_event(AudioStop().event())


class _Engine:
    def __init__(self, texts=None):
        self.texts = texts

    async def transcribe(self, wav, lang):
        return "text" if self.texts is None else self.texts.pop(0)


@pytest.fixture
def env(monkeypatch):
    device_enroll.registry._by_device.clear()
    spoken: list[tuple[str, str | None]] = []
    saved: list[tuple] = []
    embs = iter(lambda: None, 1)  # placeholder, replaced per test
    state = {"emb": [[1.0, 0.0]] * 6, "profiles": []}

    async def fake_synth(message, target_rate=None, on_first_rate=None, language="de"):
        spoken.append((message, language))
        yield b"\0\0"

    async def fake_extract(wav):
        e = state["emb"].pop(0) if state["emb"] else None
        return None if e is None else np.array(e)

    async def fake_profiles():
        return state["profiles"]

    async def fake_save(user_id, embeddings, source=smp.WEBAPP):
        saved.append((user_id, embeddings, source))

    monkeypatch.setattr(config, "SILENCE_TIMEOUT_SECONDS", 0.5)
    monkeypatch.setattr("app.wyoming_transport.tts.synthesize", fake_synth)
    monkeypatch.setattr("app.wyoming_transport.get_engine", lambda: _Engine())
    monkeypatch.setattr("app.wyoming_transport._token_for", lambda u: "tok")
    monkeypatch.setattr(speaker_id, "extract_embedding", fake_extract)
    monkeypatch.setattr(speaker_db, "is_ready", lambda: True)
    monkeypatch.setattr(speaker_db, "load_all_profiles", fake_profiles)
    monkeypatch.setattr(speaker_db, "save_embeddings", fake_save)

    class _NoPipeline:
        def __init__(self, **kw):
            raise AssertionError("alice-agent pipeline must not run during enrollment (AK-9)")
    monkeypatch.setattr("app.wyoming_transport.VoicePipeline", _NoPipeline)
    return type("E", (), {"spoken": spoken, "saved": saved, "state": state})


def _open(language="de", device=_DEV):
    return device_enroll.registry.open_window("u1", device.id, device.name, language)


async def _run_flow(h, n_blocks):
    for _ in range(n_blocks):
        await h.feed()
    await asyncio.wait_for(h._loop_task, 10)


async def test_happy_path_saves_device_samples(env):  # AK-6, AK-7, AK-2
    es = _open()
    env.state["emb"] = [[1.0, 0.0]] * 5 + [[1.0, 0.1]]
    h = _Handler()
    await _run_flow(h, 1 + 5 + 1)  # trigger + 5 sentences + test sentence
    assert es.state == device_enroll.DONE
    assert len(env.saved) == 1
    uid, embs, source = env.saved[0]
    assert uid == "u1" and len(embs) == 5 and source == smp.device_source("office")
    assert es.result["recognized"] is True and es.result["threshold"] == 0.6  # per-device threshold
    assert es.result["score"] > 0.9 and es.result["second_score"] is None
    texts = [m for m, _ in env.spoken]
    assert any("Satz 5 von 5" in m for m in texts)  # AK-6 progress prompts
    assert es.step == es.total


async def test_result_shows_second_best_user(env):  # AK-7
    env.state["profiles"] = [
        {"user_id": "u2", "display_name": "B", "samples": [{"embedding": [0.6, 0.8], "source": smp.WEBAPP}]},
    ]
    es = _open()
    env.state["emb"] = [[1.0, 0.0]] * 5 + [[1.0, 0.0]]
    await _run_flow(_Handler(), 7)
    assert es.result["second_score"] == pytest.approx(0.6)
    assert env.saved  # still saved (EC-8 would also save)


async def test_not_recognised_is_still_saved(env):  # EC-8
    env.state["profiles"] = [
        {"user_id": "u2", "display_name": "B", "samples": [{"embedding": [1.0, 0.0], "source": smp.WEBAPP}]},
    ]
    es = _open()
    env.state["emb"] = [[1.0, 0.0]] * 5 + [[1.0, 0.0]]  # same as u2 → margin too small
    await _run_flow(_Handler(), 7)
    assert es.result["recognized"] is False and es.state == device_enroll.DONE and env.saved


async def test_english_user_hears_english(env):  # AK-25
    es = _open("en")
    env.state["emb"] = [[1.0, 0.0]] * 6
    await _run_flow(_Handler(), 7)
    assert any("Sentence 1 of 5" in m and lang == "en" for m, lang in env.spoken)
    assert es.state == device_enroll.DONE


async def test_too_short_recording_is_repeated(env):  # AK-11
    es = _open()
    env.state["emb"] = [[1.0, 0.0]] * 6
    h = _Handler()
    await h.feed()            # trigger
    await h.feed(0.3)         # too short → retry
    for _ in range(6):
        await h.feed()
    await asyncio.wait_for(h._loop_task, 10)
    assert es.state == device_enroll.DONE
    assert any("wiederhole" in m for m, _ in env.spoken)


async def test_three_failures_abort_without_saving(env):  # AK-11, AK-8
    es = _open()
    h = _Handler()
    await h.feed()
    for _ in range(3):
        await h.feed(0.3)
    await asyncio.wait_for(h._loop_task, 10)
    assert es.state == device_enroll.ABORTED and es.reason == "too_many_failures"
    assert not env.saved


async def test_no_speech_counts_as_failure(env, monkeypatch):  # AK-11
    es = _open()
    monkeypatch.setattr("app.wyoming_transport.get_engine", lambda: _Engine(["", "", ""]))
    h = _Handler()
    await h.feed()
    for _ in range(3):
        await h.feed()
    await asyncio.wait_for(h._loop_task, 10)
    assert es.reason == "too_many_failures" and not env.saved


async def test_window_expiry_while_running(env, monkeypatch):  # AK-8
    es = _open()
    es.expires_at = es.expires_at - config.ENROLL_WINDOW_SECONDS + 0.3
    h = _Handler()
    await h.feed()
    await asyncio.wait_for(h._loop_task, 10)
    assert es.state == device_enroll.ABORTED and es.reason == "expired_running" and not env.saved


async def test_cancel_from_webapp_while_running(env):  # AK-8
    es = _open()
    h = _Handler()
    await h.feed()
    await asyncio.sleep(0.2)
    assert device_enroll.registry.cancel("u1")
    await asyncio.wait_for(h._loop_task, 10)
    assert es.reason == "cancelled" and not env.saved


async def test_disconnect_aborts(env):  # AK-8
    es = _open()
    h = _Handler()
    await h.feed()
    await asyncio.sleep(0.2)
    await h.disconnect()
    await asyncio.wait_for(h._loop_task, 10)
    assert es.reason == "disconnected" and not env.saved


def test_window_expires_without_wake_word(monkeypatch):  # EC-1, EC-4
    device_enroll.registry._by_device.clear()
    es = _open()
    es.expires_at = 0
    assert device_enroll.registry.for_user("u1").reason == "expired_waiting"
    assert device_enroll.registry.claim("office") is None  # device works normally again


def test_cancel_before_wake_word():
    device_enroll.registry._by_device.clear()
    es = _open()
    assert device_enroll.registry.cancel("u1")
    assert es.state == device_enroll.ABORTED and es.reason == "cancelled"
    assert device_enroll.registry.claim("office") is None


def test_second_user_gets_busy():  # AK-10
    device_enroll.registry._by_device.clear()
    _open()
    with pytest.raises(device_enroll.DeviceBusy):
        device_enroll.registry.open_window("u2", "office", "Office", "de")
    device_enroll.registry.open_window("u2", "kitchen", "Kitchen", "de")  # other devices unaffected


async def test_other_device_not_claimed(env, monkeypatch):  # AK-9
    _open()  # window for "office"
    assert device_enroll.registry.claim("kitchen") is None


async def test_window_started_during_running_session_is_not_taken(env, monkeypatch):  # EC-3
    class _P:
        def __init__(self, **kw): pass
        async def run_text_turn(self, t, **kw):
            from app.pipeline import PipelineResult
            return PipelineResult(conversation_ended=True)
    monkeypatch.setattr("app.wyoming_transport.VoicePipeline", _P)
    monkeypatch.setattr("app.wyoming_transport._service_token_for", lambda u: "tok")
    h = _Handler()
    await h.feed()          # session starts normally
    await asyncio.sleep(0.1)
    es = _open()            # window opens afterwards
    await asyncio.wait_for(h._loop_task, 10)
    assert es.state == device_enroll.WAITING  # still waiting for the next wake word


async def test_decision_log_line(env, monkeypatch, caplog):  # AK-20
    class _P:
        def __init__(self, **kw): pass
        async def run_text_turn(self, t, **kw):
            from app.pipeline import PipelineResult
            return PipelineResult(conversation_ended=True)
    monkeypatch.setattr("app.wyoming_transport.VoicePipeline", _P)
    monkeypatch.setattr("app.wyoming_transport._service_token_for", lambda u: "tok")
    monkeypatch.setattr(speaker_id, "is_ready", lambda: True)
    seen = {}

    async def _profiles():
        return [{"user_id": "u1", "display_name": "A", "samples": []}]
    monkeypatch.setattr(speaker_db, "load_all_profiles", _profiles)

    async def _ident(wav, profiles, source, threshold, margin):
        seen.update(source=source, threshold=threshold, margin=margin)
        return speaker_id.Decision("u1", "A", "u1", 0.8, "u2", 0.5, 0.3, threshold, margin, "device", True)
    monkeypatch.setattr(speaker_id, "identify_from_audio", _ident)
    h = _Handler()
    with caplog.at_level(logging.INFO):
        await h.feed()
        await asyncio.wait_for(h._loop_task, 10)
    assert seen == {"source": "device:office", "threshold": 0.6, "margin": config.SPEAKER_MIN_MARGIN}
    line = next(r.getMessage() for r in caplog.records if r.getMessage().startswith("Speaker decision"))
    for part in ("device=Office", "best=u1", "best_score=0.800", "second=u2", "second_score=0.500",
                 "margin=0.300", "threshold=0.600", "samples=device", "decision=recognized"):
        assert part in line


# --- REST API ---------------------------------------------------------------

@pytest.fixture
def api(monkeypatch):
    device_enroll.registry._by_device.clear()
    config.register_devices({_IP: _DEV, "192.0.2.11": _OTHER})
    users = {
        "u1": {"user_id": "u1", "role": "haushalt", "allow_voice_enrollment": True},
        "u2": {"user_id": "u2", "role": "haushalt", "allow_voice_enrollment": False},
    }
    who = {"id": "u1"}

    async def _auth():
        return {"user_id": who["id"], "role": users[who["id"]]["role"]}

    async def _get_user(uid):
        return users[uid]

    async def _lang(uid):
        return "en"

    stored = {"samples": smp.replace_source(smp.replace_source([], smp.WEBAPP, [[1.0]] * 5), smp.device_source("gone"), [[1.0]] * 3)}

    async def _samples(uid):
        return stored["samples"]

    async def _delete(uid, source):
        new = smp.remove_source(stored["samples"], source)
        removed = len(new) != len(stored["samples"])
        stored["samples"] = new
        return removed

    monkeypatch.setattr(enroll_router, "get_user", _get_user)
    monkeypatch.setattr(enroll_router, "get_language", _lang)
    monkeypatch.setattr(enroll_router, "get_samples", _samples)
    monkeypatch.setattr(enroll_router, "delete_source", _delete)
    monkeypatch.setattr(enroll_router, "is_ready", lambda: True)
    app = FastAPI()
    app.include_router(enroll_router.router)
    app.dependency_overrides[enroll_router._require_auth] = _auth
    return TestClient(app), who


def test_api_devices_and_start(api):  # AK-4
    c, who = api
    devices = c.get("/enroll/devices").json()
    assert {d["name"] for d in devices} == {"Office", "Kitchen"}
    r = c.post("/enroll/device-session", json={"device_id": "office"})
    assert r.status_code == 200 and r.json()["state"] == "waiting" and r.json()["expires_in"] >= 118
    assert device_enroll.registry.for_user("u1").language == "en"
    assert c.get("/enroll/device-session").json()["device_id"] == "office"


def test_api_forbidden_without_permission(api):  # AK-5
    c, who = api
    who["id"] = "u2"
    assert c.get("/enroll/devices").status_code == 403
    assert c.post("/enroll/device-session", json={"device_id": "office"}).status_code == 403


def test_api_busy(api):  # AK-10
    c, who = api
    assert c.post("/enroll/device-session", json={"device_id": "office"}).status_code == 200
    who["id"] = "u1"
    users_busy = c.post("/enroll/device-session", json={"device_id": "office"})
    assert users_busy.status_code == 409


def test_api_unknown_device_and_unavailable(api, monkeypatch):  # EC-6
    c, _ = api
    assert c.post("/enroll/device-session", json={"device_id": "nope"}).status_code == 404
    monkeypatch.setattr(enroll_router, "is_ready", lambda: False)
    assert c.post("/enroll/device-session", json={"device_id": "office"}).status_code == 503


def test_api_cancel(api):  # AK-8
    c, _ = api
    assert c.post("/enroll/device-session/cancel").status_code == 404
    c.post("/enroll/device-session", json={"device_id": "office"})
    assert c.post("/enroll/device-session/cancel").status_code == 200
    assert c.get("/enroll/device-session").json()["reason"] == "cancelled"


def test_api_samples_list_and_delete_one_source(api):  # AK-21, AK-22, AK-24
    c, _ = api
    rows = {r["source"]: r for r in c.get("/enroll/me/samples").json()}
    assert rows["webapp"]["count"] == 5 and rows["device:gone"]["kind"] == "unknown_device"
    assert c.delete("/enroll/me/samples", params={"source": "device:gone"}).status_code == 200
    rows = c.get("/enroll/me/samples").json()
    assert [r["source"] for r in rows] == ["webapp"]
    assert c.delete("/enroll/me/samples", params={"source": "device:gone"}).status_code == 404
