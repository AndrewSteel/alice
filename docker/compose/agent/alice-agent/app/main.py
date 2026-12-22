"""
alice-agent — FastAPI service that streams chat responses from Ollama
to the client over Server-Sent Events (SSE).

Endpoints:
  POST /stream/chat          — main streaming chat endpoint (SSE)
  GET  /health
  GET  /metrics              — Prometheus

The service is mounted by nginx under /api/stream/* (PROJ-32).
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import time
import uuid
from contextlib import asynccontextmanager

import httpx
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import Response, StreamingResponse
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from pydantic import BaseModel, Field, field_validator

from . import (admin_dashboard, fixed_reply, steps, calendar_tools, ha_path, ha_tool, liveness, lists_replies, lists_tools, mcp_client, memory,
               mcp_guard, metrics, streaming, tools)
from . import timer_scheduler as _timer_scheduler
from . import timers as _timers
from .auth import verify_jwt

# ---------------------------------------------------------------------------
# Logging — structured JSON
# ---------------------------------------------------------------------------
LOG_LEVEL = os.environ.get("LOG_LEVEL", "INFO").upper()


class _JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        for k in ("session_id", "user_id", "latency_ms", "path", "kind", "length"):    # kind/length: PROJ-167 AK-19
            v = getattr(record, k, None)
            if v is not None:
                payload[k] = v
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return mcp_client.redact(json.dumps(payload, ensure_ascii=False))


_root = logging.getLogger()
_root.handlers.clear()
_handler = logging.StreamHandler()
_handler.setFormatter(_JsonFormatter())
_root.addHandler(_handler)
_root.setLevel(LOG_LEVEL)
logger = logging.getLogger("alice-agent")


# ---------------------------------------------------------------------------
# App + lifespan
# ---------------------------------------------------------------------------
scheduler = _timer_scheduler.TimerScheduler(memory.pool)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # PROJ-134: a broken MCP configuration fails at startup with a clear message, not on the first request
    for srv in mcp_client.manager().servers.values():
        logger.info("MCP server configured: %s (roles: %s)", srv.cfg.name, ",".join(sorted(srv.cfg.roles)))
    await memory.init_pool()
    scheduler.start()  # PROJ-85 — timer expiry watcher + startup reconcile
    try:
        yield
    finally:
        await scheduler.stop()
        await memory.close_pool()


app = FastAPI(title="alice-agent", version="1.0.0", lifespan=lifespan)


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------
class ChatRequest(BaseModel):
    session_id: str = Field(..., description="UUID der Session")
    content: str = Field(..., description="Nutzer-Nachricht")

    @field_validator("session_id")
    @classmethod
    def _check_uuid(cls, v: str) -> str:
        try:
            uuid.UUID(v)
        except Exception as exc:
            raise ValueError("session_id muss eine UUID sein") from exc
        return v

    @field_validator("content")
    @classmethod
    def _check_content(cls, v: str) -> str:
        v = (v or "").strip()
        if not v:
            raise ValueError("content darf nicht leer sein")
        if len(v) > 8000:
            raise ValueError("content ist zu lang (max 8000 Zeichen)")
        return v

    source: str | None = Field(None, description="Eingabequelle: webapp_cc | webapp_mic | esphome")

    @field_validator("source")
    @classmethod
    def _check_source(cls, v: str | None) -> str | None:
        if v is not None:
            valid = {"webapp_cc", "webapp_mic", "esphome"}
            if v not in valid and not v.startswith("esphome:"):
                raise ValueError("source muss webapp_cc, webapp_mic, esphome oder esphome:<raum> sein")
        return v


# ---------------------------------------------------------------------------
# /health and /metrics
# ---------------------------------------------------------------------------
@app.get("/health")
async def health():
    db_ok = await memory.healthy()
    jwt_ok = bool(os.environ.get("JWT_PUBLIC_KEY_PATH"))
    status = "ok" if (db_ok and jwt_ok) else "degraded"
    return {"status": status, "db": db_ok, "jwt_public_key": jwt_ok}


@app.get("/metrics")
async def get_metrics() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


# ---------------------------------------------------------------------------
# Admin middleware
# ---------------------------------------------------------------------------
def _require_admin(jwt_payload: dict = Depends(verify_jwt)) -> dict:
    if jwt_payload.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Admin-Zugriff erforderlich")
    return jwt_payload


# ---------------------------------------------------------------------------
# /admin/sessions — PROJ-52
# ---------------------------------------------------------------------------
@app.get("/admin/sessions")
async def admin_list_sessions(
    page: int = 1,
    limit: int = 20,
    jwt_payload: dict = Depends(_require_admin),
):
    if limit > 100:
        limit = 100
    if page < 1:
        page = 1
    offset = (page - 1) * limit

    rows = await memory.pool().fetch(
        """
        SELECT
            s.session_id::text,
            COALESCE(u.display_name, u.username) AS username,
            s.started_at::text,
            s.last_activity::text,
            s.session_type,
            s.title,
            s.source,
            s.message_count
        FROM alice.sessions s
        JOIN alice.users u ON s.user_id = u.id
        WHERE s.started_at >= NOW() - INTERVAL '30 days'
        ORDER BY s.started_at DESC
        LIMIT $1 OFFSET $2
        """,
        limit,
        offset,
    )

    total_row = await memory.pool().fetchrow(
        """
        SELECT COUNT(*) AS cnt
        FROM alice.sessions
        WHERE started_at >= NOW() - INTERVAL '30 days'
        """
    )

    return {
        "sessions": [dict(r) for r in rows],
        "total": int(total_row["cnt"]),
        "page": page,
        "limit": limit,
    }


@app.get("/admin/sessions/{session_id}")
async def admin_get_session(
    session_id: str,
    jwt_payload: dict = Depends(_require_admin),
):
    try:
        uuid.UUID(session_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Ungültige session_id")

    session_row = await memory.pool().fetchrow(
        """
        SELECT
            s.session_id::text,
            COALESCE(u.display_name, u.username) AS username,
            s.started_at::text,
            s.last_activity::text,
            s.session_type,
            s.title,
            s.source
        FROM alice.sessions s
        JOIN alice.users u ON s.user_id = u.id
        WHERE s.session_id = $1::uuid
        """,
        session_id,
    )

    if not session_row:
        raise HTTPException(status_code=404, detail="Session nicht gefunden")

    msg_rows = await memory.pool().fetch(
        """
        SELECT id, role, content, msg_type, timestamp::text
        FROM alice.messages
        WHERE session_id = $1::uuid
        ORDER BY timestamp ASC
        """,
        session_id,
    )

    return {
        "session": dict(session_row),
        "messages": [dict(r) for r in msg_rows],
    }


@app.delete("/admin/sessions/{session_id}")
async def admin_delete_session(
    session_id: str,
    jwt_payload: dict = Depends(_require_admin),
):
    try:
        uuid.UUID(session_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Ungültige session_id")

    result = await memory.pool().execute(
        "DELETE FROM alice.sessions WHERE session_id = $1::uuid",
        session_id,
    )

    if result == "DELETE 0":
        raise HTTPException(status_code=404, detail="Session nicht gefunden")

    return {"deleted": True}


# ---------------------------------------------------------------------------
# /admin/dashboard — PROJ-77
# ---------------------------------------------------------------------------
@app.get("/admin/weaviate/schemas")
async def admin_weaviate_schemas(jwt_payload: dict = Depends(_require_admin)):
    try:
        schemas = await admin_dashboard.get_weaviate_schemas()
    except admin_dashboard.UpstreamError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return {"schemas": schemas}


@app.get("/admin/n8n/executions/running")
async def admin_n8n_running_executions(jwt_payload: dict = Depends(_require_admin)):
    try:
        return await admin_dashboard.get_running_executions()
    except admin_dashboard.UpstreamError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.get("/admin/n8n/executions/failed")
async def admin_n8n_failed_executions(jwt_payload: dict = Depends(_require_admin)):
    try:
        return await admin_dashboard.get_failed_executions_7d()
    except admin_dashboard.UpstreamError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# /admin/dms — PROJ-80
# ---------------------------------------------------------------------------
@app.get("/admin/dms/coverage")
async def admin_dms_coverage(jwt_payload: dict = Depends(_require_admin)):
    try:
        return await admin_dashboard.get_dms_coverage()
    except admin_dashboard.UpstreamError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.get("/admin/dms/quality-warnings")
async def admin_dms_quality_warnings(jwt_payload: dict = Depends(_require_admin)):
    try:
        return await admin_dashboard.get_dms_quality_warnings()
    except admin_dashboard.UpstreamError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.get("/admin/dms/drilldown")
async def admin_dms_drilldown(
    doc_type: str,
    dimension: str,
    jwt_payload: dict = Depends(_require_admin),
):
    try:
        rows = await admin_dashboard.get_dms_drilldown(doc_type, dimension)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except admin_dashboard.UpstreamError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return {"rows": rows}


# ---------------------------------------------------------------------------
# /stream/chat
# ---------------------------------------------------------------------------
class _SkipFastPath(Exception):
    """Control flow: the request is routed straight to the LLM (PROJ-87)."""

async def _persist_and_record_metrics(
    *,
    path_label: str,
    request_start_ms: float,
    session_id: str,
    user_id: str,
    user_message: str,
    final_text: str,
    tool_calls_log: list[dict],
    usage: dict,
    side: dict,
    log_extra: dict,
) -> None:
    """
    Persist the assistant's response and record Prometheus metrics.

    Called via asyncio.shield() from event_generator()'s finally block: a
    client that closes the SSE connection right after [DONE] (e.g.
    alice-speech-gateway, which returns as soon as it reads [DONE]) can race
    uvicorn's disconnect detection against that finally block and get the
    streaming task cancelled mid-await. Running this as a shielded, independent
    task means it still completes — otherwise the response is silently never
    persisted and chat_requests_total/chat_latency_seconds are never recorded.
    """
    latency_ms = int((time.monotonic() - request_start_ms) * 1000)
    tool_results_meta = {
        "path_taken": path_label,
        "latency_ms": latency_ms,
        "llm_used": path_label not in ("HA_FAST", "FIXED"),
        "usage": usage,
    }
    try:
        if path_label == "HA_FAST":
            await memory.insert_ha_result(
                session_id=session_id,
                user_id=user_id,
                content=final_text or "",
                tool_results=tool_results_meta,
                tool_calls=tool_calls_log or None,
            )
        else:
            thinking_text = side.get("thinking_text", "")
            await memory.insert_llm_thinking(session_id, user_id, thinking_text)
            await memory.insert_llm_response(
                session_id=session_id,
                user_id=user_id,
                content=final_text or "",
                tool_calls=tool_calls_log or None,
                tool_results=tool_results_meta,
                token_count=int(usage.get("completion_tokens") or 0),
            )
            if final_text and path_label != "FIXED":    # PROJ-167: a fixed output starts no LLM run
                if await memory.session_needs_title(session_id):
                    asyncio.create_task(
                        memory.generate_title_async(session_id, user_message, final_text)
                    )
    except Exception as exc:
        logger.error("Failed to persist response: %s", exc, extra=log_extra)

    metrics.CHAT_REQUESTS_TOTAL.labels(path=path_label).inc()
    metrics.CHAT_LATENCY_SECONDS.labels(path=path_label).observe(latency_ms / 1000.0)
    logger.info(
        "chat completed",
        extra={**log_extra, "latency_ms": latency_ms, "path": path_label},
    )


_release_tasks: set[asyncio.Future] = set()  # keeps the PROJ-154 release tasks alive until done


@app.post("/stream/chat")
async def stream_chat_endpoint(
    body: ChatRequest,
    request: Request,
    jwt_payload: dict = Depends(verify_jwt),
):
    """
    Server-Sent Events streaming chat endpoint.

    The user_id comes ONLY from the verified JWT — body.user_id is ignored.
    """
    user_id = jwt_payload["user_id"]
    # Raw bearer token (already verified) — forwarded to alice-calendar, whose
    # Google token retrieval is scoped to the calling user (PROJ-87).
    raw_token = (request.headers.get("authorization") or "")[len("Bearer "):]
    session_id = body.session_id
    user_message = body.content
    source = body.source
    msg_type = "user_stt" if source in ("webapp_mic", "esphome") or (source or "").startswith("esphome:") else "user_text"
    request_start_ms = time.monotonic()

    log_extra = {"session_id": session_id, "user_id": user_id}

    # 1. Persist the user message + load memory BEFORE we open the SSE stream.
    # Failures here must return HTTP 4xx/5xx synchronously, not as SSE errors,
    # so the client knows nothing was streamed.
    try:
        await memory.ensure_session(session_id, user_id, source)
        await memory.insert_user_message(session_id, user_id, user_message, msg_type)
        history = await memory.load_working_memory(session_id)
        # The just-inserted user message is included in history; strip its
        # trailing copy so the LLM doesn't see the message twice.
        if history and history[-1]["role"] == "user" and history[-1]["content"] == user_message:
            history = history[:-1]
        profile = await memory.load_user_profile(user_id)
    except Exception as exc:
        logger.error("Memory load failed: %s", exc, extra=log_extra)
        raise HTTPException(status_code=503, detail="Memory unavailable") from exc

    anrede = (profile.get("preferences") or {}).get("anrede", "du")

    # Tier 2: long-term memory — best-effort, never blocks (errors return [])
    long_term = await memory.recall_long_term(user_id, user_message)
    # PROJ-121: documents / images / mails only for admin and haushalt (role
    # read fresh from the DB; guests and unrecognised speakers are declined).
    archive_ok = await tools.archive_access(user_id)
    # PROJ-134: the role decides which MCP servers' tools are offered (no lookup without MCP servers)
    role = await tools.user_role(user_id) if mcp_client.manager().enabled else None
    lang = memory.language_code((profile.get("preferences") or {}).get("sprache"))
    ha_tool.request_source.set(source)
    system_prompt = memory.build_system_prompt(
        profile, long_term_memories=long_term, archive_access=archive_ok,
    )

    # 2. Stream generator — runs the HA fast-path first, otherwise the LLM stream.
    async def event_generator():
        path_label = "LLM_ONLY"
        final_text = ""
        status_question = False      # PROJ-162: the fast path saw a status question
        status_only = False
        time_rejected = False        # PROJ-164: the fast path rejected a part with a time reference
        # PROJ-135: filled by stream_chat while the steps run, so a cut-off stream still persists them (EC-5)
        tool_calls_log: list[dict] = []
        usage = {"prompt_tokens": 0, "completion_tokens": 0}
        side: dict = {}
        # PROJ-154: reserves the LLM in the gateway with the first LLM call of this request
        reservation = streaming.Reservation()
        try:
            # PROJ-167 — verbatim and repeat orders: fixed output, no LLM, no tools. Checked before the
            # open-question lookups so an open calendar / lists dialog or a confirmation stays untouched.
            last_said = next((m["content"] for m in reversed(history)
                              if m["role"] == "assistant" and (m["content"] or "").strip()), None)
            fixed = fixed_reply.classify(user_message, last_said, lang,
                                         voice=bool(source and (source == "esphome" or source.startswith("esphome:"))))
            if fixed is not None:
                path_label = "FIXED"
                final_text = fixed.text
                usage = {"prompt_tokens": 0, "completion_tokens": len(fixed.text)}
                logger.info("fixed output", extra={**log_extra, "kind": fixed.kind, "length": len(fixed.text)})
                yield b'data: {"type":"path","path":"FIXED"}\n\n'
                yield f'data: {{"type":"token","content":{json.dumps(fixed.text, ensure_ascii=False)}}}\n\n'.encode("utf-8")
                yield f'data: {{"type":"done","usage":{json.dumps(usage)}}}\n\n'.encode("utf-8")
                yield b"data: [DONE]\n\n"
                return

            # PROJ-87 — calendar requests and replies to an open calendar
            # question must not be captured by the HA fast path.
            open_question = calendar_tools.take_open_question(session_id)
            skip_fast_path = calendar_tools.bypass_fast_path(user_message, open_question)
            # PROJ-106 — lists requests, general day queries and replies to an
            # open lists question are routed past HA_FAST as well.
            lists_open = lists_tools.take_open_question(session_id)
            lists_kind = None if (open_question and not lists_open) else \
                lists_tools.classify(user_message, lists_open)
            skip_fast_path = skip_fast_path or lists_tools.bypass_fast_path(lists_kind)
            # PROJ-150 — a bare "ja" confirms a preview in the LLM path; the stateless fast path
            # would match it to a random command (2026-12-20: "ja" -> switch.turn_off).
            skip_fast_path = skip_fast_path or mcp_guard.is_confirmation(user_message)
            # PROJ-150 — "Leg eine Automation an: um 23 Uhr Bürolicht aus" matched "Bürolicht einschalten"
            # (2026-12-20); requests about automations always go to the LLM.
            if not skip_fast_path and mcp_guard.mentions_automation(user_message):
                logger.info("fast path skipped: automation request", extra=log_extra)
                skip_fast_path = True

            # --- HA Fast-Path ---
            try:
                if skip_fast_path:
                    raise _SkipFastPath()
                async with httpx.AsyncClient(timeout=10.0) as client:
                    decision = await ha_path.decide_path(user_message, client, source)
                    if decision.status_parts:
                        status_question, status_only = True, decision.status_only
                    time_rejected = "time_reference" in (decision.fit_reasons or [])
                    if decision.path == "HA_FAST":
                        created_timers: list[dict] = []

                        async def _on_timer_change(reply) -> None:
                            scheduler.wake()
                            if reply.created:
                                created_timers.append(reply.created)
                            if reply.cancelled_expired:
                                await scheduler.stop_if_nothing_ringing()

                        ha_started_at = int(time.time() * 1000)
                        ha_t0 = time.monotonic()
                        text, ha_results = await ha_path.execute_ha_intents(
                            decision.intents, client,
                            parts=decision.parts,
                            area_targets=decision.area_targets,
                            timer_actions=decision.timer_actions,
                            user_id=user_id,
                            source=source,
                            on_timer_change=_on_timer_change,
                        )
                        # Only commit to HA_FAST once execution succeeded — a
                        # value-bearing intent with no spoken number raises and
                        # we fall through to the LLM (PROJ-83).
                        path_label = "HA_FAST"
                        ha_step = steps.ha_fast_step(decision.parts, decision.intents, ha_results, ha_started_at,
                                                     steps.duration_ms(ha_t0, time.monotonic()),
                                                     area_targets=decision.area_targets)
                        # Signal the routing decision before the first token so
                        # downstream consumers (alice-speech-gateway) can react —
                        # e.g. suppress the personal greeting on the HA_FAST path
                        # (PROJ-83 ZUSATZ). Emitted only for HA_FAST; the LLM
                        # branch below emits its own "path" event.
                        yield b'data: {"type":"path","path":"HA_FAST"}\n\n'
                        # PROJ-85 — hand the WebApp the absolute expiry of any
                        # timer just created so its client can count down.
                        if created_timers:
                            yield (
                                'data: '
                                + json.dumps({"type": "timer", "created": created_timers},
                                             ensure_ascii=False)
                                + "\n\n"
                            ).encode("utf-8")
                        # PROJ-135: the fast path as a step (ignored by speech gateway / eval)
                        yield steps.ha_fast_events(ha_step)
                        # Stream HA result as a single token + done
                        yield f'data: {{"type":"token","content":{json.dumps(text, ensure_ascii=False)}}}\n\n'.encode("utf-8")
                        usage = {"prompt_tokens": 0, "completion_tokens": len(text)}
                        final_text = text
                        tool_calls_log = [{
                            **ha_step,
                            "result_preview": json.dumps(ha_results, ensure_ascii=False)[:300],
                        }]
                        # Every HA_FAST reply (device commands, timers) is a
                        # complete acknowledgement: the Voice PE closes right
                        # after the TTS instead of listening for a follow-up
                        # (same as HA tool calls on the LLM path and PROJ-106
                        # list replies). A new request needs a new wakeword.
                        yield b'data: {"type":"conversation_end"}\n\n'
                        yield f'data: {{"type":"done","usage":{json.dumps(usage)}}}\n\n'.encode("utf-8")
                        yield b"data: [DONE]\n\n"
                        return
            except _SkipFastPath:
                pass
            except Exception as exc:
                logger.warning("HA fast-path errored, falling back to LLM: %s", exc, extra=log_extra)

            # --- LLM streaming ---
            # Counterpart to the HA_FAST "path" event above (PROJ-83 ZUSATZ):
            # the gateway keeps the personal greeting on this path.
            yield b'data: {"type":"path","path":"LLM_ONLY"}\n\n'

            # PROJ-87 — calendar availability + open follow-up question for
            # this turn. Only on the LLM path, so HA_FAST latency is untouched.
            llm_system_prompt = system_prompt
            if status_question:
                # PROJ-162: rule for state questions; pure questions also lose the switching tool
                llm_system_prompt += "\n\n" + memory.status_question_rule(
                    (profile.get("preferences") or {}).get("sprache"))
            if time_rejected:
                # PROJ-164: no timed device commands yet (PROJ-105)
                llm_system_prompt += "\n\n" + memory.time_reference_rule(
                    (profile.get("preferences") or {}).get("sprache"))
            calendar_turn = None
            if calendar_tools.CALENDAR_URL:
                try:
                    turn_no = await memory.count_user_messages(session_id)
                    async with httpx.AsyncClient() as cal_client:
                        calendar_turn = await calendar_tools.start_turn(
                            cal_client, raw_token, session_id, turn_no, source,
                        )
                    calendar_turn.lang = (profile.get("preferences") or {}).get("sprache") or "de"
                    if calendar_turn.enabled:
                        calendar_turn.force_tool = calendar_tools.force_decision(
                            user_message, open_question, archive_access=archive_ok)
                    if calendar_turn.prompt_lines:
                        llm_system_prompt = system_prompt + "\n" + "\n".join(calendar_turn.prompt_lines)
                except Exception as exc:
                    logger.warning("Calendar turn setup failed: %s", exc, extra=log_extra)

            # PROJ-106 — lists availability + open follow-up question, and the
            # calendar / lists / combined routing decided above.
            lists_turn = None
            if lists_tools.LISTS_URL:
                try:
                    turn_no = await memory.count_user_messages(session_id)
                    async with httpx.AsyncClient() as lists_client:
                        lists_turn = await lists_tools.start_turn(
                            lists_client, raw_token, session_id, turn_no, source,
                        )
                    lists_turn.lang = (profile.get("preferences") or {}).get("sprache") or "de"
                    lists_tools.prepare(lists_turn, user_message, lists_kind, lists_open)
                    if lists_turn.prompt_lines:
                        llm_system_prompt += "\n" + "\n".join(lists_turn.prompt_lines)
                except Exception as exc:
                    logger.warning("Lists turn setup failed: %s", exc, extra=log_extra)
                    lists_turn = None
            if lists_kind in ("lists", "lists_soft", "agenda") and calendar_turn is not None:
                calendar_turn.force_tool = None
            lists_usable = lists_turn is not None and lists_turn.enabled
            if lists_kind == "agenda" and not lists_usable and calendar_turn is not None \
                    and calendar_turn.enabled:
                # Without lists access a day query is answered from the calendar alone.
                calendar_turn.force_tool = ["calendar_list_events"]
            elif lists_kind in ("lists", "agenda") and not lists_usable:
                # No lists access (role / service down) and nothing else to answer
                # with: decline from the template, never via a free LLM answer.
                reason = (lists_turn.reason if lists_turn is not None else None) or "lists_unavailable"
                reply_lang = (profile.get("preferences") or {}).get("sprache") or "de"
                text = lists_replies.compose(
                    {"error": "forbidden" if reason == "forbidden" else "lists_unavailable"},
                    reply_lang, calendar_tools.channel_for(source),
                )
                final_text = text
                yield f'data: {{"type":"token","content":{json.dumps(text, ensure_ascii=False)}}}\n\n'.encode("utf-8")
                yield b'data: {"type":"conversation_end"}\n\n'
                yield f'data: {{"type":"done","usage":{json.dumps(usage)}}}\n\n'.encode("utf-8")
                yield b"data: [DONE]\n\n"
                return

            async with contextlib.aclosing(liveness.with_heartbeat(streaming.stream_chat(
                user_message=user_message,
                history=history,
                system_prompt=llm_system_prompt,
                user_id=user_id,
                anrede=anrede,
                calendar=calendar_turn,
                lists=lists_turn,
                archive_access=archive_ok,
                role=role,
                lang=lang,
                reservation=reservation,
                session_id=session_id,
                tool_log=tool_calls_log,
                exclude_tools=frozenset({"home_assistant"}) if status_only else frozenset(),
                # PROJ-132: no URLs in spoken answers (Voice PE)
                strip_links=bool(source and (source == "esphome" or source.startswith("esphome:"))),
            ))) as stream_steps:
                async for step in stream_steps:
                    # Detect client disconnect — stop iterating gracefully.
                    if await request.is_disconnected():
                        logger.info("Client disconnected mid-stream", extra=log_extra)
                        break
                    if step is None:
                        # PROJ-156: sign of life (SSE comment, ignored by all readers)
                        yield liveness.HEARTBEAT_LINE
                        continue
                    sse_bytes, side_effect = step
                    yield sse_bytes
                    if side_effect:
                        side = side_effect
            final_text = side.get("final_text", "")
            tool_calls_log = side.get("tool_calls") or tool_calls_log
            usage = side.get("usage", usage)

        except asyncio.CancelledError:
            logger.info("Stream cancelled", extra=log_extra)
            raise
        except Exception as exc:
            logger.error("Stream error: %s", exc, extra=log_extra)
            err_msg = json.dumps({"type": "error", "message": "Interner Fehler beim Streaming."}, ensure_ascii=False)
            yield f"data: {err_msg}\n\n".encode("utf-8")
            yield b"data: [DONE]\n\n"
            final_text = final_text or "Es ist ein Fehler aufgetreten."
        finally:
            # PROJ-154: the answer is complete (or failed / was stopped): hand the LLM back to the background
            # services. Independent task, like the persistence below, so a cancelled stream still releases.
            release_task = asyncio.ensure_future(reservation.release())
            _release_tasks.add(release_task)
            release_task.add_done_callback(_release_tasks.discard)
            # 3. Persist response + record metrics — even if the client already
            # disconnected. A client that closes the connection right after
            # [DONE] (e.g. alice-speech-gateway) can race uvicorn's disconnect
            # detection against this finally block and get this task
            # cancelled mid-await; asyncio.shield() runs the work as an
            # independent task so it completes even if *this* task is
            # cancelled (PROJ-83 — found via missing chat_latency_seconds).
            try:
                await asyncio.shield(_persist_and_record_metrics(
                    path_label=path_label,
                    request_start_ms=request_start_ms,
                    session_id=session_id,
                    user_id=user_id,
                    user_message=user_message,
                    final_text=final_text,
                    tool_calls_log=tool_calls_log,
                    usage=usage,
                    side=side,
                    log_extra=log_extra,
                ))
            except asyncio.CancelledError:
                # Only the outer stream task was cancelled; the shielded
                # persist/metrics work above already ran to completion.
                pass

    headers = {
        "Cache-Control": "no-cache",
        "X-Accel-Buffering": "no",  # nginx: don't buffer SSE
        "Connection": "keep-alive",
    }
    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers=headers,
    )


# ---------------------------------------------------------------------------
# /stream/timers — PROJ-85
# Mounted under /stream/* (nginx allows GET + POST there) so no nginx change is
# needed. The WebApp reads its role-scoped active timers; the speech gateway
# polls for a pending expiry announcement; an admin reads/writes the per-role
# timer config and the default role.
# ---------------------------------------------------------------------------
def _iso(dt) -> str | None:
    return dt.isoformat() if dt is not None else None


@app.get("/stream/timers")
async def list_timers(jwt_payload: dict = Depends(verify_jwt)):
    """Timers visible to the caller (their role scope): the active ones, plus
    those that expired within the catch-up window and that nobody actively
    acknowledged (status "expired") — the WebApp alarm shows those as a
    catch-up toast and drops a toast whose timer is no longer listed."""
    role = await _timers.resolve_role(memory.pool(), jwt_payload.get("user_id"))
    rows = await _timers.list_active(memory.pool(), role)
    expired = await _timers.list_recent_expired(
        memory.pool(), role, TIMER_CATCH_UP_WINDOW_SECONDS
    )
    now = _timers.now_local()
    return {
        "role": role,
        "timers": [
            {
                "id": str(r["id"]),
                "name": r["name"],
                "status": r["status"],
                "expires_at": _iso(r["expires_at"]),
                "remaining_seconds": _timers.secs_left(r, now),
            }
            for r in rows
        ] + [
            {
                "id": str(r["id"]),
                "name": r["name"],
                "status": "expired",
                "expires_at": _iso(r["expires_at"]),
                "remaining_seconds": 0,
            }
            for r in expired
        ],
    }


# Matches the WebApp's catch-up window (spec "Nachhol-Fenster", 15 min).
TIMER_CATCH_UP_WINDOW_SECONDS = 15 * 60


class TimerAcknowledge(BaseModel):
    ids: list[uuid.UUID] = Field(min_length=1, max_length=50)


@app.post("/stream/timers/acknowledge")
async def acknowledge_timers(body: TimerAcknowledge, jwt_payload: dict = Depends(verify_jwt)):
    """WebApp: the user closed the expiry toast. Acknowledges the timers in the
    caller's role scope (idempotent) and stops the melody on all Voice PE —
    unless another expired, unacknowledged timer (e.g. of another role) still
    rings, so one role's click cannot silence an alarm nobody else noticed."""
    role = await _timers.resolve_role(memory.pool(), jwt_payload.get("user_id"))
    count = await scheduler.acknowledge_webapp(role, [str(i) for i in body.ids])
    return {"acknowledged": count}


