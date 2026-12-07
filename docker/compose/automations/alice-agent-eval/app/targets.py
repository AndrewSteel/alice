"""Targets of the measurement: a prototype endpoint (POST /ask) or alice-chat-stream (SSE, POST /api/stream/chat)."""
from __future__ import annotations

import json
import uuid

import httpx

from .catalog import Answer


class TargetError(Exception):
    pass


class PrototypeTarget:
    """Internal endpoint of the prototypes: {"question"} -> {"answer", "sources", "tool_calls", ...}."""

    def __init__(self, url: str, timeout: float, client: httpx.Client | None = None):
        self.url = url.rstrip("/") + "/ask"
        self.timeout = timeout
        self.http = client or httpx.Client()

    def ask(self, question: str) -> Answer:
        try:
            r = self.http.post(self.url, json={"question": question}, timeout=self.timeout)
        except httpx.HTTPError as exc:
            raise TargetError(f"{exc.__class__.__name__}: {exc}") from exc
        if r.status_code >= 400:
            raise TargetError(f"HTTP {r.status_code}")
        try:
            body = r.json()
        except ValueError as exc:
            raise TargetError("Antwort ist kein JSON") from exc
        if not isinstance(body, dict) or not isinstance(body.get("answer"), str):
            raise TargetError("Antwort ohne Feld 'answer'")
        sources: list[str] = []
        for s in body.get("sources") or []:
            if isinstance(s, dict):
                sources += [str(s[k]) for k in ("id", "title") if s.get(k)]
            elif isinstance(s, str):
                sources.append(s)
        calls = [c for c in body.get("tool_calls") or [] if isinstance(c, dict)]
        return Answer(body["answer"], sources, calls)


class ChatStreamTarget:
    """alice-chat-stream: reads the complete SSE stream. Only `token` events form the answer (thinking tokens do not).
    Tool calls: the stream delivers tool name, query hint, outcome and summary, not arguments or results."""

    def __init__(self, url: str, token: str, timeout: float, client: httpx.Client | None = None,
                 path: str = "/api/stream/chat"):
        self.url = url.rstrip("/") + path
        self.token = token
        self.timeout = timeout
        self.http = client or httpx.Client()

    def ask(self, question: str) -> Answer:
        body = {"session_id": str(uuid.uuid4()), "content": question}
        headers = {"Authorization": f"Bearer {self.token}"}
        text: list[str] = []
        sources: list[str] = []
        calls: list[dict] = []
        try:
            with self.http.stream("POST", self.url, json=body, headers=headers, timeout=self.timeout) as r:
                if r.status_code >= 400:
                    raise TargetError(f"HTTP {r.status_code}")
                for line in r.iter_lines():
                    if not line.startswith("data:"):
                        continue
                    payload = line[5:].strip()
                    if payload == "[DONE]":
                        break
                    try:
                        evt = json.loads(payload)
                    except ValueError:
                        continue
                    kind = evt.get("type")
                    if kind == "token":
                        text.append(str(evt.get("content") or ""))
                    elif kind == "error":
                        raise TargetError(str(evt.get("message") or "Fehler im Stream"))
                    elif kind == "tool_start":
                        calls.append({"name": evt.get("tool"), "query": evt.get("query"), "status": evt.get("status")})
                    elif kind == "tool_end":
                        call = next((c for c in reversed(calls) if c["name"] == evt.get("tool") and "ok" not in c),
                                    None)
                        if call is not None:
                            call.update(ok=evt.get("ok"), summary=evt.get("summary"))
                    elif kind == "vision_results":
                        for item in evt.get("results") or []:
                            sources += [str(item[k]) for k in ("source_id", "filename") if item.get(k)]
                    elif kind == "wiki_pages":
                        sources += [str(i) for i in evt.get("ids") or []]
        except httpx.HTTPError as exc:
            raise TargetError(f"{exc.__class__.__name__}: {exc}") from exc
        return Answer("".join(text), sources, calls)
