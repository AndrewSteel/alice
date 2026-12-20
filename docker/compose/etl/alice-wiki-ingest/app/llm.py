"""Client for alice-llm-gateway (OpenAI compatible /v1/chat/completions, PROJ-111).

Only through the gateway with an own key of the background tier (AK-32); thinking is off."""
from __future__ import annotations

import json
import re

import httpx


class LlmUnavailable(Exception):
    """Gateway not reachable or overloaded: release the work without a failed attempt (AK-40)."""

    def __init__(self, message: str, key_rejected: bool = False):
        super().__init__(message)
        self.key_rejected = key_rejected


class Preempted(Exception):
    """The gateway aborted the request for a chat reservation (PROJ-154): hand the work back without a
    failed attempt and without a pause."""


class LlmTimeout(Exception):
    """The call took longer than the time limit: a failed attempt with backoff (AK-41)."""


class LlmError(Exception):
    """The gateway rejected this request (e.g. 400)."""


class ContextOverflow(LlmError):
    """The gateway says the request exceeds the context window (AK-64): make it smaller and ask again."""


class InvalidAnswer(Exception):
    """The answer is not usable (no JSON, wrong shape)."""


_THINK = re.compile(r"<think>.*?</think>", re.S | re.I)
_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.I)


def parse_json(text: str) -> dict:
    text = _FENCE.sub("", _THINK.sub("", text or "").strip()).strip()
    try:
        value = json.loads(text)
    except ValueError:
        start, end = text.find("{"), text.rfind("}")
        if start < 0 or end <= start:
            raise InvalidAnswer("kein gültiges JSON") from None
        try:
            value = json.loads(text[start:end + 1])
        except ValueError:
            raise InvalidAnswer("kein gültiges JSON") from None
    if not isinstance(value, dict):
        raise InvalidAnswer("Antwort ist kein JSON-Objekt")
    return value


class LlmClient:
    def __init__(self, base_url: str, key: str, model: str, timeout: float, max_tokens: int,
                 client: httpx.AsyncClient | None = None):
        self.model = model
        self.max_tokens = max_tokens
        self.headers = {"Authorization": f"Bearer {key}"} if key else {}
        self.http = client or httpx.AsyncClient(base_url=base_url, timeout=timeout)
        self.calls = 0

    async def close(self) -> None:
        await self.http.aclose()

    async def chat(self, system: str, user: str) -> str:
        body = {"messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                "temperature": 0.1, "max_tokens": self.max_tokens, "stream": False,
                "response_format": {"type": "json_object"},
                # hybrid-thinking models would block the single GPU slot for minutes (AK-32)
                "chat_template_kwargs": {"enable_thinking": False}}
        if self.model:
            body["model"] = self.model
        self.calls += 1
        try:
            r = await self.http.post("/v1/chat/completions", json=body, headers=self.headers)
        except httpx.TimeoutException as exc:
            raise LlmTimeout(f"Zeitüberschreitung beim LLM-Aufruf ({exc.__class__.__name__})") from exc
        except httpx.TransportError as exc:
            raise LlmUnavailable(f"LLM-Gateway nicht erreichbar ({exc.__class__.__name__})") from exc
        if r.status_code == 503 and r.headers.get("x-alice-preempted") == "1":
            raise Preempted("LLM-Gateway hat die Anfrage für den Chat abgebrochen")
        if r.status_code in (401, 403):
            raise LlmUnavailable(f"LLM-Gateway lehnt den Schlüssel ab ({r.status_code})", key_rejected=True)
        if r.status_code >= 400 and re.search(r"exceeds the available context size|context (length|size)",
                                              r.text, re.I):
            raise ContextOverflow(f"Kontextüberlauf beim LLM ({r.status_code}): {r.text[:300]}")
        if r.status_code == 504:
            raise LlmTimeout("Zeitüberschreitung beim LLM (Gateway 504)")
        if r.status_code == 429 or r.status_code >= 500:
            raise LlmUnavailable(f"LLM-Gateway antwortet {r.status_code}")
        if r.status_code >= 400:
            raise LlmError(f"LLM-Gateway lehnt die Anfrage ab ({r.status_code}): {r.text[:300]}")
        try:
            return r.json()["choices"][0]["message"]["content"] or ""
        except (ValueError, KeyError, IndexError, TypeError):
            raise InvalidAnswer("Antwort des Gateways ohne Inhalt") from None

    async def ask(self, system: str, user: str) -> dict:
        """One call plus a second one if the answer is not JSON."""
        last = None
        for _ in range(2):
            try:
                return parse_json(await self.chat(system, user))
            except InvalidAnswer as exc:
                last = exc
        raise last