@app.get("/stream/timers/pending")
async def pending_timer(channel: str | None = None, jwt_payload: dict = Depends(verify_jwt)):
    """Speech-gateway poll at the start of every turn on any Voice PE.

    Refinement 2026-10-15 — the acknowledgement is house-wide and
    role-independent: if an alarm rings, the melody stops on ALL speakers;
    every expired, unacknowledged timer (any device, any role) is claimed
    atomically and returned as one German announcement for the addressed
    device only. `channel` (the addressed device) is only logged.

    Response: {"announcement": str | null, "alarm_acknowledged": bool}.
    `alarm_acknowledged` is true when this turn ended an alarm — also for the
    device that lost the race against a second device addressed at the same
    moment (no text, but the utterance is a pure acknowledgement and must not
    go through the chat pipeline).

    alice-agent cannot see HA's assist_satellite state — "Hey Jarvis"
    bypasses HA's Assist pipeline (PROJ-42) — so the gateway is the only place
    that knows a new turn just started. The melody is only stopped while an
    alarm is active, so a normal turn never touches the other speakers.

    Mutates state, hence only for the speech gateway, whose service token
    carries iss="alice-speech-gateway" (PROJ-85 QA BUG-7).
    """
    if jwt_payload.get("iss") != "alice-speech-gateway":
        raise HTTPException(status_code=403, detail="Nur für das Sprach-Gateway")
    return await scheduler.acknowledge_by_voice(channel)


