"""
PROJ-135: language-neutral data of one agent step (a tool call) for the WebApp.

The stream and the database carry keys + parameters instead of finished sentences; the WebApp renders them from
its i18n layer, so every text follows the language setting of the user, also after a reload. The legacy German
texts (`status`, `summary`) stay in the events for old consumers (speech gateway, eval).

Arguments are sanitised BEFORE they leave the process (stream and database): credentials are replaced by a fixed
placeholder, long values are cut.
"""
from __future__ import annotations

import os
import re
from typing import Any

HIDDEN = "[hidden]"
VALUE_MAX_LEN = 200
STEP_VERSION = 2
_MAX_DEPTH = 3
_MAX_ITEMS = 20

_SECRET_FIELD = re.compile(
    r"token|password|passwort|secret|api_?key|authorization|credential", re.IGNORECASE)
_SECRET_ENV_NAME = re.compile(r"TOKEN|SECRET|PASSWORD|PASSWD|API_?KEY|CREDENTIAL|PRIVATE", re.IGNORECASE)
# A JWT's header and payload are base64url JSON, so both start with "eyJ" ({"). A looser
# pattern hid ordinary dotted names such as "light.turn_on" or "mail.example.com".
_JWT = re.compile(r"^eyJ[A-Za-z0-9_-]{5,}\.eyJ[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]*$")
_MIN_SECRET_LEN = 8


def _secret_values() -> set[str]:
    """Values of the credential environment variables of the agent (read per call: cheap and never stale)."""
    return {v for k, v in os.environ.items() if _SECRET_ENV_NAME.search(k) and len(v.strip()) >= _MIN_SECRET_LEN}


def _looks_secret(value: str, secrets: set[str]) -> bool:
    v = value.strip()
    if v.startswith("Bearer ") or _JWT.match(v):
        return True
    return any(s in v for s in secrets)


def _cut(text: str) -> str:
    return text if len(text) <= VALUE_MAX_LEN else text[:VALUE_MAX_LEN] + "…"


def _clean(value: Any, secrets: set[str], depth: int) -> Any:
    if isinstance(value, str):
        return HIDDEN if _looks_secret(value, secrets) else _cut(value)
    if isinstance(value, (bool, int, float)) or value is None:
        return value
    if depth >= _MAX_DEPTH:
        return _cut(str(value))
    if isinstance(value, dict):
        return {str(k): HIDDEN if _SECRET_FIELD.search(str(k)) else _clean(v, secrets, depth + 1)
                for k, v in list(value.items())[:_MAX_ITEMS]}
    if isinstance(value, (list, tuple)):
        return [_clean(v, secrets, depth + 1) for v in list(value)[:_MAX_ITEMS]]
    return _cut(str(value))


def sanitize_args(args: Any) -> dict:
    """Arguments of a tool call as shown and stored (AK-7 to AK-9)."""
    if not isinstance(args, dict):
        return {}
    return _clean(args, _secret_values(), 0)


_BEARER = re.compile(r"Bearer\s+[\w.~+/=-]+")
_JWT_IN_TEXT = re.compile(r"eyJ[A-Za-z0-9_-]{5,}\.eyJ[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]*")
_SECRET_PAIR = re.compile(
    r"""(["']?[\w-]*(?:token|password|passwort|secret|api_?key|authorization|credential)[\w-]*["']?\s*[:=]\s*)"""
    r"""(?:"[^"]*"?|'[^']*'?|[^\s,;}&]+)""", re.IGNORECASE)


def sanitize_text(text: Any) -> str:
    """Free text (status/summary/query/raw arguments): credential values replaced, then cut."""
    t = text if isinstance(text, str) else str(text)
    t = _BEARER.sub(HIDDEN, t)
    t = _JWT_IN_TEXT.sub(HIDDEN, t)
    t = _SECRET_PAIR.sub(lambda m: m.group(1) + '"' + HIDDEN + '"', t)
    for sv in _secret_values():
        t = t.replace(sv, HIDDEN)
    return _cut(t)


