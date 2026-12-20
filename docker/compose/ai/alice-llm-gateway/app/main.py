"""alice-llm-gateway — priority gateway in front of llama-3090 (PROJ-111).

Endpoints:
  POST /v1/chat/completions  queued for the single llama-3090 slot (interactive first)
  GET  /v1/models            forwarded directly (router metadata, no GPU slot); like
                             llama.cpp it needs no key (n8n health checks call it without one)
  GET  /health               gateway liveness + upstream reachability
  GET  /metrics              Prometheus

Every other path is 404 — the gateway is not an open proxy onto llama.cpp.
Request and response bodies are passed through unchanged (streamed, no
buffering), so token streaming, reasoning tokens and tool calls behave exactly
as with a direct call. The caller's own key is swapped for the llama-3090 key.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from contextlib import asynccontextmanager, suppress

import httpx
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from starlette.applications import Starlette
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from . import config, metrics
from .scheduler import BACKGROUND, TIERS, Reservation, SlotScheduler

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("alice-llm-gateway")

# Caller recorded for keyless requests to a public route.
_ANONYMOUS = config.Client(name="anonymous", tier=BACKGROUND, key="")

# (method, path) -> needs the GPU slot. Routes that skip the slot are also
# public, matching llama.cpp's key-exempt endpoints (/v1/models).
PROXY_ROUTES = {
    ("POST", "/v1/chat/completions"): True,
    ("GET", "/v1/models"): False,
}

# Hop-by-hop / rewritten headers that must not be copied across the proxy.
_DROP_REQUEST_HEADERS = {
    b"host", b"authorization", b"content-length", b"connection", b"keep-alive",
    b"transfer-encoding", b"te", b"trailer", b"upgrade", b"proxy-authorization",
    b"proxy-connection",
}
_DROP_RESPONSE_HEADERS = {
    b"connection", b"keep-alive", b"transfer-encoding", b"te", b"trailer", b"upgrade",
    b"proxy-connection",
}


RESERVATION_HEADER = b"x-alice-reservation"
_RESERVATION_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
PREEMPTED_CODE = "preempted_by_chat"


class _State:
    clients: list[config.Client]
    upstream_key: str
    http: httpx.AsyncClient
    scheduler: SlotScheduler


state = _State()


class BodyTooLarge(Exception):
    pass


class ClientGone(Exception):
    pass


# ---------------------------------------------------------------------------
# ASGI helpers
# ---------------------------------------------------------------------------
def _bearer(scope) -> str | None:
    for name, value in scope["headers"]:
        if name == b"authorization":
            scheme, _, token = value.decode("latin-1").partition(" ")
            if scheme.lower() == "bearer" and token.strip():
                return token.strip()
            return None
    return None


async def _send_json(send, status: int, message: str, err_type: str) -> None:
    # OpenAI-style error body, same shape llama.cpp returns.
    body = json.dumps({"error": {"code": status, "message": message, "type": err_type}}).encode()
    await send({
        "type": "http.response.start",
        "status": status,
        "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())],
    })
    await send({"type": "http.response.body", "body": body, "more_body": False})


async def _read_body(receive) -> bytes:
    chunks: list[bytes] = []
    size = 0
    while True:
        message = await receive()
        if message["type"] == "http.disconnect":
            raise ClientGone
        chunk = message.get("body", b"")
        size += len(chunk)
        if size > config.MAX_BODY_BYTES:
            raise BodyTooLarge
        chunks.append(chunk)
        if not message.get("more_body", False):
            return b"".join(chunks)


async def _wait_disconnect(receive) -> None:
    """Resolves once the caller has gone (body is already fully read)."""
    while True:
        message = await receive()
        if message["type"] == "http.disconnect":
            return


# ---------------------------------------------------------------------------
# Proxy
# ---------------------------------------------------------------------------
async def _forward(scope, send, body: bytes) -> tuple[str, int | None]:
    """Forward to llama-3090 and stream the answer back. Returns (outcome, status)."""
    headers = [(k, v) for k, v in scope["headers"] if k.lower() not in _DROP_REQUEST_HEADERS]
    headers.append((b"authorization", f"Bearer {state.upstream_key}".encode()))
    url = config.UPSTREAM_URL + scope["path"]
    if scope.get("query_string"):
        url += "?" + scope["query_string"].decode("latin-1")
    request = state.http.build_request(scope["method"], url, headers=headers, content=body)

    try:
        response = await state.http.send(request, stream=True)
    except httpx.TimeoutException:
        await _send_json(send, 504, "LLM upstream timed out", "upstream_timeout")
        return "timeout", 504
    except httpx.HTTPError as exc:
        logger.warning("upstream unreachable: %s", exc)
        await _send_json(send, 502, "LLM upstream unreachable", "upstream_unavailable")
        return "error", 502

    try:
        await send({
            "type": "http.response.start",
            "status": response.status_code,
            "headers": [
                (k, v) for k, v in response.headers.raw if k.lower() not in _DROP_RESPONSE_HEADERS
            ],
        })
        async for chunk in response.aiter_raw():
            await send({"type": "http.response.body", "body": chunk, "more_body": True})
        await send({"type": "http.response.body", "body": b"", "more_body": False})
    except httpx.TimeoutException:
        # Headers are out — leave the response incomplete so the caller sees a
        # broken stream instead of a silently truncated "successful" one.
        return "timeout", response.status_code
    except httpx.HTTPError as exc:
        logger.warning("upstream stream broke: %s", exc)
        return "error", response.status_code
    finally:
        await response.aclose()
    return ("ok" if response.status_code < 400 else "error"), response.status_code


async def _send_preempted(send, streamed: bool, headers_sent: bool) -> None:
    """Tell a background caller its request was aborted for a chat reservation (PROJ-154).
    Before the response started: a JSON error of its own type. Mid-stream: an SSE error
    frame, and the response is left unterminated so a truncated answer is never taken
    for a complete one."""
    message = "Request aborted: the LLM is reserved for a chat request"
    if not headers_sent:
        body = json.dumps({"error": {"code": PREEMPTED_CODE, "message": message, "type": "preempted"}}).encode()
        await send({
            "type": "http.response.start",
            "status": 503,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode()),
                (b"x-alice-preempted", b"1"),
            ],
        })
        await send({"type": "http.response.body", "body": body, "more_body": False})
    elif streamed:
        frame = json.dumps({"error": {"code": PREEMPTED_CODE, "message": message, "type": "preempted"}})
        await send({"type": "http.response.body", "body": f"data: {frame}\n\n".encode(), "more_body": True})


def _reservation_id(scope) -> str | None:
    for name, value in scope["headers"]:
        if name == RESERVATION_HEADER:
            rid = value.decode("latin-1").strip()
            return rid if _RESERVATION_ID.match(rid) else None
    return None


def _log_reservation_end(res: Reservation, end: str) -> None:
    metrics.RESERVATIONS_TOTAL.labels(end).inc()
    metrics.RESERVATION_SECONDS.observe(res.duration)
    logger.info(json.dumps({
        "event": "llm_reservation_end",
        "caller": res.owner,
        "reservation": res.rid,
        "duration_ms": round(res.duration * 1000),
        "llm_calls": res.calls,
        "end": end,
    }))


async def end_reservation(request):
    """DELETE /v1/reservations/{id} — only callers with the `reserve` right (alice-agent)."""
    token = _bearer(request.scope)
    client = config.find_client(state.clients, token) if token else None
    if client is None:
        metrics.REJECTED_TOTAL.labels("unauthorized").inc()
        return JSONResponse({"error": {"code": 401, "message": "Invalid API Key", "type": "authentication_error"}}, 401)
    if not client.reserve:
        metrics.REJECTED_TOTAL.labels("reserve_denied").inc()
        logger.warning(json.dumps({"event": "llm_request_rejected", "reason": "reserve_denied", "caller": client.name}))
        return JSONResponse({"error": {"code": 403, "message": "Not allowed to reserve", "type": "permission_error"}}, 403)
    rid = request.path_params["rid"]
    if not _RESERVATION_ID.match(rid):
        return JSONResponse({"error": {"code": 400, "message": "Invalid reservation id", "type": "invalid_request_error"}}, 400)
    res = state.scheduler.end(rid)
    if res is not None:
        _log_reservation_end(res, "reported")
    return JSONResponse({"ended": res is not None})


async def reservation_status(request):
    """GET /v1/reservations/{id} (PROJ-156) — whether the call of this reservation waits for the LLM or has been
    handed to it. Only callers with the `reserve` right; carries no information about other requests' owners."""
    token = _bearer(request.scope)
    client = config.find_client(state.clients, token) if token else None
    if client is None:
        metrics.REJECTED_TOTAL.labels("unauthorized").inc()
        return JSONResponse({"error": {"code": 401, "message": "Invalid API Key", "type": "authentication_error"}}, 401)
    if not client.reserve:
        metrics.REJECTED_TOTAL.labels("reserve_denied").inc()
        return JSONResponse({"error": {"code": 403, "message": "Not allowed to reserve", "type": "permission_error"}}, 403)
    rid = request.path_params["rid"]
    if not _RESERVATION_ID.match(rid):
        return JSONResponse({"error": {"code": 400, "message": "Invalid reservation id", "type": "invalid_request_error"}}, 400)
    return JSONResponse(state.scheduler.status(rid))