# PROJ-121: household role model; legacy 'user' / 'child' are rejected.
ROLES = ("admin", "haushalt", "guest")


class TimerRoleConfig(BaseModel):
    role: str
    can_use_timers: bool
    timer_max_active: int = Field(ge=0, le=1000)
    timer_max_duration_seconds: int = Field(ge=0, le=7 * 24 * 3600)

    @field_validator("role")
    @classmethod
    def _role_ok(cls, v: str) -> str:
        if v not in ROLES:
            raise ValueError("role muss admin, haushalt oder guest sein")
        return v


class TimerConfigUpdate(BaseModel):
    default_role: str | None = None
    roles: list[TimerRoleConfig] | None = None

    @field_validator("default_role")
    @classmethod
    def _default_ok(cls, v: str | None) -> str | None:
        if v is not None and v not in ROLES:
            raise ValueError("default_role muss admin, haushalt oder guest sein")
        return v


@app.get("/stream/timers/config")
async def get_timer_config(jwt_payload: dict = Depends(_require_admin)):
    rows = await memory.pool().fetch(
        "SELECT role, assistant_permissions FROM alice.role_templates ORDER BY role"
    )
    roles = []
    for r in rows:
        ap = r["assistant_permissions"]
        if isinstance(ap, str):
            ap = json.loads(ap)
        roles.append({
            "role": r["role"],
            "can_use_timers": bool(ap.get("can_use_timers", True)),
            "timer_max_active": int(ap.get("timer_max_active", 0) or 0),
            "timer_max_duration_seconds": int(ap.get("timer_max_duration_seconds", 0) or 0),
        })
    default_role = await _timers.default_role(memory.pool())
    return {"default_role": default_role, "roles": roles}