def sanitize_params(params: Any) -> Any:
    """Parameters of a status/summary/error key: every string value cleaned like free text."""
    if isinstance(params, dict):
        return {k: sanitize_params(v) for k, v in params.items()}
    if isinstance(params, (list, tuple)):
        return [sanitize_params(v) for v in params]
    return sanitize_text(params) if isinstance(params, str) else params


def sanitize_raw(raw: Any) -> str:
    """Arguments that are not valid JSON: raw text, cut and cleaned (EC-3)."""
    return sanitize_text(raw)


# ---------------------------------------------------------------------------
# Status text → key + parameters (mirrors streaming._build_tool_status)
# ---------------------------------------------------------------------------
def _p(value: Any) -> str:
    return sanitize_text("" if value is None else str(value).strip())


def status_ref(tool: str, args: dict) -> tuple[str, dict]:
    """(key, params): the WebApp looks up `chat.step.status.<key>`; unknown keys fall back to the German text."""
    q = _p(args.get("query"))
    if tool in ("search_documents", "search_emails", "wiki_search", "recall"):
        return (tool if q else f"{tool}_empty"), ({"query": q} if q else {})
    if tool == "get_source_details":
        sid = _p(args.get("source_id"))
        return ("get_source_details" if sid else "get_source_details_empty"), ({"id": sid} if sid else {})
    if tool == "home_assistant":
        cmd = _p(args.get("command"))
        return ("home_assistant" if cmd else "home_assistant_empty"), ({"command": cmd} if cmd else {})
    if tool == "remember":
        key, value, fact = _p(args.get("key")), _p(args.get("value")), _p(args.get("fact"))
        if key and value:
            return "remember", {"key": key, "value": value}
        if fact:
            return "remember_fact", {"fact": fact}
        return "remember_empty", {}
    if tool in ("query_bookings", "query_statements", "query_invoices", "query_contracts", "query_securities",
                "query_documents"):
        return ("archive_summary" if args.get("mode") == "summary" else "archive_query"), {}
    if tool in ("calendar_create_event", "calendar_update_event", "calendar_delete_event"):
        title = _p(args.get("title") or args.get("title_query"))
        return (tool if title else f"{tool}_empty"), ({"title": title} if title else {})
    return tool, {"tool": tool}


# ---------------------------------------------------------------------------
# Outcome → key + parameters (mirrors streaming._build_tool_summary)
# ---------------------------------------------------------------------------
_SIMPLE_SUMMARY = {"remember": "saved", "home_assistant": "executed", "get_source_details": "loaded",
                   "wiki_read_page": "loaded"}
_COUNT_SUMMARY = {"search_documents": "documents", "search_emails": "emails", "search_images": "images",
                  "recall": "memories", "wiki_search": "wiki_pages"}
_ARCHIVE = {"query_bookings", "query_statements", "query_invoices", "query_contracts", "query_securities",
            "query_documents"}


_CALENDAR_STATUSES = {"created", "updated", "deleted", "confirm_delete", "ambiguous", "needs_scope", "needs_calendar",
                      "confirm_past", "not_found"}
_LIST_STATUSES = {"added", "completed", "reopened", "updated", "removed", "deleted", "cleaned", "list_created",
                  "list_renamed", "default_set", "shopping_set", "lists", "agenda", "not_found", "list_not_found"}


def _count(result: dict) -> int | None:
    for key in ("count", "total", "n", "num_results"):
        v = result.get(key)
        if isinstance(v, int) and not isinstance(v, bool):
            return v
    for key in ("results", "hits", "documents", "items", "memories"):
        v = result.get(key)
        if isinstance(v, list):
            return len(v)
    return None


