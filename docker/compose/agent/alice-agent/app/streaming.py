"""
LLM streaming generator with tool-use.

PROJ-99: the inference backend is llama.cpp's OpenAI-compatible endpoint
(`/v1/chat/completions`, SSE `data:` frames), replacing Ollama's `/api/chat`
NDJSON stream. Behaviour towards the client is unchanged.

Outputs SSE events:
  data: {"type":"token","content":"..."}        — every text chunk
  data: {"type":"thinking","content":"..."}     — reasoning chunk (PROJ-37)
  data: {"type":"tool_start","tool":"...","status":"...","query":"..."}
  data: {"type":"tool_end","tool":"...","ok":true,"summary":"..."}
  data: {"type":"error","message":"..."}
  data: {"type":"done","usage":{...}}
  data: [DONE]

The generator may loop: when the model emits a tool_call, we execute it,
append the tool result to the message list, and re-invoke the model.
We cap the number of tool rounds to avoid infinite loops.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import time
import uuid
from typing import Any, AsyncIterator

import httpx

from . import answer_quality, calendar_replies, calendar_tools, lists_replies, lists_tools, mcp_client, mcp_guard, metrics, steps, tools

logger = logging.getLogger("alice-agent.streaming")

# Base URL WITHOUT the /v1 suffix — we append the OpenAI path ourselves.
OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://llama-3090:11434").rstrip("/")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "qwen3.5:27b-q4_K_M")
OLLAMA_API_KEY = os.environ.get("OLLAMA_API_KEY", "").strip()
OLLAMA_TIMEOUT_SECONDS = float(os.environ.get("OLLAMA_TIMEOUT_SECONDS", "120"))
# PROJ-134: model per task; unset = OLLAMA_MODEL (nothing changes without new settings)
CHAT_MODEL = os.environ.get("LLM_MODEL_CHAT", "").strip() or OLLAMA_MODEL

CHAT_COMPLETIONS_URL = f"{OLLAMA_URL}/v1/chat/completions"


def _auth_headers(reservation: "Reservation | None" = None) -> dict[str, str]:
    h = {"Content-Type": "application/json"}
    if OLLAMA_API_KEY:
        h["Authorization"] = f"Bearer {OLLAMA_API_KEY}"
    if reservation is not None:
        h[RESERVATION_HEADER] = reservation.id
        reservation.used = True
    return h


# PROJ-154: the whole agent request reserves the LLM in the gateway. The first LLM call that carries this
# header starts the reservation (no extra LLM call, nothing for requests that never reach the LLM); the
# request ends it with DELETE. The gateway also drops it by itself after 5 minutes.
RESERVATION_HEADER = "X-Alice-Reservation"
RESERVATION_RELEASE_TIMEOUT_SECONDS = float(os.environ.get("RESERVATION_RELEASE_TIMEOUT_SECONDS", "5"))


class Reservation:
    """LLM reservation of one agent request. `release()` is a no-op when no LLM call was made."""

    def __init__(self) -> None:
        self.id = uuid.uuid4().hex
        self.used = False

    async def release(self) -> None:
        if not self.used:
            return
        self.used = False
        try:
            async with httpx.AsyncClient(timeout=RESERVATION_RELEASE_TIMEOUT_SECONDS) as client:
                await client.delete(f"{OLLAMA_URL}/v1/reservations/{self.id}", headers=_auth_headers())
        except Exception as exc:  # the gateway ends the reservation by itself after its time limit
            logger.warning("LLM reservation %s not released: %r", self.id, exc)


# PROJ-156: upper limit per LLM round. It counts the time without progress (no answer, thinking or tool-call
# data) from the moment the gateway has handed the call to the LLM; the wait for the slot does not count.
LLM_STALL_SECONDS = float(os.environ.get("LLM_STALL_SECONDS", "90"))
# PROJ-156: a call that waits behind another chat request this long is announced once per request
QUEUE_NOTICE_SECONDS = float(os.environ.get("QUEUE_NOTICE_SECONDS", "3"))
# PROJ-156: how often the gateway is asked while a call has not been answered yet
LLM_STATUS_POLL_SECONDS = float(os.environ.get("LLM_STATUS_POLL_SECONDS", "1"))
STALL_ERROR_CODE = "llm_stalled"
# PROJ-165: the fallback round gave no answer either
NO_ANSWER_ERROR_CODE = "llm_no_answer"
_NO_ANSWER_MESSAGE = {"de": "Ich konnte darauf gerade keine Antwort finden.",
                      "en": "I could not find an answer to that right now."}
_STALL_MESSAGE = "Das Sprachmodell hat zu lange nicht geantwortet."


class _Stalled(Exception):
    """The LLM round made no progress for LLM_STALL_SECONDS."""


_END = object()


async def _next_line(lines):
    """Next element of an async iterator, `_END` at its end (StopAsyncIteration cannot cross a task)."""
    try:
        return await lines.__anext__()
    except StopAsyncIteration:
        return _END


class _RoundWatch:
    """PROJ-156: watches the LLM calls of one chat request. While a call waits for its answer it asks the gateway
    where the call stands (queued behind another chat request / handed to the LLM), yields the one-time wait
    notice and raises `_Stalled` when the call made no progress for LLM_STALL_SECONDS."""

    def __init__(self, client: Any, reservation: "Reservation | None", anrede: str = "du") -> None:
        self.client = client
        self.anrede = anrede
        self.reservation = reservation
        self.notice_sent = False
        self.value: Any = None
        self.begin()

    def begin(self) -> None:
        """A new LLM call starts."""
        self.started = time.monotonic()
        self.running_since: float | None = None  # when the gateway gave the call to the LLM
        self.last_progress: float | None = None  # set once the answer begins (response start / data)
        self.status_known = False

    def progress(self) -> None:
        self.last_progress = time.monotonic()

    def _stall_start(self) -> float | None:
        return self.last_progress if self.last_progress is not None else self.running_since

    def next_timeout(self) -> float:
        start = self._stall_start()
        if start is None:
            return LLM_STATUS_POLL_SECONDS
        return max(0.05, min(LLM_STATUS_POLL_SECONDS if self.last_progress is None else LLM_STALL_SECONDS,
                             start + LLM_STALL_SECONDS - time.monotonic()))

    async def _status(self) -> dict | None:
        if self.reservation is None or not self.reservation.used:
            return None
        try:
            resp = await self.client.get(f"{OLLAMA_URL}/v1/reservations/{self.reservation.id}",
                                         headers=_auth_headers(), timeout=2.0)
            if resp.status_code != 200:
                return None
            data = resp.json()
            return data if isinstance(data, dict) else None
        except Exception:
            return None

    async def tick(self) -> list[bytes]:
        """Called when the awaited call did not finish within `next_timeout()`. Returns notices to send."""
        now = time.monotonic()
        notices: list[bytes] = []
        if self.last_progress is None:
            status = await self._status()
            now = time.monotonic()
            if status is None:
                # no information from the gateway: the limit counts from the start of the call
                if self.running_since is None and not self.status_known:
                    self.running_since = self.started
            else:
                self.status_known = True
                if status.get("phase") == "running":
                    self.running_since = now - float(status.get("running_s") or 0.0)
                elif status.get("phase") == "queued" and not self.notice_sent and status.get("behind_chat") \
                        and now - self.started >= QUEUE_NOTICE_SECONDS:
                    self.notice_sent = True
                    notices.append(_sse({"type": "queue_wait", "anrede": self.anrede}))
        start = self._stall_start()
        if start is not None and now - start >= LLM_STALL_SECONDS:
            raise _Stalled()
        return notices

    async def run(self, awaitable):
        """Async generator over the notices; the result of `awaitable` ends up in `self.value`."""
        task = asyncio.ensure_future(awaitable)
        try:
            while True:
                done, _ = await asyncio.wait({task}, timeout=self.next_timeout())
                if done:
                    self.value = task.result()
                    return
                for notice in await self.tick():
                    yield notice
        finally:
            if not task.done():
                task.cancel()
                try:
                    await task
                except BaseException:  # the aborted call; its outcome does not matter any more
                    pass


# PROJ-37: stream the model's reasoning tokens (delta.reasoning_content) to the
# client. Set to "false" / "0" / "no" to disable without a code change; that
# also asks the chat template to skip the thinking phase entirely.
OLLAMA_THINK = os.environ.get("OLLAMA_THINK", "true").strip().lower() not in (
    "0",
    "false",
    "no",
    "off",
    "",
)

# PROJ-134: configurable (default 4 as before) — after this many tool rounds one last round without tools answers
MAX_TOOL_ROUNDS = int(os.environ.get("TOOL_MAX_ROUNDS", "4"))
# PROJ-134: a tool result above this many characters is cut before it goes to the LLM
TOOL_RESULT_MAX_CHARS = int(os.environ.get("TOOL_RESULT_MAX_CHARS", "12000"))
# Client-side timeout of one MCP tool call (same setting as the own tools)
TOOL_TIMEOUT_SECONDS = float(os.environ.get("TOOL_TIMEOUT_SECONDS", "40"))
# Appended in the last round (no tools offered). Internal instruction, so
# English; the reply language follows the conversation.
FINAL_ROUND_HINT = (
    "No more tool calls are possible. Answer the original question now, using "
    "only the tool results above, in the language of this conversation. If the "
    "results do not contain the answer, say so plainly and summarise what was found."
)

# PROJ-151: a search duty round offers only the search tools; without this hint the model concluded the
# calendar did not exist and planned to tell the user so (live 2026-12-22, "Termin aus der Mail eintragen").
SEARCH_ROUND_HINT = (
    "This round offers only the search tools: search first. All other tools of the system prompt "
    "(calendar, lists, smart home, memory) are available again in the next round, so never tell the user "
    "that one of them is missing."
)

# PROJ-188: an archive question with a weak trigger ("fällig", "Frist" ...) found nothing: the user's tasks are
# queried once, and the answer says where an information comes from.
TASK_ROUND_HINT = (
    "The archive search found nothing. Query the user's tasks now (lists_query_items) with the words of the "
    "question; this is the only remaining search."
)
TASK_ANSWER_HINT = (
    "The archive had no hit, so the user's tasks were queried instead. Answer in the language of the user. "
    "If a task matches, say that the information comes from the tasks (not from the archive). If the task query "
    "returned an error, say that the tasks could not be checked. If nothing matches, say that neither the archive "
    "nor the tasks contain anything about it."
)
LISTS_DOWN_HINT = (
    "The archive had no hit. The lists service was not reachable, so the user's own lists could not be checked: "
    "say that in the language of the user, in addition to the missing result."
)

# Hard cap per LLM round (reasoning + answer). Without it a degenerate model
# output ran for 14 799 tokens / 93 s, read aloud sentence by sentence on the
# Voice PE until the device was unplugged (PROJ-87 live test 2026-10-05).
LLM_MAX_TOKENS = int(os.environ.get("LLM_MAX_TOKENS", "4096"))

# Stop the stream once the same sentence was emitted this many times in a row.
REPEAT_SENTENCE_LIMIT = 3
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+|\n+")


def _is_degenerate(text: str) -> bool:
    """True when the last REPEAT_SENTENCE_LIMIT complete sentences are identical."""
    parts = [p.strip() for p in _SENTENCE_SPLIT_RE.split(text)]
    # The last element may be an unfinished sentence — only judge complete ones.
    complete = [p for p in parts[:-1] if len(p) >= 15]
    if len(complete) < REPEAT_SENTENCE_LIMIT:
        return False
    tail = complete[-REPEAT_SENTENCE_LIMIT:]
    return all(t == tail[0] for t in tail)

# PROJ-134: fixed notices (not written by the LLM) — appended to the answer, in the user's language. Voice: short,
# no Markdown (it is read aloud).
_INCOMPLETE_NOTICE = {
    "de": ("Hinweis: Diese Antwort ist unvollständig, weil ein Abfrageergebnis zu groß war und gekürzt wurde.",
           "Diese Antwort ist unvollständig, weil ein Ergebnis zu groß war."),
    "en": ("Note: This answer is incomplete because a query result was too large and was truncated.",
           "This answer is incomplete because a result was too large."),
}
# PROJ-183: notice with numbers when a tool reports that whole entries are missing ({shown} of {found}). Voice: one
# short sentence without Markdown.
_MISSING_NOTICE = {
    "de": ("Hinweis: Es wurden nur {shown} von {found} Einträgen berücksichtigt. Mit einer genaueren Frage, "
           "z. B. einem kürzeren Zeitraum, bekommst du den Rest.",
           "Das waren {shown} von {found} Einträgen."),
    "en": ("Note: Only {shown} of {found} entries were considered. With a more specific question, e.g. a shorter "
           "period, you can get the rest.",
           "That was {shown} of {found} entries."),
}
_MORE_THAN = {"de": "mehr als", "en": "more than"}
_OVERFLOW_NOTICE = {
    "de": ("Ich konnte die Anfrage nicht vollständig auswerten, weil die Datenmenge für das Sprachmodell zu groß wurde.",
           "Das war zu viel Datenmenge für mich."),
    "en": ("I could not fully process the request because the amount of data became too large for the language model.",
           "That was too much data for me."),
}
_FOUND_LABEL = {"de": "Bisher ermittelt:", "en": "Found so far:"}
_NOTHING_FOUND = {"de": "Bisher konnte ich nichts ermitteln.", "en": "I could not find anything so far."}
_OVERFLOW_INCOMPLETE = {"de": "Die Antwort ist unvollständig.", "en": "This answer is incomplete."}
_OVERFLOW_RE = re.compile(r"context|n_ctx|token|too (long|large|many)|exceed", re.IGNORECASE)


def _notice(table: dict, lang: str, voice: bool) -> str:
    texts = table.get(lang) or table["de"]
    return texts[1] if voice else texts[0]


def _has_content(result: dict) -> bool:
    """A result with entries (or a result without a list): a later empty answer does not repair an incomplete one."""
    for key in ("results", "groups"):
        if key in result:
            return bool(result[key])
    return True


def _missing_notice(missing: dict[str, dict], lang: str, voice: bool) -> str:
    """The fixed notice for the tools whose results lack entries; numbers only for exactly one such tool (AK-20)."""
    if not missing:
        return ""
    info = next(iter(missing.values())) if len(missing) == 1 else {}
    shown, found = info.get("shown"), info.get("found")
    if isinstance(shown, int) and isinstance(found, int):
        found_text = f"{_MORE_THAN.get(lang, _MORE_THAN['de'])} {found}" if info.get("found_at_least") else str(found)
        return _notice(_MISSING_NOTICE, lang, voice).format(shown=shown, found=found_text)
    return _notice(_INCOMPLETE_NOTICE, lang, voice)


def _is_context_overflow(status: int, body: str) -> bool:
    """llama.cpp / OpenAI-compatible servers answer an oversized prompt with HTTP 400 (or 413) and a hint on
    the context / token limit."""
    return status in (400, 413) and bool(_OVERFLOW_RE.search(body or ""))


def _limit_result(text: str) -> tuple[str, bool]:
    """Cut a tool result to TOOL_RESULT_MAX_CHARS and mark it as cut (total length, shown length, note).
    A result exactly at the limit stays as it is."""
    if len(text) <= TOOL_RESULT_MAX_CHARS:
        return text, False
    shown = text[:TOOL_RESULT_MAX_CHARS]
    return json.dumps({
        "truncated": True, "total_chars": len(text), "shown_chars": len(shown),
        "note": "Result truncated, the data below is incomplete. Do not claim completeness; "
                "narrow the query (filters, date range, limit) if the missing part matters.",
        "partial_result": shown,
    }, ensure_ascii=False), True


async def _no_lines():
    return
    yield  # pragma: no cover  (makes this an async generator)


# Hard caps for user-visible tool status and summary strings.
TOOL_STATUS_MAX_LEN = 80
# PROJ-128: exact structured queries of alice-search-tools
ARCHIVE_QUERY_TOOLS = frozenset({
    "query_bookings", "query_statements", "query_invoices", "query_contracts", "query_securities", "query_documents",
})
TOOL_SUMMARY_MAX_LEN = 80
TOOL_ERROR_DETAIL_MAX_LEN = 60


class LinkStripper:
    """Reduces Markdown links `[text](url)` to `text` in a stream of text chunks (spoken answers contain no URLs,
    PROJ-132). An unfinished link at the end of a chunk is held back until it is complete or clearly no link."""
    _LINK = re.compile(r"\[([^\]\n]*)\]\([^)\s]*\)")
    _OPEN = re.compile(r"\[[^\]\n]*(\](\([^)\s]*)?)?$")
    MAX_HOLD = 300

    def __init__(self) -> None:
        self.buf = ""

    def feed(self, chunk: str) -> str:
        self.buf += chunk
        text = self._LINK.sub(lambda m: m.group(1), self.buf)
        m = self._OPEN.search(text)
        if m and len(text) - m.start() <= self.MAX_HOLD:
            self.buf = text[m.start():]
            return text[:m.start()]
        self.buf = ""
        return text

    def flush(self) -> str:
        out, self.buf = self.buf, ""
        return out


def wiki_page_ids(result: dict[str, Any]) -> list[str]:
    """Page ids a wiki tool delivered (search hits, the page read and the pages it links): the WebApp links
    `/wiki/<id>` in an answer only for these."""
    ids: list[str] = []
    for item in result.get("results") or []:
        if isinstance(item, dict) and item.get("id"):
            ids.append(str(item["id"]))
    if result.get("kind") == "wiki_page":
        for key in ("id", "merged_from"):
            if result.get(key):
                ids.append(str(result[key]))
        for link in (result.get("page_links") or []) + (result.get("linked_from") or []):
            if isinstance(link, dict):
                for k in ("target_id", "resolved_from", "id"):
                    if link.get(k) and not link.get("broken"):
                        ids.append(str(link[k]))
    return list(dict.fromkeys(ids))


def _sse(event: dict) -> bytes:
    return f"data: {json.dumps(event, ensure_ascii=False)}\n\n".encode("utf-8")


def _truncate(text: str, max_len: int) -> str:
    """Hard cap with ellipsis (single-char …)."""
    if not text:
        return ""
    text = text.strip()
    if len(text) <= max_len:
        return text
    # Reserve one char for the ellipsis.
    return text[: max_len - 1].rstrip() + "…"


def _build_tool_status(tool_name: str, args: dict[str, Any]) -> str:
    """
    Dynamic, user-friendly status text shown while a tool runs.
    Falls back to a generic "Führe {tool} aus…" for unknown tools.
    """
    if tool_name == "search_documents":
        query = str(args.get("query") or "").strip()
        if query:
            return _truncate(f"Suche nach '{query}'…", TOOL_STATUS_MAX_LEN)
        return "Suche in Dokumenten…"

    if tool_name == "search_emails":
        query = str(args.get("query") or "").strip()
        if query:
            return _truncate(f"Suche E-Mails nach '{query}'…", TOOL_STATUS_MAX_LEN)
        return "Suche in E-Mails…"

    if tool_name == "search_images":
        return "Suche in Bildern…"

    if tool_name == "get_source_details":
        source_id = str(args.get("source_id") or "").strip()
        if source_id:
            return _truncate(f"Lade Details zu {source_id}…", TOOL_STATUS_MAX_LEN)
        return "Lade Details…"

    if tool_name in ARCHIVE_QUERY_TOOLS:
        return "Werte Daten aus…" if args.get("mode") == "summary" else "Frage Daten ab…"

    if tool_name == "wiki_search":
        query = str(args.get("query") or "").strip()
        return _truncate(f"Suche im Wiki nach '{query}'…", TOOL_STATUS_MAX_LEN) if query else "Suche im Wiki…"

    if tool_name == "wiki_read_page":
        return "Lese Wiki-Seite…"

    if tool_name == "home_assistant":
        command = str(args.get("command") or "").strip()
        if command:
            return _truncate(f"Smart Home: {command}…", TOOL_STATUS_MAX_LEN)
        return "Steuere Smart Home…"

    if tool_name == "recall":
        query = str(args.get("query") or "").strip()
        if query:
            return _truncate(f"Erinnere mich an '{query}'…", TOOL_STATUS_MAX_LEN)
        return "Suche in Erinnerungen…"

    if calendar_tools.is_calendar_tool(tool_name):
        return _truncate(calendar_tools.tool_status(tool_name, args), TOOL_STATUS_MAX_LEN)

    if lists_tools.is_lists_tool(tool_name):
        return _truncate(lists_tools.tool_status(tool_name, args), TOOL_STATUS_MAX_LEN)

    if tool_name == "remember":
        key = str(args.get("key") or "").strip()
        value_raw = args.get("value")
        value = "" if value_raw is None else str(value_raw).strip()
        fact_raw = str(args.get("fact") or "").strip()
        if key and value:
            return _truncate(f"Merke: {key} = {value}…", TOOL_STATUS_MAX_LEN)
        if fact_raw:
            return _truncate(f"Merke: '{fact_raw}'…", TOOL_STATUS_MAX_LEN)
        return "Merke mir das…"

    return _truncate(f"Führe {tool_name} aus…", TOOL_STATUS_MAX_LEN)


def _result_count(result: dict[str, Any]) -> int | None:
    """Best-effort hit-count extraction from a tool result."""
    for key in ("count", "total", "n", "num_results"):
        v = result.get(key)
        if isinstance(v, int):
            return v
    for key in ("results", "hits", "documents", "items", "memories"):
        v = result.get(key)
        if isinstance(v, list):
            return len(v)
    return None


def _build_tool_summary(tool_name: str, ok: bool, result: dict[str, Any]) -> str:
    """
    Short German summary of the tool outcome, shown after tool_end.
    Returns "" if there's nothing useful to say.
    """
    if not ok:
        err = str(result.get("error") or "").strip()
        if err == "search_unavailable":
            return "Fehler: Suche nicht verfügbar"
        if err and err != "timeout":
            return _truncate(
                f"Fehler: {_truncate(err, TOOL_ERROR_DETAIL_MAX_LEN)}",
                TOOL_SUMMARY_MAX_LEN,
            )
        if err == "timeout":
            return "Fehler: Zeitüberschreitung"
        return "Fehler"

    if tool_name == "search_documents":
        n = _result_count(result)
        if n is None or n <= 0:
            return "Keine Dokumente gefunden"
        return f"{n} Dokument{'e' if n != 1 else ''} gefunden"

    if tool_name == "search_emails":
        n = _result_count(result)
        if n is None or n <= 0:
            return "Keine E-Mails gefunden"
        return f"{n} E-Mail{'s' if n != 1 else ''} gefunden"

    if tool_name == "search_images":
        n = _result_count(result)
        if n is None or n <= 0:
            return "Keine Bilder gefunden"
        return f"{n} Bild{'er' if n != 1 else ''} gefunden"

    if tool_name == "recall":
        n = _result_count(result)
        if n is None or n <= 0:
            return "Keine Erinnerungen gefunden"
        return f"{n} Erinnerung{'en' if n != 1 else ''} gefunden"

    if tool_name == "remember":
        return "Gespeichert"

    if tool_name == "home_assistant":
        return "Ausgeführt"

    if tool_name == "get_source_details":
        return "Geladen"

    if tool_name == "wiki_search":
        n = _result_count(result)
        return f"{n} Wiki-Seite{'n' if n != 1 else ''} gefunden" if n else "Keine Wiki-Seiten gefunden"

    if tool_name == "wiki_read_page":
        return "Geladen"

    if tool_name in ARCHIVE_QUERY_TOOLS:
        if result.get("mode") == "summary":
            return "Ausgewertet"
        n = _result_count(result)
        return f"{n} Einträge" if n else "Keine Einträge"

    if calendar_tools.is_calendar_tool(tool_name):
        return _truncate(calendar_tools.tool_summary(tool_name, result), TOOL_SUMMARY_MAX_LEN)

    if lists_tools.is_lists_tool(tool_name):
        return _truncate(lists_tools.tool_summary(tool_name, result), TOOL_SUMMARY_MAX_LEN)

    return ""


def _cloud_info(tool_name: str, mcp_view: Any) -> tuple[bool, str | None]:
    """PROJ-135: cloud marking of the registry entry / MCP server entry (read, never tool-specific)."""
    try:
        cloud, provider = mcp_view.cloud_info(tool_name) if mcp_view is not None else tools.REGISTRY.cloud_info(tool_name)
        return (cloud is True), (provider if isinstance(provider, str) and provider else None)
    except Exception:
        return False, None


def _merge_tool_call_delta(pending: list[dict], tc_delta: dict) -> None:
    """
    Accumulate an OpenAI streaming tool_call fragment into `pending`.

    Fragments are keyed by `index`; the first fragment for an index carries
    id/type/function.name, later fragments append to function.arguments.
    """
    idx = tc_delta.get("index", 0)
    while len(pending) <= idx:
        # Synthesise a stable id so the follow-up tool message can reference it
        # even if the backend omits ids in the stream.
        pending.append({
            "id": f"call_{len(pending)}",
            "type": "function",
            "function": {"name": "", "arguments": ""},
        })
    slot = pending[idx]
    if tc_delta.get("id"):
        slot["id"] = tc_delta["id"]
    fn = tc_delta.get("function") or {}
    if fn.get("name"):
        slot["function"]["name"] = fn["name"]
    if fn.get("arguments"):
        slot["function"]["arguments"] += fn["arguments"]


async def stream_chat(
    *,
    user_message: str,
    history: list[dict],
    system_prompt: str,
    user_id: str,
    anrede: str = "du",
    calendar: calendar_tools.CalendarTurn | None = None,
    lists: lists_tools.ListsTurn | None = None,
    archive_access: bool = False,
    strip_links: bool = False,
    role: str | None = None,
    lang: str = "de",
    reservation: Reservation | None = None,
    session_id: str | None = None,
    tool_log: list[dict] | None = None,
    exclude_tools: frozenset[str] = frozenset(),
) -> AsyncIterator[tuple[bytes, dict]]:
    """
    Yields (sse_bytes, side_effect_dict). side_effect_dict carries data the
    caller (main.py) needs after the stream ends:
        {"final_text": str, "tool_calls": [...], "usage": {...}}
    Only the LAST yield contains a meaningful side_effect.

    `calendar` (PROJ-87): when enabled, the calendar tools are offered and
    their calls are routed to alice-calendar instead of tools.execute_tool.
    `lists` (PROJ-106): the same for the lists tools / alice-lists.
    `archive_access` (PROJ-121): document / image / mail tools are offered
    and executed only when True (admin, haushalt).
    `strip_links` (PROJ-132): spoken answers (Voice PE) carry no URLs, a Markdown link is reduced to its text.
    `role` (PROJ-134): role of the user; decides which MCP servers' tools are offered and callable.
    `lang` (PROJ-134): language code of the user ("de"/"en") for fixed notices and MCP status texts.
    `reservation` (PROJ-154): reserves the LLM in the gateway with the first call; the caller releases it.
    `tool_log` (PROJ-135): list the caller keeps; every step is appended as it ends, so the steps survive a stream
    that is cut off (client gone) before the final side-effect dict.
    `exclude_tools` (PROJ-162): own tools not offered for this request (e.g. `home_assistant` for status questions).
    """
    # PROJ-121: archive tools only for admin / haushalt.
    base_tools = [t for t in tools.tool_schema(archive_access) if t["function"]["name"] not in exclude_tools]
    messages: list[dict] = [{"role": "system", "content": system_prompt}]
    messages.extend(history)
    messages.append({"role": "user", "content": user_message})

    accumulated_text = ""
    thinking_accumulator: list[str] = []
    tool_call_log: list[dict] = tool_log if tool_log is not None else []
    usage: dict[str, int] = {"prompt_tokens": 0, "completion_tokens": 0}
    rounds = 0
    thinking_start_sent = False
    # PROJ-87/106: set when a calendar/lists result was answered from a
    # template and no question is pending (the voice session may end).
    template_terminal = False
    stripper = LinkStripper() if strip_links else None
    voice = strip_links
    # PROJ-183: tools whose latest result lacks whole entries: {tool: {shown, found, found_at_least} or {}}
    missing: dict[str, dict] = {}
    overflow = False
    # PROJ-165: reason of the pending fallback round (set after a forced round without tool call); after one
    # fallback round no duty is set any more in this request.
    fallback_pending: str | None = None
    fallback_used = False
    found: list[str] = []
    # PROJ-151: search duty for questions about own data, references/sources of the hits
    search_allowed = archive_access and not (
        (lists is not None and lists.halt_tools) or (calendar is not None and calendar.halt_tools))
    # PROJ-190: requests for pictures go straight to the image search (first round, duty)
    image_mode = answer_quality.image_request(user_message, history) if search_allowed else None
    force_search = search_allowed and (image_mode is not None or answer_quality.needs_search(user_message)
                                       or (lists is not None and lists.intent == "archive"))
    # PROJ-188: one forced query of the tasks after an empty archive (only while the lists are usable)
    task_pending = bool(search_allowed and lists is not None and lists.enabled and lists.task_fallback)
    task_round_done = False
    answer_hint: str | None = None
    search_state = answer_quality.SearchState({t["function"]["name"] for t in base_tools}, image_mode)
    book = answer_quality.SourceBook()
    markers = answer_quality.MarkerFilter()
    terms = answer_quality.user_terms(user_message) if archive_access else []

    # PROJ-156: the LLM calls have no read timeout of their own: the wait in the gateway may be long, the
    # round watch (LLM_STALL_SECONDS) guards them instead.
    async with httpx.AsyncClient(timeout=OLLAMA_TIMEOUT_SECONDS) as client, httpx.AsyncClient(
            timeout=httpx.Timeout(OLLAMA_TIMEOUT_SECONDS, read=None)) as llm_client:
        watch = _RoundWatch(client, reservation, anrede)
        # PROJ-134: tools of the MCP servers this role may use (no network without configured servers)
        mcp = mcp_client.manager()
        mcp_view = None
        confirmed_tool = None
        if mcp.enabled:
            own = {t["function"]["name"] for t in base_tools} | {
                t["function"]["name"] for t in calendar_tools.schema() + lists_tools.schema()}
            # PROJ-150: a proposal of an earlier message lives on only if this message confirms it
            guard = None
            if session_id:
                mcp_guard.STORE.begin(user_id, session_id, user_message)
                guard = mcp_guard.GuardCtx(user_id, session_id, lang)
            mcp_view = await mcp.view(client, role, own, voice=voice, guard=guard)
            base_tools = base_tools + mcp_view.schemas
            rules = mcp_view.prompt_rules(lang) if mcp_view.schemas else ""
            if rules:
                messages[0]["content"] = f"{messages[0]['content']}\n\n{rules}"
            # PROJ-150: after "ja" to a preview the first round must repeat the write call (no free answer that
            # could claim success without it)
            confirmed = mcp_view.confirmed_call()
            if confirmed:
                confirmed_tool = confirmed[0]
                messages[0]["content"] += "\n\n" + mcp_guard.confirmed_hint(lang, *confirmed)
        while rounds <= MAX_TOOL_ROUNDS:
            rounds += 1
            watch.begin()
            payload: dict[str, Any] = {
                "model": CHAT_MODEL,
                "messages": messages,
                "stream": True,
                # OpenAI streaming only returns usage if we ask for it.
                "stream_options": {"include_usage": True},
                "max_tokens": LLM_MAX_TOKENS,
            }
            # PROJ-87/106: calendar / lists tools when permitted; such a request
            # forces a matching tool call in the first round (no invented results).
            round_tool_list, tool_choice = lists_tools.round_tools(base_tools, calendar, lists, rounds)
            duty = "none"
            if tool_choice == "required":
                duty = "lists" if (lists is not None and lists.enabled and lists.force_tool) else "calendar"
            # Last allowed round: no tools, so the model must answer from the
            # results so far — a tool call here would end the loop without any
            # reply (PROJ-99 BUG-4: Qwen3.8 chains search + several body fetches).
            # Without tools alone the model still wrote <tool_call> markup as plain
            # text, so it is also told explicitly (user role: Qwen templates only
            # accept a system message at the start).
            # PROJ-151: a question about own data starts with a search (and goes on searching the other stores
            # while nothing was found), enforced by tool_choice, not only by the prompt.
            if confirmed_tool and rounds == 1:
                round_tool_list = [t for t in base_tools if t["function"]["name"] == confirmed_tool]
                tool_choice = "required"
                duty = "confirmation"
            if force_search and not fallback_used and tool_choice != "required" and rounds <= MAX_TOOL_ROUNDS:
                available = {t["function"]["name"] for t in base_tools}
                names = (search_state.first_round_tools(available) if rounds == 1
                         else search_state.missing_tools(available))
                if names:
                    round_tool_list = [t for t in base_tools if t["function"]["name"] in names]
                    tool_choice = "required"
                    duty = "search"
                    payload["messages"] = messages + [{"role": "user", "content": SEARCH_ROUND_HINT}]
            task_round = False
            if (force_search and rounds > 1 and rounds <= MAX_TOOL_ROUNDS and tool_choice != "required"
                    and not search_state.found and not search_state.failed and search_state.searched
                    and not search_state.missing_tools({t["function"]["name"] for t in base_tools})):
                # the archive is searched completely and empty (EC-2: a failed search never gets here)
                if task_pending and not task_round_done and not lists.halt_tools:
                    task_round = task_round_done = True
                    round_tool_list = [t for t in lists_tools.schema() if t["function"]["name"] == "lists_query_items"]
                    tool_choice = "required"
                    duty = "tasks"
                    payload["messages"] = messages + [{"role": "user", "content": TASK_ROUND_HINT}]
                    answer_hint = TASK_ANSWER_HINT
                elif lists is not None and lists.lists_down and answer_hint is None:
                    answer_hint = LISTS_DOWN_HINT
            if answer_hint and not task_round and rounds <= MAX_TOOL_ROUNDS and tool_choice != "required":
                payload["messages"] = messages + [{"role": "user", "content": answer_hint}]
            fallback_round = fallback_pending is not None
            if fallback_round:
                # PROJ-165 AK-1: one fallback round — same messages, all tools of the role, no duty, no thinking
                fallback_used = True
                duty = "fallback"
                payload["messages"] = messages    # all tools again: no search round hint
                round_tool_list, tool_choice = lists_tools.round_tools(base_tools, calendar, lists, 2)
                if tool_choice == "required":
                    tool_choice = None
                if round_tool_list:
                    tool_choice = "auto"
            if rounds > MAX_TOOL_ROUNDS:
                round_tool_list, tool_choice = [], None
                payload["messages"] = messages + [{"role": "user", "content": FINAL_ROUND_HINT}]
            # In a forced tool round the reply comes from the tool result; text
            # the model writes before its call is dropped, not streamed / read
            # aloud (live: an invented reminder question before list_events).
            suppress_text = tool_choice == "required"
            if round_tool_list:
                payload["tools"] = round_tool_list
            if tool_choice:
                payload["tool_choice"] = tool_choice
            # PROJ-37: llama.cpp streams reasoning as delta.reasoning_content on
            # its own; when thinking is disabled we ask the chat template to skip
            # the phase entirely (qwen3 template honours enable_thinking).
            if not OLLAMA_THINK or fallback_round:
                payload["chat_template_kwargs"] = {"enable_thinking": False}

            pending_tool_calls: list[dict] = []
            assistant_chunk_text = ""
            done_flag = False
            degenerate = False
            finish_reason: str | None = None
            round_tokens: int | None = None
            fallback_pending = None
            try:
                stream_cm = llm_client.stream(
                    "POST",
                    CHAT_COMPLETIONS_URL,
                    json=payload,
                    headers=_auth_headers(reservation),
                )
                async for notice in watch.run(stream_cm.__aenter__()):
                    yield (notice, {})
                resp = watch.value
                watch.progress()
                try:
                    if resp.status_code != 200:
                        body = (await resp.aread()).decode("utf-8", errors="replace")[:500]
                        logger.error("LLM HTTP %s: %s", resp.status_code, body)
                        # PROJ-134: context overflow after tool results ends with an answer, not an error
                        if tool_call_log and _is_context_overflow(resp.status_code, body):
                            overflow = True
                        else:
                            yield (_sse({"type": "error", "message": f"LLM error {resp.status_code}"}), {})
                            return

                    lines = _no_lines() if overflow else resp.aiter_lines()
                    while True:
                        async for notice in watch.run(_next_line(lines)):
                            yield (notice, {})
                        line = watch.value
                        if line is _END:
                            break
                        if not line:
                            continue
                        # llama.cpp streams SSE frames: "data: {json}" / "data: [DONE]".
                        # Non-data lines (event:, comments, blanks) are skipped.
                        if not line.startswith("data:"):
                            continue
                        watch.progress()  # PROJ-156: data of the model counts as progress
                        data = line[len("data:"):].strip()
                        if not data:
                            continue
                        if data == "[DONE]":
                            done_flag = True
                            break
                        try:
                            chunk = json.loads(data)
                        except json.JSONDecodeError:
                            logger.warning("LLM non-JSON SSE data: %s", data[:200])
                            continue

                        # Usage arrives on a trailing chunk with an empty choices list.
                        chunk_usage = chunk.get("usage") or {}
                        if chunk_usage:
                            usage["prompt_tokens"] = int(chunk_usage.get("prompt_tokens") or usage["prompt_tokens"])
                            usage["completion_tokens"] = int(chunk_usage.get("completion_tokens") or usage["completion_tokens"])
                            round_tokens = int(chunk_usage.get("completion_tokens") or 0)

                        choices = chunk.get("choices") or []
                        if not choices:
                            continue
                        choice = choices[0]
                        delta = choice.get("delta") or {}

                        # PROJ-37: emit reasoning BEFORE content. Reasoning tokens are
                        # NEVER added to accumulated_text and NEVER counted in
                        # chat_tokens_total — flushed to the client and forgotten.
                        thinking = delta.get("reasoning_content") or delta.get("reasoning") or ""
                        if thinking:
                            thinking_accumulator.append(thinking)
                            if not thinking_start_sent:
                                thinking_start_sent = True
                                yield (_sse({"type": "thinking_start", "anrede": anrede}), {})
                            yield (_sse({"type": "thinking", "content": thinking}), {})

                        content = "" if suppress_text else (delta.get("content") or "")
                        if content:
                            content = markers.feed(content)
                        if content and stripper is not None:
                            content = stripper.feed(content)
                        if content:
                            assistant_chunk_text += content
                            accumulated_text += content
                            metrics.CHAT_TOKENS_TOTAL.inc()
                            yield (_sse({"type": "token", "content": content}), {})
                            if ("\n" in content or any(c in content for c in ".!?")) and \
                                    _is_degenerate(assistant_chunk_text):
                                logger.warning("LLM output repeats itself — stream stopped")
                                degenerate = True
                                break

                        # OpenAI streams tool_calls as fragments keyed by `index`.
                        for tc_delta in (delta.get("tool_calls") or []):
                            _merge_tool_call_delta(pending_tool_calls, tc_delta)

                        if choice.get("finish_reason"):
                            finish_reason = choice["finish_reason"]
                            done_flag = True
                            # don't break — a usage-only chunk may still follow
                finally:
                    await stream_cm.__aexit__(None, None, None)

            except _Stalled:
                # PROJ-156 AK-9/10/11: abort (the open call is closed in the finally above, so the gateway
                # frees the slot; the caller releases the reservation), tell the client, log and count it.
                waited = time.monotonic() - watch.started
                logger.warning(
                    "LLM round stalled: round=%s prompt_chars=%s waited_s=%.1f limit_s=%s",
                    rounds, len(json.dumps(payload.get("messages") or [], ensure_ascii=False)), waited, LLM_STALL_SECONDS)
                metrics.CHAT_LLM_STALLED_TOTAL.inc()
                yield (_sse({"type": "error", "message": _STALL_MESSAGE, "code": STALL_ERROR_CODE}), {})
                side = {"final_text": accumulated_text, "thinking_text": "".join(thinking_accumulator),
                        "tool_calls": tool_call_log, "usage": usage}
                yield (b"data: [DONE]\n\n", side)
                return
            except httpx.TimeoutException:
                logger.warning("LLM stream timed out after %ss", OLLAMA_TIMEOUT_SECONDS)
                yield (_sse({"type": "error", "message": "Zeitüberschreitung beim LLM."}), {})
                return
            except httpx.HTTPError as exc:
                logger.error("LLM HTTP error: %s", exc)
                yield (_sse({"type": "error", "message": "Verbindungsfehler zum LLM."}), {})
                return

            # PROJ-165 AK-14: one line per round, without user message and tool results
            logger.info(
                "LLM round: round=%s tool_choice=%s duty=%s tools=%s finish_reason=%s tokens=%s tool_called=%s",
                rounds, tool_choice or "none", duty, [t["function"]["name"] for t in round_tool_list],
                finish_reason, round_tokens, bool(pending_tool_calls))

            if overflow:
                break

            if not suppress_text:
                held = markers.flush()
                if held and stripper is not None:
                    held = stripper.feed(held)
                if held:
                    assistant_chunk_text += held
                    accumulated_text += held
                    yield (_sse({"type": "token", "content": held}), {})
            if stripper is not None:
                tail = "" if suppress_text else stripper.flush()
                if tail:
                    assistant_chunk_text += tail
                    accumulated_text += tail
                    yield (_sse({"type": "token", "content": tail}), {})
                stripper.buf = ""

            # Forced round without a tool call (should not happen with
            # tool_choice=required): its text was dropped — let an unforced
            # round answer instead of ending with an empty reply.
            if suppress_text and not pending_tool_calls and not degenerate:
                # PROJ-165: no repetition of the forced round — one fallback round instead
                fallback_pending = "length" if finish_reason == "length" else "no_tool_call"
                metrics.CHAT_LLM_FALLBACK_TOTAL.labels(reason=fallback_pending).inc()
                continue

            # PROJ-165 AK-6: the fallback round gave no answer either — abort, no further round
            if fallback_round and not pending_tool_calls and not degenerate and (
                    finish_reason == "length" or not assistant_chunk_text.strip()):
                logger.warning("LLM fallback round without answer: round=%s finish_reason=%s tokens=%s",
                               rounds, finish_reason, round_tokens)
                metrics.CHAT_LLM_FALLBACK_ABORTED_TOTAL.inc()
                yield (_sse({"type": "error", "code": NO_ANSWER_ERROR_CODE,
                             "message": _NO_ANSWER_MESSAGE.get(lang) or _NO_ANSWER_MESSAGE["de"]}), {})
                side = {"final_text": accumulated_text, "thinking_text": "".join(thinking_accumulator),
                        "tool_calls": tool_call_log, "usage": usage}
                yield (b"data: [DONE]\n\n", side)
                return

            # No tool calls → final answer (a degenerate stream never runs tools)
            if degenerate or not pending_tool_calls:
                # Append the assistant's full message to history (not strictly needed since
                # we exit the loop, but keeps semantics clean if extended later).
                if assistant_chunk_text:
                    messages.append({"role": "assistant", "content": assistant_chunk_text})
                break

            # Tool calls present — keep the partial assistant message + tool_calls
            assistant_msg: dict[str, Any] = {
                "role": "assistant",
                "content": assistant_chunk_text,
                "tool_calls": pending_tool_calls,
            }
            messages.append(assistant_msg)

            # Execute each tool, emit start/end events, append results
            # Several calendar/lists calls in one round (e.g. the model split
            # "Milch und Butter" itself) each get their sentence (QA BUG-1).
            template_replies: list[str] = []
            round_terminal = True
            for tc in pending_tool_calls:
                fn = (tc.get("function") or {})
                tool_name = fn.get("name") or "unknown"
                raw_args = fn.get("arguments")
                args_raw: str | None = None
                if isinstance(raw_args, str):
                    try:
                        args = json.loads(raw_args)
                    except Exception:
                        args = {}
                        args_raw = raw_args
                    if not isinstance(args, dict):
                        args = {}
                elif isinstance(raw_args, dict):
                    args = raw_args
                else:
                    args = {}

                # PROJ-37: dynamic status text built from the tool arguments.
                registry_status = tools.REGISTRY.status_text(tool_name, args) if not (
                    mcp_view and mcp_view.owns(tool_name)) else None
                if mcp_view and mcp_view.owns(tool_name):
                    status_text = _truncate(mcp_view.status(tool_name, lang), TOOL_STATUS_MAX_LEN)
                elif isinstance(registry_status, str):
                    status_text = _truncate(registry_status, TOOL_STATUS_MAX_LEN)
                else:
                    status_text = _build_tool_status(tool_name, args)
                query_hint = steps.sanitize_text(args.get("query") or args.get("command") or "")
                status_text = steps.sanitize_text(status_text)
                # PROJ-135: language-neutral step data (additive fields of the events)
                is_mcp = bool(mcp_view and mcp_view.owns(tool_name))
                step_id = tc.get("id") or "call_0"
                clean_args = steps.sanitize_args(args)
                status_key, status_params = steps.status_ref(tool_name, args)
                if is_mcp:
                    status_key = "mcp"
                    status_params = dict(zip(("server", "tool"), mcp_view.server_tool(tool_name)))
                elif isinstance(registry_status, str):
                    status_key = None       # own status text of a registry entry: shown as delivered
                status_params = steps.sanitize_params(status_params)
                cloud, provider = _cloud_info(tool_name, mcp_view if is_mcp else None)
                started_at = int(time.time() * 1000)
                t_start = time.monotonic()
                start_evt: dict[str, Any] = {
                    "type": "tool_start",
                    "tool": tool_name,
                    "status": status_text,
                    "query": query_hint,
                    "id": step_id,
                    "args": clean_args,
                    "status_key": status_key,
                    "status_params": status_params,
                    "origin": "mcp" if is_mcp else "own",
                    "cloud": cloud,
                    "started_at": started_at,
                }
                if provider:
                    start_evt["provider"] = provider
                if args_raw is not None:
                    start_evt["args_raw"] = steps.sanitize_raw(args_raw)
                yield (_sse(start_evt), {})

                if tool_name in exclude_tools:
                    # PROJ-162: never run a tool that was withheld, even if the model calls it anyway
                    result = {"error": "tool_not_available"}
                elif calendar_tools.is_calendar_tool(tool_name) and calendar is not None:
                    result = await calendar_tools.execute(tool_name, args, client, calendar)
                    # PROJ-87: phrase calendar outcomes from a template instead
                    # of another LLM round (short, never an invented success).
                    reply = calendar_replies.compose(result, calendar.lang, calendar.channel)
                    if reply is not None:
                        template_replies.append(reply)
                        round_terminal = round_terminal and calendar_replies.is_terminal(result)
                elif lists_tools.is_lists_tool(tool_name) and lists is not None:
                    result = await lists_tools.execute(tool_name, args, client, lists, calendar)
                    # PROJ-106: same template approach as the calendar.
                    reply = lists_replies.compose(result, lists.lang, lists.channel)
                    if reply is not None and not task_round:    # PROJ-188: the LLM words the task answer
                        template_replies.append(reply)
                        round_terminal = round_terminal and lists_replies.is_terminal(result)
                elif mcp_view and mcp_view.owns(tool_name):
                    result = await mcp_view.call(client, tool_name, args, TOOL_TIMEOUT_SECONDS)
                else:
                    result = await tools.execute_tool(tool_name, args, user_id, client,
                                                      archive_access=archive_access)
                if tool_name == answer_quality.IMAGE_TOOL and archive_access:
                    # PROJ-190: exactly one second try with the location as search text, notes for the LLM
                    retried = False
                    retry_args = answer_quality.image_retry_args(args, result)
                    if retry_args:
                        retry_result = await tools.execute_tool(
                            tool_name, retry_args, user_id, client, archive_access=archive_access)
                        if "error" not in retry_result and answer_quality.has_hits(retry_result):
                            result, retried = retry_result, True
                    answer_quality.annotate_image_result(result, retried=retried)
                    search_state.record(tool_name, result)
                if tool_name in answer_quality.SOURCE_TOOLS and "error" not in result:
                    # PROJ-151: also search with the user's own terms when the LLM paraphrased them
                    if (tool_name in answer_quality.TEXT_SEARCH_TOOLS and
                            answer_quality.terms_missing(str(args.get("query") or ""), terms)):
                        extra_result = await tools.execute_tool(
                            tool_name, {"query": " ".join(terms)}, user_id, client, archive_access=archive_access)
                        if "error" not in extra_result:
                            result = answer_quality.merge_results(result, extra_result, TOOL_RESULT_MAX_CHARS)
                    book.annotate(result)
                if tool_name in answer_quality.SOURCE_TOOLS:
                    search_state.record(tool_name, result)
                ok = "error" not in result
                outcome = (
                    "timeout" if result.get("error") == "timeout"
                    else ("success" if ok else "error")
                )
                metrics.TOOL_CALLS_TOTAL.labels(tool=tool_name, outcome=outcome).inc()

                duration = steps.duration_ms(t_start, time.monotonic())
                summary = _build_tool_summary(tool_name, ok, result)
                summary_key, summary_params = steps.summary_ref(tool_name, ok, result, summary)
                summary = steps.sanitize_text(summary) if summary else summary
                summary_params = steps.sanitize_params(summary_params)
                error_key, error_params = steps.error_ref(result) if not ok else (None, {})
                error_params = steps.sanitize_params(error_params)
                # PROJ-163: HA command rejected / not or only partly executed (display only, the LLM never sees it)
                outcome = steps.ha_outcome(result) if tool_name == "home_assistant" and ok else {}
                if outcome:
                    summary_key, summary_params = None, {}
                tool_call_log.append({
                    **outcome,
                    "v": steps.STEP_VERSION,
                    "id": step_id,
                    "tool": tool_name,
                    "origin": "mcp" if is_mcp else "own",
                    "arguments": clean_args,
                    **({"args_raw": steps.sanitize_raw(args_raw)} if args_raw is not None else {}),
                    "ok": ok,
                    "result_preview": _preview(result),
                    "started_at": started_at,
                    "duration_ms": duration,
                    "status_key": status_key,
                    "status_params": status_params,
                    "status_text": status_text,
                    "summary_key": summary_key,
                    "summary_params": summary_params,
                    "summary_text": summary,
                    "error_key": error_key,
                    "error_params": error_params,
                    "cloud": cloud,
                    "provider": provider,
                })

                # Strip internal debug/metadata keys before the LLM sees the
                # result — these contain raw Weaviate responses that the model
                # would otherwise count/summarise, causing discrepancies with
                # the filtered `results` array (PROJ-54 bug #2).
                _LLM_STRIP_KEYS = {"_debug", "_meta", "_raw"}
                result_for_llm = {k: v for k, v in result.items() if k not in _LLM_STRIP_KEYS}

                # Pass the result back to Ollama
                llm_content, was_cut = _limit_result(json.dumps(result_for_llm, ensure_ascii=False))
                if was_cut:  # fallback: the tool did not keep the limit itself (own tool) or cannot (MCP)
                    logger.warning("Tool result cut: tool=%s size=%d limit=%d origin=%s", tool_name,
                                   len(json.dumps(result_for_llm, ensure_ascii=False)), TOOL_RESULT_MAX_CHARS,
                                   "mcp" if is_mcp else "own")
                    missing[tool_name] = {}
                elif isinstance(result.get("incomplete"), dict):
                    # image hits get cards for all of them in the WebApp, nothing is missing there (AK-22)
                    if tool_name == "search_images" and not voice:
                        missing.pop(tool_name, None)
                    else:
                        missing[tool_name] = result["incomplete"]
                elif ok and _has_content(result):
                    missing.pop(tool_name, None)  # the same tool delivered completely afterwards (AK-18)
                tool_msg: dict[str, Any] = {
                    "role": "tool",
                    "name": tool_name,
                    "content": llm_content,
                    # OpenAI format requires tool_call_id; _merge_tool_call_delta
                    # guarantees a non-empty id.
                    "tool_call_id": tc.get("id") or "call_0",
                }
                messages.append(tool_msg)

                # PROJ-37: short German outcome summary in the tool_end event.
                end_evt: dict[str, Any] = {
                    "type": "tool_end",
                    "tool": tool_name,
                    "ok": ok,
                    "id": step_id,
                    "duration_ms": duration,
                    "summary_key": summary_key,
                    "summary_params": summary_params,
                    "error_key": error_key,
                    "error_params": error_params,
                    **outcome,
                }
                if summary:
                    end_evt["summary"] = summary
                found.append(f"{tool_name}: {summary}" if summary else tool_name)
                yield (_sse(end_evt), {})

                # PROJ-132: the pages a wiki tool delivered may be linked in the answer (WebApp only)
                if tool_name in tools.WIKI_TOOLS and not strip_links:
                    page_ids = wiki_page_ids(result)
                    if page_ids:
                        yield (_sse({"type": "wiki_pages", "ids": page_ids}), {})

                # PROJ-54/128: emit vision_results for hits of the document, mail and image search.
                vision_items = _extract_vision_results(result)
                if vision_items:
                    yield (_sse({"type": "vision_results", "results": vision_items}), {})

            if template_replies:
                template_reply = " ".join(dict.fromkeys(template_replies))
                template_terminal = round_terminal
                sep = "\n\n" if accumulated_text.strip() else ""
                accumulated_text += sep + template_reply
                messages.append({"role": "assistant", "content": template_reply})
                yield (_sse({"type": "token", "content": sep + template_reply}), {})
                break

            if not done_flag:
                # Some Ollama versions don't set done=true on the chunk that contains
                # tool_calls; loop again to let the model finish its turn.
                continue

            # done was true alongside tool_calls — still loop so the model can
            # produce its final answer using the tool result.
            continue

        # PROJ-134: fixed notices after the answer (never written by the LLM)
        extra = ""
        if overflow:
            sep = "\n\n" if accumulated_text.strip() else ""
            parts = [_notice(_OVERFLOW_NOTICE, lang, voice)]
            if not voice:
                parts.append(f"{_FOUND_LABEL.get(lang, _FOUND_LABEL['de'])} " + "; ".join(found)
                             if found else _NOTHING_FOUND.get(lang, _NOTHING_FOUND["de"]))
            parts.append(_OVERFLOW_INCOMPLETE.get(lang, _OVERFLOW_INCOMPLETE["de"]))
            extra = sep + " ".join(parts)
        elif missing:
            sep = "\n\n" if accumulated_text.strip() else ""
            extra = sep + _missing_notice(missing, lang, voice)
        # PROJ-151: sources line made by the system (not for speech): the references the LLM marked, else
        # the strongest hits of the tools used
        if not voice and book.by_ref:
            refs = [r for r in markers.used if r in book.by_ref] or book.top()
            line = book.line(refs, lang, links=True)
            if line:
                extra += ("\n\n" if (accumulated_text + extra).strip() else "") + line
        if extra:
            accumulated_text += extra
            yield (_sse({"type": "token", "content": extra}), {})

        # End of while loop — emit the done event with side-effect payload
        side = {
            "final_text": accumulated_text,
            "thinking_text": "".join(thinking_accumulator),
            "tool_calls": tool_call_log,
            "usage": usage,
        }
        # Signal conversation end for HA commands. The Wyoming voice path uses
        # this to close the session immediately after the TTS confirmation plays,
        # rather than waiting 6 s for the silence-detection turn.
        if template_terminal or any(tc.get("tool") == "home_assistant" for tc in tool_call_log):
            yield (_sse({"type": "conversation_end"}), {})
        yield (_sse({"type": "done", "usage": usage}), side)
        yield (b"data: [DONE]\n\n", {})


def _vision_meta(kind: str, doc_type: str, item: dict[str, Any]) -> dict[str, Any]:
    """Metadata keys of the cards (labels: i18n `vision.docMeta.<type>` / `vision.extraMeta`)."""
    meta: dict[str, Any] = {}
    if kind == "email":
        sender = item.get("from_name") or item.get("from_address")
        meta = {"sentAt": item.get("date"), "fromAddress": sender, "category": item.get("category")}
    elif kind == "image":
        place = ", ".join(str(v) for v in (item.get("city"), item.get("country")) if v)
        meta = {"date": item.get("taken"), "location": place or None, "district": item.get("district"),
                "camera_model": item.get("camera")}
    else:
        date_key, sender_key = {"Invoice": ("invoiceDate", "issuer"),
                                "BankStatement": ("statementDate", "bankName")}.get(doc_type, ("date", "sender"))
        meta = {date_key: item.get("document_date"), sender_key: item.get("sender"),
                "recipient": item.get("recipient")}
        if item.get("tags"):
            meta["tags"] = ", ".join(str(t) for t in item["tags"])
    return {k: v for k, v in meta.items() if v not in (None, "")}


def _extract_vision_results(result: dict[str, Any]) -> list[dict] | None:
    """
    PROJ-128: cards for the vision panel from the hits of the document, mail and image search
    (alice-search-tools). Every hit carries its source id; documents also the page of the best passage.
    Returns a list of VisionResult dicts, or None if the result has no such hits.
    """
    kind = result.get("kind")
    # PROJ-183: a tool that shortened its result keeps the complete hit list here (the model never sees `_meta`)
    full = (result.get("_meta") or {}).get("full_results") if isinstance(result.get("_meta"), dict) else None
    hits = full if isinstance(full, list) and full else result.get("results")
    if kind not in ("document", "email", "image") or not isinstance(hits, list) or not hits:
        return None

    vision: list[dict] = []
    for item in hits:
        if not isinstance(item, dict) or not item.get("source_id"):
            continue
        doc_type = {"email": "Email", "image": "Image"}.get(kind) or str(item.get("doc_type") or "Document")
        entry = {
            "source_id": str(item["source_id"]),
            "kind": kind,
            "document_type": doc_type,
            "filename": str(item.get("title") or ""),
            "metadata": _vision_meta(kind, doc_type, item),
            "summary": str(item.get("summary") or item.get("description") or "") or None,
        }
        if item.get("page"):
            entry["page"] = str(item["page"])
            entry["page_type"] = str(item.get("page_type") or "Seite")
        vision.append(entry)

    return vision if vision else None


def _preview(value: Any, maxlen: int = 300) -> Any:
    """Compact preview suitable for storing in alice.messages.tool_results."""
    try:
        s = json.dumps(value, ensure_ascii=False)
    except Exception:
        s = str(value)
    return s[:maxlen]
