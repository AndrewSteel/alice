"""
PROJ-134: the `home_assistant` LLM tool without n8n.

Same logic as the HA fast path (Weaviate intent match with INTENT_MIN_CERTAINTY, direct HA REST call), but for a
command the LLM hands over — and with a permission check per sub-command and device through
`alice.check_ha_permission` (the fast path itself is unchanged and does not check, see spec "Außerhalb des Umfangs").

Result (always a dict, never raises):
  {"results": [{"command", "status", "message", ...}]}
  status: executed | denied | not_recognized | confirmation_required | needs_room | failed
  "error" is set only when Home Assistant was reached/needed and failed (AK-24), so the tool_end event shows it.
"""
from __future__ import annotations

import contextvars
import logging
from dataclasses import replace
from typing import Any

from . import ha_path, memory

logger = logging.getLogger("alice-agent.ha_tool")

# Request source (`esphome:<room>` for voice) — set by the endpoint, used to resolve "the light" to the room.
request_source: contextvars.ContextVar[str | None] = contextvars.ContextVar("ha_tool_request_source", default=None)


def configured() -> bool:
    """The tool is offered while Home Assistant is configured (URL and token)."""
    return bool(ha_path.HA_URL and ha_path.HA_TOKEN)


async def _may_control(user_id: str, domain: str, entity_id: str, area: str | None) -> bool:
    """alice.check_ha_permission; any lookup failure denies (fail closed)."""
    try:
        return bool(await memory.pool().fetchval(
            "SELECT alice.check_ha_permission($1::uuid, $2, $3, 'control', $4)",
            user_id, domain, entity_id, area))
    except Exception as exc:
        logger.warning("HA permission lookup failed for %s: %s", entity_id, exc)
        return False


def _res(command: str, status: str, message: str, **extra: Any) -> dict[str, Any]:
    return {"command": command, "status": status, "message": message, **extra}


async def _run_part(part: str, user_id: str, client: Any, source: str | None) -> list[dict[str, Any]]:
    decision = await ha_path.decide_path(part, client, source, check_fit=False)
    if decision.path != "HA_FAST":
        if any(i.matched and i.requires_confirmation for i in decision.intents):
            return [_res(part, "confirmation_required",
                         "Dieser Befehl betrifft ein Schloss oder eine Alarmanlage und erfordert eine "
                         "ausdrückliche Bestätigung des Nutzers. Er wurde nicht ausgeführt.")]
        return [_res(part, "not_recognized", "Der Befehl wurde nicht erkannt. Es wurde nichts ausgeführt.")]

    out: list[dict[str, Any]] = []
    n = len(decision.intents)
    areas = (decision.area_targets or [None] * n)
    timers = (decision.timer_actions or [None] * n)
    for intent, sub, area, timer in zip(decision.intents, decision.parts, areas, timers):
        if timer is not None:
            out.append(_res(sub, "not_recognized", "Timer werden über den Timer-Agenten gesteuert, nicht über dieses Werkzeug."))
            continue
        if intent.requires_confirmation:
            out.append(_res(sub, "confirmation_required",
                            "Dieser Befehl betrifft ein Schloss oder eine Alarmanlage und erfordert eine "
                            "ausdrückliche Bestätigung des Nutzers. Er wurde nicht ausgeführt.",
                            device=intent.entity_id or intent.domain))
            continue
        if area is not None and area.mode == "ask":
            out.append(_res(sub, "needs_room", ha_path._room_question([area.domain or intent.domain or ""])))
            continue

        domain = intent.domain or ""
        in_area = area is not None and area.mode == "area"
        targets = list(area.entity_ids or []) if in_area else [intent.entity_id or ""]
        area_name = area.area if in_area else None
        allowed = [e for e in targets if await _may_control(user_id, domain, e, area_name)]
        denied = [e for e in targets if e not in allowed]
        names = await ha_path._load_friendly_names(targets)
        label = lambda e: names.get(e) or e or domain  # noqa: E731
        denied_names = ", ".join(label(e) for e in denied)

        if not allowed:
            out.append(_res(sub, "denied", f"Keine Berechtigung für {denied_names}. Es wurde nichts ausgeführt.",
                            device=denied_names))
            continue

        run_intent, run_area = intent, area
        if in_area:
            run_area = replace(area, entity_ids=allowed)
        try:
            text, results = await ha_path.execute_ha_intents([run_intent], client, [sub], [run_area])
        except Exception as exc:    # e.g. a value-bearing command without a number
            logger.warning("HA command %r not executed: %s", sub, exc)
            out.append(_res(sub, "not_recognized", "Der Befehl wurde nicht erkannt (Wert fehlt oder ist ungültig). "
                                                   "Es wurde nichts ausgeführt."))
            continue
        ok = bool(results) and all(r.get("success") for r in results)
        entry = _res(sub, "executed" if ok else "failed", text, device=", ".join(label(e) for e in allowed))
        if denied:
            entry["denied"] = f"Keine Berechtigung für {denied_names}; dafür wurde nichts ausgeführt."
            entry["denied_devices"] = denied_names
        out.append(entry)
    return out


async def execute(args: dict[str, Any], user_id: str, client: Any) -> dict[str, Any]:
    command = str(args.get("command") or "").strip()
    if not command:
        return {"error": "Befehl fehlt", "message": "Der Parameter command ist erforderlich. Es wurde nichts ausgeführt."}
    if not configured():
        return {"error": "ha_unavailable", "message": "Home Assistant ist nicht konfiguriert."}
    source = request_source.get()
    results: list[dict[str, Any]] = []
    try:
        for part in ha_path.split_message(command):
            results.extend(await _run_part(part, user_id, client, source))
    except Exception as exc:
        logger.exception("home_assistant tool failed")
        return {"error": "ha_unavailable", "message": f"Home Assistant konnte nicht angesprochen werden: {exc}"}
    out: dict[str, Any] = {"results": results}
    if any(r["status"] == "failed" for r in results) and not any(r["status"] == "executed" for r in results):
        out["error"] = "ha_failed"
    return out
