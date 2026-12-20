"""
PROJ-150: enforced confirmation for write tools of an MCP server (Home Assistant automations).

The system, not the LLM, decides whether a write goes through:
  1. First call of a write tool: nothing is sent. The result is a preview (made here, in the user's language) and a
     proposal is remembered per (user, session) for PROPOSAL_TTL_SECONDS.
  2. The proposal is armed only by the NEXT user message, and only if that message is an explicit confirmation
     (`is_confirmation`). Any other message drops the proposal.
  3. A repeated call runs only with an armed, unexpired proposal with identical arguments and an unchanged old
     state of the automation. Otherwise a new preview replaces the proposal.
The prompt rule for the LLM is an addition, never the protection.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import time
from dataclasses import dataclass, replace
from typing import Any, Callable

logger = logging.getLogger("alice-agent.mcp")

PROPOSAL_TTL_SECONDS = float(os.environ.get("MCP_PROPOSAL_TTL_SECONDS", "600"))
PREVIEW_MAX_CHARS = 3000


@dataclass(frozen=True)
class WriteSpec:
    """How one write tool of a server is previewed and checked (names are the server's own)."""
    action: str                     # "upsert" | "delete" | "toggle"
    get_tool: str = ""              # read tool that returns the current state of the automation
    id_arg: str = "identifier"      # argument naming the automation
    config_arg: str = "config"      # argument holding the automation definition (upsert)
    state_arg: str = "enabled"      # argument holding the new on/off state (toggle)
    hash_arg: str = "config_hash"   # optimistic lock of the server; filled by the guard from its own fresh read


@dataclass
class GuardCtx:
    """Who is asking, for one request."""
    user_id: str
    session_id: str
    lang: str = "de"


@dataclass
class Proposal:
    tool: str
    args_key: str
    old_key: str
    created: float
    armed: bool = False
    args: dict | None = None        # the previewed arguments, repeated to the LLM after "ja"


def visible_args(spec: WriteSpec) -> set[str]:
    """Arguments of a write tool the LLM gets to see: only those the guard accepts and the preview can show."""
    keys = {spec.id_arg, "wait"}
    if spec.action == "upsert":
        keys |= {spec.config_arg, spec.state_arg, spec.hash_arg}
    elif spec.action == "toggle":
        keys.add(spec.state_arg)
    return keys


_AUTOMATION_RE = re.compile(r"\bautomati(on|sierung)", re.IGNORECASE)


def mentions_automation(message: str) -> bool:
    """The message is about automations (de/en): never a direct switching command for the fast path."""
    return bool(_AUTOMATION_RE.search(message or ""))


# --- confirmation of the user ------------------------------------------------------------------------------
_YES = {"ja", "jap", "jo", "jup", "ok", "okay", "yes", "yep", "yeah", "sure", "confirm", "confirmed", "bestätige",
        "bestätigt", "bestätigen", "genau", "passt", "gerne", "klar", "mach", "machs", "mach's", "go", "ausführen",
        "führ", "anlegen", "leg", "do", "it", "that", "das", "es", "bitte", "so", "unbedingt", "natürlich",
        "gut", "richtig", "stimmt", "ahead", "please", "aus", "an", "speichern", "löschen", "ändern", "change",
        "delete", "create", "save", "alles", "in", "ordnung", "sieht", "gut", "aus"}
_STRONG_YES = {"ja", "jap", "jo", "jup", "ok", "okay", "yes", "yep", "yeah", "sure", "confirm", "confirmed",
               "bestätige", "bestätigt", "bestätigen", "genau", "passt", "gerne", "klar", "mach", "machs", "mach's",
               "ausführen", "unbedingt", "natürlich", "go", "do", "führ", "leg", "richtig", "stimmt"}
_NO = {"nein", "nö", "no", "nicht", "nope", "stop", "stopp", "abbrechen", "lieber", "aber", "but", "warte", "warten",
       "doch", "cancel", "don't", "dont", "kein", "keine", "ändere", "statt", "sondern", "moment", "erst"}
_WORD_RE = re.compile(r"[\w'’]+", re.UNICODE)


def is_confirmation(message: str) -> bool:
    """A short, explicit yes ("ja", "ok, mach das", "yes please"). Anything longer, negated or with a
    change request ("ja, aber …") is not one."""
    words = [w.lower().replace("’", "'") for w in _WORD_RE.findall(message or "")]
    if not words or len(words) > 6:
        return False
    if any(w in _NO for w in words):
        return False
    return all(w in _YES for w in words) and any(w in _STRONG_YES for w in words)


# --- proposal store -----------------------------------------------------------------------------------------
class ProposalStore:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._items: dict[tuple[str, str], Proposal] = {}

    def _expired(self, p: Proposal) -> bool:
        return self._clock() - p.created > PROPOSAL_TTL_SECONDS

    def begin(self, user_id: str, session_id: str, message: str) -> None:
        """Start of a request: the proposal of an earlier request survives only if this message confirms it."""
        now = self._clock()
        for k in [k for k, p in self._items.items() if now - p.created > PROPOSAL_TTL_SECONDS]:
            del self._items[k]
        key = (user_id, session_id)
        p = self._items.get(key)
        if p is None:
            return
        if p.armed or not is_confirmation(message):
            del self._items[key]
        else:
            p.armed = True

    def armed(self, user_id: str, session_id: str) -> Proposal | None:
        """The proposal this request's message confirmed, if any."""
        p = self._items.get((user_id, session_id))
        return p if p is not None and p.armed and not self._expired(p) else None

    def put(self, user_id: str, session_id: str, p: Proposal) -> None:
        self._items[(user_id, session_id)] = p          # only the latest proposal counts (EC-2)

    def take_armed(self, user_id: str, session_id: str, tool: str, args_key: str, old_key: str) -> bool:
        """True (and the proposal is used up) only for an armed, unexpired, identical proposal."""
        key = (user_id, session_id)
        p = self._items.get(key)
        if p is None:
            return False
        if not p.armed or self._expired(p):
            del self._items[key]
            return False
        del self._items[key]
        return p.tool == tool and p.args_key == args_key and p.old_key == old_key


STORE = ProposalStore()


def _key(obj: Any) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


# --- preview ------------------------------------------------------------------------------------------------
_T = {
    "de": {
        "head": "Vorschau (noch NICHT ausgeführt)",
        "create": "Automation anlegen", "update": "Automation ändern", "delete": "Automation löschen",
        "toggle_on": "Automation einschalten", "toggle_off": "Automation ausschalten",
        "name": "Name", "triggers": "Auslöser", "conditions": "Bedingungen", "actions": "Aktionen",
        "old": "Alter Stand", "new": "Neuer Stand", "old_full": "Vollständiger alter Stand",
        "state": "Neuer Zustand", "on": "an", "off": "aus", "none": "keine",
        "warn": "Achtung: Diese Automation steuert ein Schloss oder eine Alarmanlage.",
        "confirm": "Bitte bestätige in einer eigenen Nachricht (z. B. „ja“). Die Vorschau gilt {m} Minuten.",
    },
    "en": {
        "head": "Preview (NOT executed yet)",
        "create": "Create automation", "update": "Change automation", "delete": "Delete automation",
        "toggle_on": "Turn automation on", "toggle_off": "Turn automation off",
        "name": "Name", "triggers": "Triggers", "conditions": "Conditions", "actions": "Actions",
        "old": "Old state", "new": "New state", "old_full": "Full old state",
        "state": "New state", "on": "on", "off": "off", "none": "none",
        "warn": "Warning: this automation controls a lock or an alarm system.",
        "confirm": "Please confirm in a message of your own (e.g. \"yes\"). The preview is valid for {m} minutes.",
    },
}
_SENSITIVE_RE = re.compile(r"\b(lock|alarm_control_panel)\.", re.IGNORECASE)


def _as_dict(value: Any) -> dict:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return {}
    return value if isinstance(value, dict) else {}


def _part(cfg: dict, *keys: str) -> Any:
    for k in keys:
        if cfg.get(k) not in (None, "", [], {}):
            return cfg[k]
    return None


def _compact(value: Any, t: dict) -> str:
    if value is None:
        return t["none"]
    return json.dumps(value, ensure_ascii=False, default=str)[:PREVIEW_MAX_CHARS]


def _block(cfg: dict, t: dict) -> list[str]:
    return [f"  {t['name']}: {cfg.get('alias') or cfg.get('name') or '?'}",
            f"  {t['triggers']}: {_compact(_part(cfg, 'triggers', 'trigger'), t)}",
            f"  {t['conditions']}: {_compact(_part(cfg, 'conditions', 'condition'), t)}",
            f"  {t['actions']}: {_compact(_part(cfg, 'actions', 'action'), t)}"]


def _drop_empty(d: dict) -> dict:
    """Without empty values (None, "", [], {}), one level into nested dicts: a missing "conditions": [] is no change."""
    out = {}
    for k, v in d.items():
        if isinstance(v, dict):
            v = _drop_empty(v)
        if v not in (None, "", [], {}):
            out[k] = v
    return out


def _truthy(v: Any) -> bool:
    return v if isinstance(v, bool) else str(v).strip().lower() in ("true", "on", "1", "yes", "ja", "enable", "enabled")


def render_preview(spec: WriteSpec, args: dict, old: dict | None, ident: str, lang: str) -> str:
    t = _T.get(lang) or _T["de"]
    cfg = _as_dict(args.get(spec.config_arg)) if spec.action == "upsert" else {}
    name = cfg.get("alias") or (old or {}).get("alias") or ident or "?"
    lines = [t["head"]]
    if spec.action == "upsert":
        lines.append(f"{t['update'] if old is not None else t['create']}: {name}")
        if old is not None:
            lines += [f"{t['old']}:"] + _block(old, t) + [f"{t['new']}:"]
        lines += _block(cfg, t)
        if _SENSITIVE_RE.search(json.dumps(cfg, default=str)):
            lines.append(t["warn"])
    elif spec.action == "delete":
        lines.append(f"{t['delete']}: {name}")
        lines += [f"{t['old_full']}:"] + _block(old or {}, t)
    else:
        on = _truthy(args.get(spec.state_arg))
        lines.append(f"{t['toggle_on'] if on else t['toggle_off']}: {name}")
        lines.append(f"{t['state']}: {t['on'] if on else t['off']}")
    lines.append(t["confirm"].format(m=int(PROPOSAL_TTL_SECONDS // 60)))
    return "\n".join(lines)


# --- the guarded call -----------------------------------------------------------------------------------------
Exec = Callable[[str, dict], Any]       # async (tool, args) -> result dict ({"error":…} on failure)


def _state_of(res: dict) -> dict:
    """Automation definition from a get-tool result (structured or JSON text)."""
    for v in (res.get("result"), res.get("content")):
        d = _as_dict(v)
        if d:
            return _as_dict(d.get("config")) or d
    return {}


def _hash_of(res: dict, key: str) -> str | None:
    """The server's lock value (e.g. config_hash) from a get-tool result, if it has one."""
    for v in (res.get("result"), res.get("content")):
        h = _as_dict(v).get(key)
        if isinstance(h, str) and h:
            return h
    return None


async def run_write(tool: str, spec: WriteSpec, args: dict, ctx: GuardCtx, execute: Exec) -> dict:
    """Preview or execute one write call. `execute` talks to the server (it is the only way to reach it)."""
    ident = str(args.get(spec.id_arg) or "").strip()
    if spec.action == "upsert":
        # Only arguments the preview can show: a transform expression or other content would be confirmed unseen.
        extra = sorted(k for k, v in args.items()
                       if v is not None and k not in (spec.id_arg, spec.config_arg, spec.state_arg, spec.hash_arg,
                                                      "wait"))
        if extra:
            return {"error": "unsupported_arguments", "executed": False,
                    "message": f"Arguments {extra} are not allowed. Read the automation with {spec.get_tool or 'the get tool'}"
                               f" and send the complete definition in {spec.config_arg!r}."}
        if not _as_dict(args.get(spec.config_arg)):
            if not (ident and spec.state_arg in args):
                return {"error": "config_missing", "executed": False,
                        "message": f"Send the complete automation definition in {spec.config_arg!r}."}
            spec = replace(spec, action="toggle")   # only on/off for an existing automation
    if spec.action != "upsert" and not ident:
        return {"error": "automation_not_found", "executed": False,
                "message": "Which automation is meant? Ask the user; list the automations to find the candidates."}
    old: dict | None = None
    fresh_hash = None
    if spec.get_tool and ident:
        res = await execute(spec.get_tool, {spec.id_arg: ident})
        if res.get("error") == "mcp_unavailable":
            return {**res, "executed": False}
        if "error" in res:
            if spec.action != "upsert":
                return {"error": "automation_not_found", "executed": False,
                        "message": f"No automation found for {ident!r}. Tell the user, name candidates from the list."}
        else:
            old = _state_of(res)
            fresh_hash = _hash_of(res, spec.hash_arg)
            if not old and spec.action != "upsert":
                return {"error": "automation_not_found", "executed": False,
                        "message": f"No automation found for {ident!r}. Tell the user, name candidates from the list."}
    # "the same call" = the content the preview shows; control arguments (wait) and empty ones do not count
    content = {k: v for k, v in args.items() if k in (spec.id_arg, spec.config_arg, spec.state_arg)}
    if spec.config_arg in content:
        content[spec.config_arg] = _as_dict(content[spec.config_arg]) or content[spec.config_arg]
    args_key = _key(_drop_empty(content))
    old_key = _key(old)
    if not STORE.take_armed(ctx.user_id, ctx.session_id, tool, args_key, old_key):
        STORE.put(ctx.user_id, ctx.session_id, Proposal(tool, args_key, old_key, STORE._clock(), args=dict(args)))
        return {"status": "confirmation_required", "executed": False,
                "preview": render_preview(spec, args, old, ident, ctx.lang),
                "instruction": "NOTHING was sent to Home Assistant. Show the preview to the user in their language, "
                               "complete, and ask for confirmation. Do not call this tool again until the user "
                               "confirmed in their next message; then call it again with exactly the same arguments."}
    name = (_as_dict(args.get(spec.config_arg)).get("alias") if spec.action == "upsert" else None) \
        or (old or {}).get("alias") or ident or "?"
    # Replacing an existing automation needs the server's lock value. The guard uses the one of its own read,
    # which belongs to the old state the user saw in the preview (never a value the LLM passed).
    call_args = {k: v for k, v in args.items() if k != spec.hash_arg}
    if spec.action == "upsert" and old and fresh_hash:
        call_args[spec.hash_arg] = fresh_hash
    res = await execute(tool, call_args)
    ok = "error" not in res
    # log: user, kind of action, name only — no token, no full content (AK-24)
    logger.info("MCP write %s: user=%s action=%s automation=%s", "executed" if ok else "failed",
                ctx.user_id, spec.action, str(name)[:80].replace("\n", " "))
    if not ok:
        return {**res, "executed": False}
    return {**res, "executed": True, "automation": name, "action": spec.action}


# --- prompt rules ---------------------------------------------------------------------------------------------
_RULES = {
    "de": {
        "read": ["Home-Assistant-Werkzeuge (Sensoren, Zustände, Verlauf, Automationen lesen):",
                 "- Werte und Zustände nennst du nur aus Werkzeugergebnissen, nie geraten. Nenne Einheit und "
                 "Zeitpunkt der Messung, wenn das Ergebnis sie enthält. Gibt es Text statt Zahl (on, unknown), "
                 "gib ihn so wieder, ohne Einheit.",
                 "- Passt die Frage auf mehrere Sensoren (z. B. mehrere Räume), nenne die Kandidaten oder frage "
                 "nach, statt einen zu raten. Gibt es die Entität nicht oder ist sie nicht verfügbar, sage das "
                 "ausdrücklich und nenne keinen Wert.",
                 "- Suche Sensoren mit Raum und Messgröße (z. B. „Esszimmer Temperatur“, Domäne sensor), nicht mit "
                 "einem Gerätenamen aus einem früheren Ergebnis. Ist eine Trefferliste gekürzt, suche genauer, bevor "
                 "du einen Sensor wählst.",
                 "- Mittel-, Minimal-, Maximal- und Summenwerte eines Zeitraums nimmst du aus dem Statistik-Ergebnis "
                 "von Home Assistant und rechnest sie nie aus Rohdaten selbst. Nenne Zeitraum und Einheit. Gibt es "
                 "keine Daten, sage das und nenne keine Zahl.",
                 "- Geräte schalten geht nur mit dem Werkzeug home_assistant, nie mit diesen Werkzeugen. "
                 "Automationen auslösen kannst du nicht."],
        "write": ["- Für Schreibaktionen an Automationen (anlegen, ändern, löschen, ein-/ausschalten) rufst du direkt "
                  "das passende Werkzeug auf. Das System führt dann noch nichts aus, sondern liefert die Vorschau; "
                  "zeige sie und frage nach der Bestätigung. Schreibe nie eine eigene Vorschau ohne Werkzeugaufruf. "
                  "Nach dem „ja“ des Nutzers rufst du das Werkzeug mit genau denselben Argumenten noch einmal auf.",
                  "- Ausgeführt wird erst nach der ausdrücklichen Bestätigung des Nutzers. Behaupte nie, etwas angelegt "
                  "oder geändert zu haben, wenn das Werkzeug es nicht mit executed=true gemeldet hat. Bei zu "
                  "allgemeinen Wünschen frage nach den fehlenden Angaben, statt eine Vorschau zu raten."],
        "admin_voice": "- Automationen anlegen, ändern, löschen oder umschalten geht nur in der WebApp. Sage das kurz.",
        "not_admin": "- Automationen anlegen, ändern, löschen oder umschalten darf nur der Admin. Sage das kurz.",
        "voice": "- Antworte hier kurz und ohne Markdown, die Antwort wird gesprochen.",
        "hints": "- Hinweise zu den Geräten in diesem Haushalt: {h}",
    },
    "en": {
        "read": ["Home Assistant tools (read sensors, states, history, automations):",
                 "- State values only from tool results, never guessed. Give unit and time of the measurement when "
                 "the result contains them. For text instead of a number (on, unknown) repeat it as it is, "
                 "without a unit.",
                 "- If the question fits several sensors (e.g. several rooms), name the candidates or ask, never "
                 "guess. If the entity does not exist or is unavailable, say so explicitly and give no value.",
                 "- Search sensors by room and quantity (e.g. \"dining room temperature\", domain sensor), not by a "
                 "device name seen in an earlier result. If a result list is truncated, search more precisely "
                 "before choosing a sensor.",
                 "- Average, minimum, maximum and sum over a period come from the Home Assistant statistics result; "
                 "never compute them from raw data yourself. Name period and unit. If there is no data, say so "
                 "and give no number.",
                 "- Switching devices only works with the home_assistant tool, never with these tools. You cannot "
                 "trigger automations."],
        "write": ["- For write actions on automations (create, change, delete, turn on/off) call the matching tool "
                  "directly. The system does not execute it yet but returns the preview; show it and ask for "
                  "confirmation. Never write a preview of your own without a tool call. After the user's \"yes\" "
                  "call the tool again with exactly the same arguments.",
                  "- Nothing is executed before the user's explicit confirmation. Never claim something was created or changed unless the tool "
                  "reported executed=true. For requests that are too vague ask for the missing details instead of "
                  "guessing a preview."],
        "admin_voice": "- Creating, changing, deleting or switching automations only works in the web app. Say so briefly.",
        "not_admin": "- Only the admin may create, change, delete or switch automations. Say so briefly.",
        "voice": "- Answer briefly and without Markdown here, the answer is spoken.",
        "hints": "- Notes on the devices in this household: {h}",
    },
}


_CONFIRMED = {
    "de": "Der Nutzer hat die Vorschau eben bestätigt. Rufe jetzt {t} mit genau diesen Argumenten auf, unverändert "
          "und vollständig: {a}\nOb es geklappt hat, sagt erst das Ergebnis (executed).",
    "en": "The user just confirmed the preview. Call {t} now with exactly these arguments, unchanged and complete: "
          "{a}\nOnly the result (executed) tells whether it worked.",
}


def confirmed_hint(lang: str, exposed: str, args: dict) -> str:
    a = json.dumps(args, ensure_ascii=False, default=str)
    return (_CONFIRMED.get(lang) or _CONFIRMED["de"]).format(t=exposed, a=a)


def prompt_rules(lang: str, role: str | None, voice: bool, has_write: bool, hints: str = "") -> str:
    r = _RULES.get(lang) or _RULES["de"]
    lines = list(r["read"])
    if has_write:
        lines += r["write"]
    else:
        lines.append(r["admin_voice"] if role == "admin" and voice else r["not_admin"])
    if hints:
        lines.append(r["hints"].format(h=hints))
    if voice:
        lines.append(r["voice"])
    return "\n".join(lines)
