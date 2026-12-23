"""
Wyoming transport — HA Voice Device endpoint on port 10300.

Handles direct Wyoming connections from ESPHome devices after wakeword
detection. The gateway runs the full-voice pipeline (faster-whisper STT →
alice-agent → alice-tts (Phonon)) and streams audio back over Wyoming protocol.

PROJ-43 additions:
  - Per-turn Speaker-ID: STT + Speaker-ID run in parallel on every turn.
    The identified user's JWT is used for the alice-agent call.
  - First-turn greeting replaces the wake sound.
  - Enrollment state machine: triggered by specific phrases spoken by an
    identified admin; creates the new user in alice.users.
  - device-mapping.yaml: user_id field removed (identity from Speaker-ID).

Continued conversation: after each TTS response the session stays open and
waits for the next AudioStart/AudioStop cycle. The session ends on a
conversation_end signal from alice-agent, a silence timeout, a TTS
outage, or a device disconnect.

Auth: no JWT from the device. The Wyoming port is only reachable inside the
Docker network. The source IP is mapped to device name/room via
device-mapping.yaml; unknown IPs get a spoken error and no AI call.
"""
from __future__ import annotations

import asyncio
import io
import logging
import uuid
import wave as _wave
from typing import Optional

from wyoming.audio import AudioChunk, AudioStart, AudioStop
from wyoming.event import Event
from wyoming.info import Describe, Info
from wyoming.server import AsyncEventHandler, AsyncServer

from . import config, device_enroll, tts
from . import samples as smp
from .hallucination import get_filter as get_hallucination_filter
from .hallucination import get_stop_filter
from .pipeline import VoicePipeline
from .stt import STTError, get_engine

logger = logging.getLogger("alice-speech-gateway.wyoming")

_SAMPLE_RATE = 48000
_SAMPLE_WIDTH = 2
_CHANNELS = 1
_MAX_DEVICE_CHUNK = 4096
_BYTES_PER_SEC = _SAMPLE_RATE * _SAMPLE_WIDTH * _CHANNELS  # 96 000 B/s at 48 kHz