async def proxy(scope, receive, send, uses_slot: bool) -> None:
    path = scope["path"]
    token = _bearer(scope)
    client = config.find_client(state.clients, token) if token else None
    if client is None and not uses_slot:
        client = _ANONYMOUS
    if client is None:
        metrics.REJECTED_TOTAL.labels("unauthorized").inc()
        logger.warning(json.dumps({"event": "llm_request_rejected", "reason": "unauthorized", "path": path}))
        await _send_json(send, 401, "Invalid API Key", "authentication_error")
        return

    try:
        body = await _read_body(receive)
    except ClientGone:
        return
    except BodyTooLarge:
        metrics.REJECTED_TOTAL.labels("too_large").inc()
        await _send_json(send, 413, "Request body too large", "invalid_request_error")
        return

    tier = client.tier
    preempt: asyncio.Event | None = asyncio.Event() if (uses_slot and tier == BACKGROUND) else None
    rid = _reservation_id(scope) if uses_slot else None
    slot_rid = None  # PROJ-156: reservation shown in the status of the call
    if rid is not None:
        if client.reserve:
            slot_rid = rid
        if not client.reserve:
            # Only the key of alice-agent may reserve; for everybody else the header is void.
            metrics.REJECTED_TOTAL.labels("reserve_denied").inc()
            logger.warning(json.dumps({"event": "llm_request_rejected", "reason": "reserve_denied", "caller": client.name}))
        else:
            _, is_new, preempted = state.scheduler.reserve(rid, client.name)
            if is_new:
                logger.info(json.dumps({"event": "llm_reservation_start", "caller": client.name,
                                        "reservation": rid, "preempted_running": preempted}))
    t_enqueue = time.monotonic()
    wait_s = 0.0
    upstream_s = 0.0
    status: int | None = None
    outcome = "error"  # overwritten on every regular path
    holds_slot = False
    disconnected = asyncio.create_task(_wait_disconnect(receive))
    try:
        if uses_slot:
            acquire = asyncio.create_task(state.scheduler.acquire(tier, preempt, slot_rid))
            done, _ = await asyncio.wait({acquire, disconnected}, return_when=asyncio.FIRST_COMPLETED)
            if acquire not in done:
                acquire.cancel()
                try:
                    await acquire
                except asyncio.CancelledError:
                    pass  # removed from the queue, never forwarded
                else:
                    state.scheduler.release()  # granted in the same tick — hand it on
                outcome = "client_abort"
                wait_s = time.monotonic() - t_enqueue
                return
            holds_slot = True
            wait_s = time.monotonic() - t_enqueue

        t_start = time.monotonic()
        progress = {"started": False, "stream": False}

        async def tracking_send(message):
            if message["type"] == "http.response.start":
                progress["started"] = True
                progress["stream"] = any(
                    k.lower() == b"content-type" and v.startswith(b"text/event-stream") for k, v in message["headers"]
                )
            await send(message)

        forward = asyncio.create_task(_forward(scope, tracking_send, body))
        watch = {forward, disconnected}
        if preempt is not None:
            preempted_wait = asyncio.create_task(preempt.wait())
            watch.add(preempted_wait)
        done, _ = await asyncio.wait(watch, return_when=asyncio.FIRST_COMPLETED)
        if preempt is not None:
            preempted_wait.cancel()
        if forward in done:
            # finished first (EC-7): the caller gets the complete answer, never a cut one
            outcome, status = forward.result()
        else:
            forward.cancel()  # closes the upstream connection -> llama stops generating
            with suppress(asyncio.CancelledError):
                await forward
            if disconnected in done:
                outcome = "client_abort"
            else:
                outcome = "preempted"
                await _send_preempted(send, progress["stream"], progress["started"])
        upstream_s = time.monotonic() - t_start
    finally:
        if holds_slot:
            state.scheduler.release()
        disconnected.cancel()
        if outcome == "preempted":
            metrics.PREEMPTED_TOTAL.labels(client.name).inc()
        if uses_slot:
            metrics.QUEUE_WAIT_SECONDS.labels(tier).observe(wait_s)
            metrics.UPSTREAM_SECONDS.labels(tier).observe(upstream_s)
            metrics.REQUESTS_TOTAL.labels(tier, outcome).inc()
        logger.info(json.dumps({
            "event": "llm_request",
            "caller": client.name,
            "tier": tier,
            "path": path,
            "queued": uses_slot,
            "wait_ms": round(wait_s * 1000),
            "upstream_ms": round(upstream_s * 1000),
            "outcome": outcome,
            "status": status,
        }))