@app.post("/stream/timers/config")
async def update_timer_config(
    body: TimerConfigUpdate, jwt_payload: dict = Depends(_require_admin)
):
    """Persist per-role timer limits and/or the default role. Takes effect on
    newly set timers without a restart; running timers keep their stored role."""
    pool = memory.pool()
    async with pool.acquire() as conn:
        async with conn.transaction():
            if body.default_role is not None:
                await conn.execute(
                    "INSERT INTO alice.system_settings (key, value, description) "
                    "VALUES ('timer_default_role', $1::jsonb, "
                    "'Owner role assigned to a Voice-PE timer when the speaker was not identified.') "
                    "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = NOW()",
                    json.dumps(body.default_role),
                )
            for rc in body.roles or []:
                await conn.execute(
                    "UPDATE alice.role_templates "
                    "SET assistant_permissions = assistant_permissions || $2::jsonb "
                    "WHERE role = $1",
                    rc.role,
                    json.dumps({
                        "can_use_timers": rc.can_use_timers,
                        "timer_max_active": rc.timer_max_active,
                        "timer_max_duration_seconds": rc.timer_max_duration_seconds,
                    }),
                )
                # Keep the per-user flag in step so the handler's fast check
                # (and any future per-user override UI) stays consistent.
                await conn.execute(
                    "UPDATE alice.permissions_assistant pa "
                    "SET can_use_timers = $2, updated_at = NOW() "
                    "FROM alice.users u "
                    "WHERE pa.user_id = u.id AND u.role = $1",
                    rc.role, rc.can_use_timers,
                )
    return await get_timer_config(jwt_payload)
