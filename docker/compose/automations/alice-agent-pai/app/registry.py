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


def check_enums(spec: dict, args: dict) -> dict | None:
    """The model may only use the allowed values of enum parameters (e.g. range of calendar_list_events)."""
    for key, prop in (spec["parameters"].get("properties") or {}).items():
        allowed = prop.get("enum")
        if allowed and key in args and args[key] not in allowed:
            return _error("invalid_parameter", f"{key}: erlaubt sind {', '.join(map(str, allowed))}.")
    return None


async def call_http_tool(spec: dict, args: dict, s: Settings, client: httpx.AsyncClient) -> dict:
    invalid = check_enums(spec, args)
    if invalid:
        return invalid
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


async def timed(trace: Trace, name: str, args: dict, coro, max_chars: int = 12000) -> dict:
    t0 = time.monotonic()
    result = limit_result(await coro, max_chars)
    trace.tool(name, args, result, (time.monotonic() - t0) * 1000)
    return result


def limit_result(result, max_chars: int):
    """A tool result that is too large would exceed the context window of the LLM and abort the request (AK-26).
    It is cut and marked; the marker tells the model not to claim completeness."""
    text = json.dumps(result, ensure_ascii=False, default=str)
    if len(text) <= max_chars:
        return result
    return {"truncated": True, "total_chars": len(text), "shown_chars": max_chars,
            "message": ("Das Ergebnis war zu groß und wurde gekürzt: nur der Anfang ist sichtbar (excerpt). "
                        "Behaupte nicht, vollständig zu sein, sondern sage, dass die Auswertung unvollständig ist, "
                        "oder schränke die Abfrage ein (Zeitraum, Filter, limit, mode=summary)."),
            "excerpt": text[:max_chars]}