def _pcm_to_wav(pcm: bytes, *, rate: int, channels: int, sampwidth: int) -> bytes:
    buf = io.BytesIO()
    with _wave.open(buf, "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(sampwidth)
        wf.setframerate(rate)
        wf.writeframes(pcm)
    return buf.getvalue()


class _EnrollEnd(Exception):
    """Device enrollment ends without saving; `reason` is shown in the WebApp."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class GatewayWyomingHandler(AsyncEventHandler):
    """One handler instance per HA Voice Device connection."""

    _disconnected = False

    def __init__(self, *args, device_mapping: dict[str, config.Device], wyoming_info: Info, **kwargs):
        super().__init__(*args, **kwargs)
        self._device_mapping = device_mapping
        self._info = wyoming_info
        peername = self.writer.get_extra_info("peername")
        self._client_ip: str = peername[0] if peername else ""
        self._event_queue: asyncio.Queue[Event] = asyncio.Queue()
        self._loop_task: asyncio.Task | None = None

    async def handle_event(self, event: Event) -> bool:
        if self._loop_task is not None and self._loop_task.done():
            return False

        if not AudioChunk.is_type(event.type):
            logger.debug(
                "Wyoming event: type=%r data=%r client_ip=%s",
                event.type, event.data, self._client_ip,
            )

        if Describe.is_type(event.type):
            await self.write_event(self._info.event())
            return True

        if AudioStart.is_type(event.type) or AudioChunk.is_type(event.type) or AudioStop.is_type(event.type):
            if self._loop_task is None:
                self._loop_task = asyncio.create_task(self._conversation_loop())
            await self._event_queue.put(event)

        return True

    async def disconnect(self) -> None:
        # PROJ-103: wake a pending _collect_audio so a running device enrollment
        # notices the lost connection (AK-8).
        self._disconnected = True
        self._event_queue.put_nowait(None)  # type: ignore[arg-type]

    async def _conversation_loop(self) -> None:
        """Run a continued-conversation loop for this HA device connection."""
        from . import enrollment as enroll_mod
        from . import speaker_db
        from . import speaker_id as sid_mod

        session_id = str(uuid.uuid4())
        device = self._device_mapping.get(self._client_ip)
        device_label = device.name if device else self._client_ip
        pipeline: Optional[VoicePipeline] = None
        turn_count = 0
        active_enrollment: Optional[enroll_mod.EnrollmentSession] = None

        # Load enrolled voice profiles once per session
        speaker_profiles: list[dict] = []
        if speaker_db.is_ready():
            try:
                speaker_profiles = await speaker_db.load_all_profiles()
            except Exception as exc:
                logger.warning("Could not load speaker profiles: %s", exc)

        # PROJ-103 — a wake word at a device with an open re-enrollment window
        # starts that dialog instead of a normal session (AK-6, AK-9). Checked
        # only here, so a session that was already running is not interrupted (EC-3).
        if device is not None:
            window = device_enroll.registry.claim(device.id)
            if window is not None:
                await self._run_device_enrollment(window, device, session_id)
                await self._close()
                return

        while True:
            collected = await self._collect_audio()
            if collected is None:
                logger.info(
                    "Wyoming silence timeout — session ending",
                    extra={"session_id": session_id, "device": device_label},
                )
                break
            audio_pcm, pcm_rate, pcm_width, pcm_channels = collected

            if device is None:
                logger.warning("Unknown Wyoming client IP: %r", self._client_ip)
                await self._speak_error(config.SPEECH_ERRORS["unknown_device"])
                break

            if len(audio_pcm) < pcm_rate * pcm_width * config.MIN_AUDIO_SECONDS:
                await self._speak_error(config.SPEECH_ERRORS["audio_too_short"])
                continue

            # Convert PCM → WAV once; reused for STT, Speaker-ID, and enrollment
            wav = _pcm_to_wav(audio_pcm, rate=pcm_rate, channels=pcm_channels, sampwidth=pcm_width)

            # --- Enrollment turn: feed audio to state machine ---
            if active_enrollment is not None:
                still_active = await self._run_enrollment_turn(
                    active_enrollment, wav, speaker_profiles, smp.device_source(device.id)
                )
                if not still_active:
                    active_enrollment = None
                continue

            # --- PROJ-85 — stop a playing timer melody on this device ---
            # The user just started a new turn (AudioStart/Stop collected), so a
            # timer melody on this device must stop *now* — not after STT, which
            # costs real time. "Hey Jarvis" bypasses HA's Assist pipeline
            # entirely (PROJ-42), so HA's assist_satellite entity never reflects
            # this; the gateway is the only place that knows a turn just began.
            # Started in parallel with STT/Speaker-ID below; its announcement
            # result is awaited later, once transcript/speaker are known, so it
            # never adds latency to the normal command path.
            device_key = (
                device.room.replace(" ", "_") if device.room
                else device.name.replace(" ", "_")
            )
            pending_task = asyncio.create_task(
                self._announce_expired_timers(device_key, _token_for(None))
            )

            # --- Run STT + Speaker-ID in parallel ---
            stt_task = asyncio.create_task(get_engine().transcribe(wav, config.SPEECH_LANGUAGE))

            speaker_task: Optional[asyncio.Task] = None
            threshold = (
                device.speaker_threshold if device.speaker_threshold is not None
                else config.SPEAKER_THRESHOLD
            )
            min_margin = (
                device.speaker_min_margin if device.speaker_min_margin is not None
                else config.SPEAKER_MIN_MARGIN
            )
            if sid_mod.is_ready() and speaker_profiles:
                speaker_task = asyncio.create_task(
                    sid_mod.identify_from_audio(
                        wav, speaker_profiles, smp.device_source(device.id), threshold, min_margin
                    )
                )

            try:
                transcript = await stt_task
            except STTError:
                if speaker_task:
                    speaker_task.cancel()
                await self._speak_error(config.SPEECH_ERRORS["stt_failed"])
                continue

            spk_user_id: Optional[str] = None
            spk_confidence: float = 0.0
            spk_display_name: Optional[str] = None
            if speaker_task is not None:
                try:
                    decision = await asyncio.wait_for(speaker_task, timeout=2.0)
                except (asyncio.TimeoutError, Exception) as exc:
                    logger.warning("Speaker-ID result discarded: %s", exc)
                    decision = None
                if decision is not None:
                    spk_user_id = decision.user_id
                    spk_confidence = decision.best_score
                    spk_display_name = decision.display_name
                    # AK-20: one line per turn with all values and the decision.
                    logger.info(
                        "Speaker decision: session=%s device=%s best=%s best_score=%.3f "
                        "second=%s second_score=%s margin=%s threshold=%.3f min_margin=%.3f "
                        "samples=%s decision=%s",
                        session_id, device_label, decision.best_user, decision.best_score,
                        decision.second_user,
                        "-" if decision.second_score is None else f"{decision.second_score:.3f}",
                        "-" if decision.margin is None else f"{decision.margin:.3f}",
                        decision.threshold, decision.min_margin, decision.scope,
                        "recognized" if decision.recognized else "guest",
                        extra={"session_id": session_id, "device": device_label},
                    )

            if not transcript.strip():
                # Genuine silence — end session quietly (PROJ-42 Bug 4 fix).
                # PROJ-85: the melody-stop request (kicked off above) must
                # still be awaited here — otherwise a bare wakeword with no
                # spoken command breaks out of the loop before the request
                # finishes and the melody keeps playing until the *next*
                # "Hey Jarvis" turn actually awaits it (found live 2026-09-17).
                try:
                    await asyncio.wait_for(pending_task, timeout=3.0)
                except Exception as exc:
                    logger.warning("Timer pending check failed: %s", exc)
                logger.info(
                    "Wyoming session ended — no speech detected",
                    extra={"session_id": session_id, "device": device_label},
                )
                break

            logger.info(
                "Wyoming STT: %r  speaker=%r conf=%.2f",
                transcript, spk_user_id, spk_confidence,
                extra={"session_id": session_id, "device": device.name},
            )

            # --- PROJ-85 — timer expiry announcement ---
            # The melody-stop request went out already (kicked off above,
            # before STT). Its result is the German announcement, if any, for
            # a timer that expired on this device.
            try:
                announced, alarm_acknowledged = await pending_task
            except Exception as exc:
                logger.warning("Timer pending check failed: %s", exc)
                announced, alarm_acknowledged = None, False
            if announced or alarm_acknowledged:
                # Spec: "die Melodie stoppt sofort und Alice sagt eine
                # Ablauf-Meldung an" — addressing the device while its melody
                # is playing is the acknowledgement itself, not a new command.
                # Speak only the announcement instead of also running this
                # turn's transcript through enrollment/chat (live QA finding
                # 2026-09-17: saying "Stopp" during the melody got its own,
                # unwanted LLM reply), then close the session like every other
                # acknowledgement (Alltagsnutzung 2026-10-17: listening for a
                # follow-up was disruptive; a new request needs a new wakeword).
                # Refinement 2026-10-15: the alarm rings on all devices; if a
                # second device was addressed at the same moment and lost the
                # atomic claim, it gets no text but the same pure-ack handling.
                if announced:
                    await self._speak_text(announced)
                logger.info(
                    "Wyoming conversation ended by timer acknowledgement",
                    extra={"session_id": session_id, "device": device_label},
                )
                break

            # --- Enrollment trigger check (admin only, before AI call) ---
            is_trigger, enroll_role = enroll_mod.is_enrollment_intent(transcript)
            if is_trigger:
                if spk_user_id:
                    user_info = await speaker_db.get_user(spk_user_id)
                    if user_info and user_info.get("role") == "admin":
                        active_enrollment = enroll_mod.EnrollmentSession(
                            role=enroll_role,
                            username_checker=speaker_db.username_exists,
                        )
                        logger.info(
                            "Enrollment triggered by admin %s (role=%s)",
                            spk_user_id, enroll_role,
                        )
                        await self._speak_text(active_enrollment.first_prompt())
                        continue
                # Not admin or unrecognised → reject
                await self._speak_error(config.SPEECH_ERRORS["enrollment_not_admin"])
                continue

            # --- PROJ-170 — stop word ends the session silently ---
            # Whole-text match only, any speaker, any turn. Runs after the
            # timer acknowledgement and the active enrollment (both handled
            # above), before the agent is called.
            if get_stop_filter().matches(transcript):
                logger.info(
                    "Wyoming session ended by stop word "
                    "(session=%s device=%s turn=%d text=%r)",
                    session_id, device_label, turn_count + 1, transcript,
                    extra={"session_id": session_id, "device": device_label},
                )
                break

            # --- PROJ-157 — drop Whisper hallucinations in follow-up turns ---
            # Only after at least one answered turn, only on a whole-text phrase
            # match and only if no speaker was recognised (timeout = unknown).
            if (
                turn_count >= 1
                and spk_user_id is None
                and get_hallucination_filter().matches(transcript)
            ):
                logger.info(
                    "Wyoming follow-up discarded as hallucination "
                    "(session=%s device=%s turn=%d audio=%.1fs speaker_conf=%.2f text=%r)",
                    session_id, device_label, turn_count + 1,
                    len(audio_pcm) / (pcm_rate * pcm_width * pcm_channels),
                    spk_confidence, transcript,
                    extra={"session_id": session_id, "device": device_label},
                )
                break

            # --- Normal pipeline turn ---
            turn_count += 1
            is_first_turn = turn_count == 1

            if pipeline is None:
                pipeline = VoicePipeline(
                    session_id=session_id,
                    user_id=spk_user_id or "guest",
                    jwt_token=_token_for(spk_user_id),
                    stt=get_engine(),
                    send_status=self._noop_status,
                    send_audio=self._send_audio,
                    tts_target_rate=_SAMPLE_RATE,
                    device_id=(
                        device.room.replace(" ", "_") if device.room
                        else device.name.replace(" ", "_")
                    ),
                    jwt_factory=_service_token_for,
                )
                logger.info(
                    "Wyoming session start",
                    extra={
                        "session_id": session_id,
                        "user_id": spk_user_id or "guest",
                        "mode": "wyoming",
                        "device": device.name,
                        "room": device.room,
                        "client_ip": self._client_ip,
                    },
                )

            log = {
                "session_id": session_id,
                "mode": "wyoming",
                "device": device.name,
                "room": device.room,
            }
            logger.info(
                "Wyoming turn start (turn=%d speaker=%r conf=%.2f)",
                turn_count, spk_user_id, spk_confidence,
                extra=log,
            )

            await self.write_event(
                AudioStart(rate=_SAMPLE_RATE, width=_SAMPLE_WIDTH, channels=_CHANNELS).event()
            )
            try:
                result = await pipeline.run_text_turn(
                    transcript,
                    speaker_user_id=spk_user_id,
                    speaker_confidence=spk_confidence,
                    speaker_display_name=spk_display_name,
                    is_first_turn=is_first_turn,
                )
            except tts.TTSError:
                logger.error("Wyoming TTS unavailable — ending session", extra=log)
                break
            finally:
                await self.write_event(AudioStop().event())

            logger.info("Wyoming turn done", extra=log)

            if result.no_speech:
                logger.info("Wyoming session ended — no speech detected", extra=log)
                break

            if result.conversation_ended:
                logger.info("Wyoming conversation ended by AI signal", extra=log)
                break

        logger.info(
            "Wyoming session end",
            extra={"session_id": session_id, "device": device_label, "client_ip": self._client_ip},
        )
        try:
            self.writer.close()
            await self.writer.wait_closed()
        except Exception:
            pass

    async def _close(self) -> None:
        try:
            self.writer.close()
            await self.writer.wait_closed()
        except Exception:
            pass

    async def _enroll_collect(self, es) -> tuple[bytes, int, int, int]:
        """Next recording within the window; raises _EnrollEnd on cancel/expiry/disconnect."""
        if es.cancel_event.is_set():
            raise _EnrollEnd("cancelled")
        collect = asyncio.create_task(self._collect_audio(timeout=max(es.remaining(), 0.01)))
        cancel = asyncio.create_task(es.cancel_event.wait())
        try:
            await asyncio.wait({collect, cancel}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for t in (collect, cancel):
                if not t.done():
                    t.cancel()
        if cancel.done() and not cancel.cancelled():
            raise _EnrollEnd("cancelled")
        result = collect.result() if collect.done() and not collect.cancelled() else None
        if result is None:
            raise _EnrollEnd("disconnected" if self._disconnected else "expired_running")
        return result

    async def _enroll_record(self, es, prompt: str, texts: dict) -> tuple[bytes, list[float]]:
        """
        Speak `prompt`, record the answer, return (wav, embedding). Too short,
        no speech or no embedding → ask again; after ENROLL_MAX_ATTEMPTS the
        whole flow ends (AK-11).
        """
        from . import speaker_id as sid_mod

        for attempt in range(config.ENROLL_MAX_ATTEMPTS):
            await self._speak_text(prompt if attempt == 0 else texts["retry"], es.language)
            pcm, rate, width, channels = await self._enroll_collect(es)
            if len(pcm) < rate * width * channels * config.ENROLL_MIN_AUDIO_SECONDS:
                continue
            wav = _pcm_to_wav(pcm, rate=rate, channels=channels, sampwidth=width)
            try:
                transcript = await get_engine().transcribe(wav, config.SPEECH_LANGUAGE)
            except STTError:
                continue
            if not transcript.strip():
                continue
            emb = await sid_mod.extract_embedding(wav)
            if emb is None:
                continue
            return wav, emb.tolist()
        raise _EnrollEnd("too_many_failures")

    async def _run_device_enrollment(self, es, device: config.Device, session_id: str) -> None:
        """
        PROJ-103 — dialog for re-enrolling the window owner's voice at this
        device: 5 sentences, a free test sentence, then save. No speaker
        recognition and no call to alice-agent happens here (AK-6, AK-9).
        Nothing is saved unless every step succeeded (AK-8).
        """
        import numpy as np

        from . import speaker_db
        from . import speaker_id as sid_mod

        texts = config.enroll_texts(es.language)
        log = {"session_id": session_id, "device": device.name}
        logger.info("Device enrollment started (user=%s device=%s)", es.user_id, device.id, extra=log)
        try:
            # The audio that came with the wake word is not a sample.
            await self._enroll_collect(es)
            await self._speak_text(texts["intro"], es.language)

            embeddings: list[list[float]] = []
            sentences = texts["sentences"][: es.total]
            for i, sentence in enumerate(sentences, start=1):
                es.step, es.sentence = i, sentence
                prompt = texts["sentence"].format(n=i, total=len(sentences), sentence=sentence)
                _, emb = await self._enroll_record(es, prompt, texts)
                embeddings.append(emb)

            # Test sentence: scored against the new samples, never stored (AK-7).
            es.state, es.step, es.sentence = device_enroll.TESTING, es.total, None
            _, test_emb = await self._enroll_record(es, texts["test"], texts)
            profiles = await speaker_db.load_all_profiles()
            now = [{"embedding": e, "source": smp.device_source(device.id)} for e in embeddings]
            candidate = [p for p in profiles if p["user_id"] != es.user_id]
            candidate.append({"user_id": es.user_id, "display_name": es.user_id, "samples": now})
            threshold = (
                device.speaker_threshold if device.speaker_threshold is not None
                else config.SPEAKER_THRESHOLD
            )
            min_margin = (
                device.speaker_min_margin if device.speaker_min_margin is not None
                else config.SPEAKER_MIN_MARGIN
            )
            d = sid_mod.decide(
                np.array(test_emb), candidate, smp.device_source(device.id), threshold, min_margin
            )
            others = [
                r[0] for p in candidate if p["user_id"] != es.user_id
                if (r := sid_mod.user_score(np.array(test_emb), p["samples"], smp.device_source(device.id)))
            ]
            own = sid_mod.user_score(np.array(test_emb), now, smp.device_source(device.id))
            es.result = {
                "score": own[0] if own else 0.0,
                "second_score": max(others, default=None),
                "threshold": threshold,
                "min_margin": min_margin,
                "recognized": d.recognized and d.user_id == es.user_id,
            }

            # Last abort point: after this the write is committed (EC-8: saved even if not recognised).
            if es.cancel_event.is_set():
                raise _EnrollEnd("cancelled")
            es.state = device_enroll.SAVING
            try:
                await speaker_db.save_embeddings(es.user_id, embeddings, smp.device_source(device.id))
            except Exception as exc:
                logger.error("Saving device samples failed: %s", exc, extra=log)
                es.finish(device_enroll.ABORTED, "save_failed")
                await self._speak_text(texts["save_failed"], es.language)
                return
            es.finish(device_enroll.DONE)
            logger.info(
                "Device enrollment done (user=%s device=%s score=%.3f recognized=%s)",
                es.user_id, device.id, es.result["score"], es.result["recognized"], extra=log,
            )
            await self._speak_text(texts["done"], es.language)
        except _EnrollEnd as end:
            es.finish(device_enroll.ABORTED, end.reason)
            logger.info(
                "Device enrollment aborted (user=%s device=%s reason=%s)",
                es.user_id, device.id, end.reason, extra=log,
            )
            if end.reason != "disconnected":
                await self._speak_text(texts["aborted"], es.language)
        except asyncio.CancelledError:
            es.finish(device_enroll.ABORTED, "disconnected")
            raise
        except Exception as exc:  # noqa: BLE001 — never leave the window dangling
            logger.error("Device enrollment failed: %s", exc, extra=log)
            es.finish(device_enroll.ABORTED, "error")

    async def _run_enrollment_turn(
        self,
        session,
        wav: bytes,
        speaker_profiles: list[dict],
        source: str = smp.WEBAPP,
    ) -> bool:
        """
        Feed one turn to the enrollment state machine and speak the response.
        Returns True if enrollment is still in progress, False when done.
        """
        from . import speaker_db
        from . import speaker_id as sid_mod

        try:
            transcript = await get_engine().transcribe(wav, config.SPEECH_LANGUAGE)
        except STTError:
            transcript = ""

        prompt = await session.process_turn(transcript, wav)

        # For non-terminal turns (questions, retries) and aborts, speak the
        # prompt immediately. The success prompt is held back until the DB
        # write actually succeeds (BUG-2) so the user never hears "Einrollung
        # abgeschlossen" for a user that was never persisted.
        if not (session.is_done and session.succeeded):
            await self._speak_text(prompt)
            return not session.is_done

        sample_audio_list = session.get_sample_audio()
        embeddings: list[list[float]] = []
        if sid_mod.is_ready():
            for sample_wav in sample_audio_list:
                emb = await sid_mod.extract_embedding(sample_wav)
                if emb is not None:
                    embeddings.append(emb.tolist())

        saved = False
        if embeddings:
            try:
                await speaker_db.create_enrolled_user(
                    username=session.username,
                    display_name=session.display_name,
                    anrede=session.anrede,
                    sprache=session.sprache,
                    role=session.role,
                    embeddings=embeddings,
                    source=source,  # PROJ-103: samples belong to the device they came from
                )
                logger.info(
                    "Enrollment complete: %s (%d embeddings)", session.username, len(embeddings)
                )
                # DB write confirmed — reload failure must not undo this (OBS-2).
                saved = True
            except Exception as exc:
                logger.error("Failed to save enrolled user: %s", exc)

            if saved:
                # Refresh profiles in-place so the new user is recognisable immediately.
                # Non-fatal: the user was already persisted.
                try:
                    speaker_profiles.clear()
                    new_profiles = await speaker_db.load_all_profiles()
                    speaker_profiles.extend(new_profiles)
                except Exception as exc:
                    logger.warning("Profile reload after enrollment failed: %s", exc)
        else:
            logger.warning("Enrollment %s: no embeddings extracted", session.username)

        # Speak success only after a confirmed write; otherwise tell the user it failed.
        await self._speak_text(prompt if saved else config.SPEECH_ENROLLMENT["save_failed"])
        return False  # done

    async def _collect_audio(
        self, timeout: float | None = None
    ) -> tuple[bytes, int, int, int] | None:
        """Wait for one AudioStart/AudioChunk*/AudioStop block.

        Returns None on silence timeout (`timeout`, default
        SILENCE_TIMEOUT_SECONDS) or when the device disconnected.
        """
        audio = bytearray()
        collecting = False
        rate, width, channels = _SAMPLE_RATE, _SAMPLE_WIDTH, _CHANNELS
        while True:
            try:
                event = await asyncio.wait_for(
                    self._event_queue.get(),
                    timeout=config.SILENCE_TIMEOUT_SECONDS if timeout is None else timeout,
                )
            except asyncio.TimeoutError:
                return None

            if event is None:  # disconnect sentinel
                return None
            if AudioStart.is_type(event.type):
                evt = AudioStart.from_event(event)
                rate, width, channels = evt.rate, evt.width, evt.channels
                audio.clear()
                collecting = True
            elif AudioChunk.is_type(event.type) and collecting:
                audio.extend(AudioChunk.from_event(event).audio)
            elif AudioStop.is_type(event.type) and collecting:
                return bytes(audio), rate, width, channels

    async def _send_audio(self, chunk: bytes) -> None:
        for offset in range(0, len(chunk), _MAX_DEVICE_CHUNK):
            data = chunk[offset : offset + _MAX_DEVICE_CHUNK]
            await self.write_event(
                AudioChunk(
                    rate=_SAMPLE_RATE, width=_SAMPLE_WIDTH, channels=_CHANNELS,
                    audio=data,
                ).event()
            )
            await asyncio.sleep(len(data) / _BYTES_PER_SEC)

    async def _speak_text(self, message: str, language: str | None = None) -> None:
        """Stream a spoken message to the device, framed as a Wyoming audio block."""
        await self.write_event(
            AudioStart(rate=_SAMPLE_RATE, width=_SAMPLE_WIDTH, channels=_CHANNELS).event()
        )
        try:
            kwargs = {"language": language} if language else {}
            async for chunk in tts.synthesize(message, target_rate=_SAMPLE_RATE, **kwargs):
                await self._send_audio(chunk)
        except tts.TTSError:
            logger.error("Cannot speak — TTS unavailable")
        finally:
            await self.write_event(AudioStop().event())

    async def _speak_error(self, message: str) -> None:
        await self._speak_text(message)

    async def _noop_status(self, _status: str) -> None:
        return

    async def _announce_expired_timers(
        self, device_key: str, jwt_token: str
    ) -> tuple[str | None, bool]:
        """PROJ-85 — poll alice-agent's /stream/timers/pending at the
        start of a turn. Server-side, if a timer alarm rings, the melody stops
        on ALL Voice PE (spec: addressing any device acknowledges house-wide —
        HA's assist_satellite state cannot drive this, "Hey Jarvis" bypasses
        HA's Assist pipeline entirely per PROJ-42, so the gateway is the only
        place that knows a new turn just began), and every expired,
        unacknowledged timer is claimed atomically for this device.

        Returns (announcement to speak or None, alarm_acknowledged). The flag
        is true when this turn ended an alarm, also without text (another
        device took the announcement a moment earlier) — the utterance is
        then a pure acknowledgement. Best-effort: any error means
        (None, False), i.e. a normal turn.
        """
        import httpx

        url = f"{config.CHAT_STREAM_URL}/stream/timers/pending"
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.get(
                    url,
                    params={"channel": f"esphome:{device_key}"},
                    headers={"Authorization": f"Bearer {jwt_token}"},
                )
                if resp.status_code != 200:
                    return None, False
                body = resp.json() or {}
                return body.get("announcement"), bool(body.get("alarm_acknowledged"))
        except Exception as exc:
            logger.debug("Timer pending check failed: %s", exc)
            return None, False


def _service_token_for(user_id: str) -> str:
    from .service_token import mint_service_token
    return mint_service_token(user_id)


def _token_for(user_id: Optional[str]) -> str:
    """Mint a service token for the identified speaker, or a guest placeholder."""
    from .service_token import mint_service_token
    return mint_service_token(user_id or "00000000-0000-0000-0000-000000000000")


async def run_wyoming_server(device_mapping: dict[str, config.Device], wyoming_info: Info) -> None:
    """Start the Wyoming TCP server. Runs for the app lifetime."""
    uri = f"tcp://0.0.0.0:{config.WYOMING_PORT}"
    server = AsyncServer.from_uri(uri)
    logger.info("Wyoming server listening on %s", uri)

    def _handler_factory(*args, **kwargs):
        return GatewayWyomingHandler(
            *args, device_mapping=device_mapping, wyoming_info=wyoming_info, **kwargs
        )

    await server.run(_handler_factory)
