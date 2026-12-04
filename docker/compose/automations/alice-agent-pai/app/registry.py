"""Tools from the registry file tools.json: a new HTTP tool is a new entry, no code (AK-11).

request "user":     POST <service>/internal/tools/<remote>  {"user_id": <tool user>, "arguments": {...}}   (PROJ-128/132)
request "calendar": POST <service>/internal/tools/<remote>  {"args": {...}}  with Bearer token of the user  (alice-calendar)
"""
from __future__ import annotations

import json
import os
import time

import httpx

from .config import Settings
from .trace import Trace

REGISTRY_PATH = os.path.join(os.path.dirname(__file__), "tools.json")


def load_registry(path: str = REGISTRY_PATH) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _error(code: str, message: str) -> dict:
    return {"error": code, "message": message}


async def call_http_tool(spec: dict, args: dict, s: Settings, client: httpx.AsyncClient) -> dict:
    base = s.services.get(spec["service"])
    if not base:
        return _error("tool_unavailable", f"Dienst {spec['service']} ist nicht konfiguriert.")
    url = f"{base}/internal/tools/{spec['remote']}"
    headers, body = {}, {"user_id": s.tool_user_id, "arguments": args}
    if spec["request"] == "calendar":
        headers = {"Authorization": f"Bearer {s.calendar_token}"}
        body = {"args": args, "channel": "chat"}
    try:
        r = await client.post(url, json=body, headers=headers, timeout=s.tool_timeout)
    except httpx.HTTPError as exc:
        return _error("tool_unavailable", f"Der Dienst ist nicht erreichbar ({exc.__class__.__name__}).")
    if r.status_code >= 400:
        return _error("tool_unavailable", f"Der Dienst antwortete mit HTTP {r.status_code}.")
    try:
        result = r.json()
    except ValueError:
        return _error("tool_unavailable", "Der Dienst lieferte kein JSON.")
    return result if isinstance(result, dict) else {"result": result}


async def timed(trace: Trace, name: str, args: dict, coro) -> dict:
    t0 = time.monotonic()
    result = await coro
    trace.tool(name, args, result, (time.monotonic() - t0) * 1000)
    return result