def error_ref(result: dict) -> tuple[str, dict]:
    """(key, params) of a failed step: `chat.step.error.<key>`."""
    err = str(result.get("error") or "").strip()
    if err.startswith("Unbekanntes Tool"):
        return "unknown_tool", {}
    known = {"search_unavailable", "timeout", "unknown_tool", "access_denied", "mcp_unavailable", "mcp_tool_error",
             "forbidden"}
    if err in known:
        return err, {}
    return ("generic", {"detail": _cut(err[:60])}) if err else ("generic", {})


def summary_ref(tool: str, ok: bool, result: dict, own_summary: str = "") -> tuple[str | None, dict]:
    """(key, params) of a successful step: `chat.step.summary.<key>`. None = nothing to say / unknown (the
    WebApp then shows the German text)."""
    if not ok:
        return None, {}
    if tool in _COUNT_SUMMARY:
        n = _count(result)
        return (f"found_{_COUNT_SUMMARY[tool]}", {"count": n}) if n else (f"none_{_COUNT_SUMMARY[tool]}", {})
    if tool in _SIMPLE_SUMMARY:
        return _SIMPLE_SUMMARY[tool], {}
    if tool in _ARCHIVE:
        if result.get("mode") == "summary":
            return "evaluated", {}
        n = _count(result)
        return ("entries", {"count": n}) if n else ("no_entries", {})
    status = result.get("status")
    if tool.startswith("calendar_"):
        if status == "ok":
            n = int(result.get("total") or 0)
            return ("calendar_events", {"count": n}) if n else ("calendar_none", {})
        return (f"calendar_{status}", {}) if status in _CALENDAR_STATUSES else (None, {})
    if tool.startswith("lists_"):
        if status == "ok":
            n = int(result.get("total") or 0)
            return ("list_entries", {"count": n}) if n else ("list_none", {})
        if status in _LIST_STATUSES:
            return f"list_{status}", {}
        return ("list_question", {}) if own_summary else (None, {})
    return None, {}


# ---------------------------------------------------------------------------
# PROJ-163: third step state for Home Assistant ("not executed" / "partially executed")
# ---------------------------------------------------------------------------
_PART_STATUSES = {"executed", "denied", "needs_room", "not_recognized", "confirmation_required", "failed"}
_REASONS = {"denied", "needs_room", "not_recognized", "confirmation_required"}


def _outcome(parts: list[dict]) -> dict:
    """{} when everything was executed, else outcome / outcome_reason / outcome_parts (language-neutral)."""
    if not parts:
        return {"outcome": "not_executed", "outcome_reason": "unknown", "outcome_parts": []}
    done = [p["status"] in ("executed", "partial") for p in parts]
    if all(p["status"] == "executed" for p in parts):
        return {}
    if any(done):
        return {"outcome": "partial", "outcome_parts": parts}
    statuses = {p["status"] for p in parts}
    reason = next(iter(statuses)) if len(statuses) == 1 else None
    out: dict[str, Any] = {"outcome": "not_executed", "outcome_parts": parts}
    if reason is not None:
        out["outcome_reason"] = reason if reason in _REASONS else "unknown"
    return out


def ha_outcome(result: dict) -> dict:
    """Outcome fields of a `home_assistant` tool result (see ha_tool). {} = executed completely or a technical
    error (the step then keeps its error display)."""
    if not isinstance(result, dict) or "error" in result:
        return {}
    raw = result.get("results")
    if not isinstance(raw, list):
        return {}
    parts: list[dict] = []
    for r in raw:
        if not isinstance(r, dict):
            continue
        status = str(r.get("status") or "")
        entry: dict[str, Any] = {"command": sanitize_text(str(r.get("command") or "")),
                                 "status": status if status in _PART_STATUSES else "unknown"}
        if status == "executed" and r.get("denied"):
            entry["status"] = "partial"
            entry["devices"] = sanitize_text(str(r.get("denied_devices") or ""))
        elif status == "denied" and r.get("device"):
            entry["devices"] = sanitize_text(str(r["device"]))
        parts.append(entry)
    return _outcome(parts)