# ---------------------------------------------------------------------------
# Plain routes + lifespan
# ---------------------------------------------------------------------------
async def health(request):
    upstream_ok = False
    try:
        r = await state.http.get(f"{config.UPSTREAM_URL}/health", timeout=2.0)
        upstream_ok = r.status_code == 200
    except httpx.HTTPError:
        pass
    return JSONResponse({
        "status": "ok",
        "upstream": upstream_ok,
        "slot_busy": state.scheduler.busy,
        "reserved": state.scheduler.reserved,
        "queue": {t: state.scheduler.queue_length(t) for t in TIERS},
    })


async def get_metrics(request):
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@asynccontextmanager
async def lifespan(_app):
    state.clients = config.parse_clients(config.read_secret(config.CLIENTS_FILE))
    state.upstream_key = config.read_secret(config.UPSTREAM_KEY_FILE)
    state.scheduler = SlotScheduler(
        config.RESERVATION_MAX_SECONDS, on_expire=lambda res: _log_reservation_end(res, "timeout"),
    )
    state.http = httpx.AsyncClient(timeout=httpx.Timeout(
        connect=config.UPSTREAM_CONNECT_TIMEOUT,
        read=config.UPSTREAM_READ_TIMEOUT,
        write=60.0,
        pool=None,
    ))
    for tier in TIERS:
        metrics.QUEUE_LENGTH.labels(tier).set_function(lambda t=tier: state.scheduler.queue_length(t))
    metrics.RESERVATION_ACTIVE.set_function(lambda: len(state.scheduler._reservations))
    metrics.SLOT_BUSY.set_function(lambda: 1 if state.scheduler.busy else 0)
    logger.info(
        "gateway ready: upstream=%s callers=%s",
        config.UPSTREAM_URL,
        ", ".join(f"{c.name}({c.tier})" for c in state.clients),
    )
    try:
        yield
    finally:
        state.scheduler.close()
        await state.http.aclose()


_routes = Starlette(
    routes=[
        Route("/health", health),
        Route("/metrics", get_metrics),
        Route("/v1/reservations/{rid}", end_reservation, methods=["DELETE"]),
        Route("/v1/reservations/{rid}", reservation_status, methods=["GET"]),
    ],
    lifespan=lifespan,
)


async def app(scope, receive, send):
    if scope["type"] == "http":
        uses_slot = PROXY_ROUTES.get((scope["method"], scope["path"]))
        if uses_slot is not None:
            await proxy(scope, receive, send, uses_slot)
            return
    await _routes(scope, receive, send)