def _fast_outcome(parts: list[str], intents: list[Any], results: list[dict], area_targets: list[Any] | None) -> dict:
    ran = [r for r in results if r.get("success") or r.get("ok")]
    failed = [r for r in results if not (r.get("success") or r.get("ok"))]
    asks = any(a is not None and getattr(a, "mode", None) == "ask" for a in (area_targets or []))
    confirm = any(getattr(i, "requires_confirmation", False) for i in intents)
    if not results:
        reason = "needs_room" if asks else "confirmation_required" if confirm else "unknown"
        cmd = sanitize_text("; ".join(str(p).strip() for p in parts if str(p).strip()))
        return {"outcome": "not_executed", "outcome_reason": reason,
                "outcome_parts": [{"command": cmd, "status": reason}]}
    if not failed and not confirm:
        return {}
    if not ran:
        return {}       # everything answered with an error by HA: stays a failed step
    out_parts = [{"command": sanitize_text(str(r.get("entity") or "")), "status": "executed"} for r in ran]
    out_parts += [{"command": sanitize_text(str(r.get("entity") or "")), "status": "failed"} for r in failed]
    if confirm:
        out_parts.append({"command": "", "status": "confirmation_required"})
    return {"outcome": "partial", "outcome_parts": out_parts}


def duration_ms(started: float, ended: float) -> int:
    return max(0, int(round((ended - started) * 1000)))


def ha_fast_step(parts: list[str], intents: list[Any], results: list[dict], started_at: int, duration: int,
                 area_targets: list[Any] | None = None) -> dict:
    """The HA fast path as one step (AK-26): the recognised command parts, device (entity) and outcome."""
    ok = all(r.get("success") for r in results) if results else True
    commands = [sanitize_text(str(p).strip()) for p in parts if str(p).strip()]
    entities = [_cut(str(r.get("entity"))) for r in results if r.get("entity")]
    args: dict[str, Any] = {"command": commands}
    if entities:
        args["device"] = entities
    # intent.service already carries the domain ("light.turn_on")
    actions = [_cut(str(i.service)) for i in intents if getattr(i, "service", None)]
    if actions:
        args["action"] = actions
    outcome = _fast_outcome(parts, intents, results, area_targets)
    if outcome:
        ok = True     # a rejected / partial command is not a technical failure
    return {
        **outcome,
        "v": STEP_VERSION, "id": "ha_fast", "tool": "home_assistant_fast", "origin": "ha_fast",
        "arguments": sanitize_args(args), "ok": ok, "started_at": started_at, "duration_ms": duration,
        "status_key": "home_assistant_fast", "status_params": {}, "summary_key": "executed" if ok and not outcome else None,
        "summary_params": {}, "error_key": None if ok else "generic", "error_params": {},
        "cloud": False, "provider": None,
    }


def ha_fast_events(step: dict) -> bytes:
    """tool_start + tool_end of the fast-path step as raw SSE bytes (one write, no LLM, no I/O)."""
    import json
    start = {"type": "tool_start", "tool": step["tool"], "status": "Home Assistant (Schnellweg)", "query": "",
             "id": step["id"], "args": step["arguments"], "status_key": step["status_key"], "status_params": {},
             "origin": "ha_fast", "cloud": False, "started_at": step["started_at"]}
    end = {"type": "tool_end", "tool": step["tool"], "ok": step["ok"], "id": step["id"],
           "duration_ms": step["duration_ms"], "summary_key": step["summary_key"], "summary_params": {},
           "error_key": step["error_key"], "error_params": {}}
    for k in ("outcome", "outcome_reason", "outcome_parts"):
        if k in step:
            end[k] = step[k]
    if step["ok"] and "outcome" not in step:
        end["summary"] = "Ausgeführt"
    return "".join(f"data: {json.dumps(e, ensure_ascii=False)}\n\n" for e in (start, end)).encode("utf-8")
