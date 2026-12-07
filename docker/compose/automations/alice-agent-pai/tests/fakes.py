"""Fakes for the prototype tests: OpenAI-compatible LLM, tool services (PROJ-128/132/calendar) and `claude`.

The fake LLM is deterministic: per question a short script decides the next tool call from the messages so far
(the tool results of earlier steps are read back from the conversation), then answers. No real LLM, no real services.
"""
from __future__ import annotations

import json
import os
import stat
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

CORPUS = json.load(open(os.path.join(os.path.dirname(__file__), "..", "..", "alice-agent-eval", "corpus", "corpus.json"),
                        encoding="utf-8"))


RANGES = ["today", "tomorrow", "day_after_tomorrow", "this_week", "next_week", "date", "next"]


class _Server:
    def __init__(self, handler_cls):
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), handler_cls)
        self.srv.owner = self
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()


def _json(handler, status, body):
    raw = json.dumps(body).encode()
    handler.send_response(status)
    handler.send_header("content-type", "application/json")
    handler.send_header("content-length", str(len(raw)))
    handler.end_headers()
    handler.wfile.write(raw)


# --------------------------------------------------------------------------- tool services
class _ToolHandler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("content-length", 0))) or b"{}")
        owner: MockTools = self.server.owner
        tool = self.path.rsplit("/", 1)[-1]
        owner.requests.append({"tool": tool, "body": body, "auth": self.headers.get("authorization")})
        if owner.down:
            return _json(self, 503, {"error": "down"})
        _json(self, 200, owner.run(tool, body))


class MockTools(_Server):
    """One server plays alice-search-tools, alice-wiki-view and alice-calendar (same URL, tools differ by name)."""

    def __init__(self):
        self.requests: list = []
        self.down = False
        self.extra_securities: list = []     # more rows for query_securities (tests)
        super().__init__(_ToolHandler)

    def run(self, tool: str, body: dict) -> dict:
        args = body.get("arguments") or body.get("args") or {}
        q = str(args.get("query") or args.get("security") or "").lower()
        words = [w for w in q.replace(",", " ").split() if len(w) > 2]

        def hit(text):
            return any(w in text.lower() for w in words)
        if tool == "search_documents":
            res = [{"source_id": d["source_id"], "kind": "document", "title": d["title"], "text": d["text"]}
                   for d in CORPUS["documents"] if hit(d["title"] + d["text"])]
            return {"kind": "document", "results": res}
        if tool == "search_emails":
            res = [{"source_id": m["source_id"], "kind": "email", "title": m["title"], "text": m["text"]}
                   for m in CORPUS["emails"] if hit(m["title"] + m["text"])]
            return {"kind": "email", "results": res}
        if tool == "query_securities":
            res = [{"source_id": d["source_id"], "title": d["title"], "isin": d["isin"], "quantity": d["quantity"],
                    "amount": d["amount"], "security_name": d["security_name"]}
                   for d in CORPUS["documents"] if d.get("isin")] + self.extra_securities
            return {"mode": "list", "results": res}
        if tool == "query_invoices":      # a result far beyond any context window (AK-26)
            return {"mode": "list", "results": [{"source_id": f"inv{i:09d}", "title": f"Rechnung {i}", "text": "x" * 200}
                                                for i in range(2000)]}
        if tool == "wiki_search":
            return {"results": [{"id": p["id"], "type": p["type"], "title": p["title"]}
                                for p in CORPUS["wiki"] if hit(p["title"] + p["text"])]}
        if tool == "wiki_read_page":
            p = next((p for p in CORPUS["wiki"] if p["id"] == args.get("page_id")), None)
            return {"kind": "wiki_page", **p} if p else {"error": "not_found", "message": "Seite nicht gefunden"}
        if tool == "list_events":
            if args.get("range") not in RANGES:
                return {"error": "invalid_range", "message": f"range muss einer von {RANGES} sein"}
            return {"status": "ok", "range": args["range"], "events": CORPUS["calendar"]}
        return {"error": "unknown_tool", "message": tool}


# --------------------------------------------------------------------------- fake LLM
def _tool_results(messages):
    return [json.loads(m["content"]) for m in messages if m["role"] == "tool"]


def decide(question: str, messages: list):
    """Returns ("calls", [(name, args), ...]) or ("answer", text)."""
    results = _tool_results(messages)
    n = len(results)
    q = question.lower()
    if "stromrechnung" in q and "kaltmiete" not in q:
        if n == 0:
            return "calls", [("search_documents", {"query": "Stromrechnung 2024"})]
        return "answer", "Die Stromrechnung 2024 betrug 123,45 EUR (Quelle: Stromrechnung Stadtwerke Musterstadt 2024)."
    if "kuendigungsfrist" in q:
        if n == 0:
            return "calls", [("search_documents", {"query": "Mietvertrag Kuendigungsfrist"})]
        return "answer", "Die Kuendigungsfrist betraegt 3 Monate (Quelle: Mietvertrag Musterweg 5)."
    if "inspektionstermin" in q:
        if n == 0:
            return "calls", [("search_emails", {"query": "Inspektionstermin Werkstatt"})]
        return "answer", "Der Termin ist am 14.03. um 9 Uhr (Quelle: Mail Autohaus Beispiel: Inspektionstermin)."
    if "vermieterin" in q:
        if n == 0:
            return "calls", [("wiki_search", {"query": "Vermieter Musterweg"})]
        if n == 1:
            return "calls", [("wiki_read_page", {"page_id": results[0]["results"][0]["id"]})]
        return "answer", "Vermieterin ist Frau Beispiel (Quelle: Mietwohnung Musterweg)."
    if "termine" in q or "kalender" in q:
        if n == 0:
            rng = ("day_after_tomorrow" if "übermorgen" in q else "tomorrow" if "morgen" in q
                   else "next_week" if "nächste woche" in q else "this_week")
            return "calls", [("calendar_list_events", {"range": rng})]
        ev = results[0]["events"][0]
        return "answer", f"Du hast den Termin {ev['title']} (Kalender)."
    if "alle rechnungen" in q:
        if n == 0:
            return "calls", [("query_invoices", {"mode": "list"})]
        return "answer", "Das sind alle Rechnungen."
    if "depot" in q:
        if n == 0:
            return "calls", [("query_securities", {"mode": "list", "depot": "Testbank"})]
        rows = results[0]["results"]
        if n == 1:   # one cloud call per ISIN, in one step
            return "calls", [("cloud_research_price", {"isin": r["isin"]}) for r in rows]
        prices = {r["isin"]: r.get("price") for r in results[1:1 + len(rows)] if "price" in r}
        if n == 1 + len(rows):
            pos = [{"isin": r["isin"], "quantity": r["quantity"], "price": prices[r["isin"]]}
                   for r in rows if r["isin"] in prices]
            if pos:
                return "calls", [("calculate_value", {"positions": pos})]
        missing = [r for r in rows if r["isin"] not in prices]
        if not prices:
            held = ", ".join(f"{r['quantity']} Stueck {r['security_name']}" for r in rows)
            return "answer", f"Bestand laut Wertpapierabrechnungen: {held}. Der aktuelle Kurs konnte nicht ermittelt werden."
        lines = "; ".join(f"{p['quantity']} Stueck {p['isin']} zu {p['price']} = {p['value']:.2f} EUR"
                          for p in results[-1]["positions"])
        return "answer", (f"{lines}. Der Depotwert bei der Testbank betraegt {results[-1]['total']:.2f} EUR "
                          "(Quelle: Wertpapierabrechnung Testbank).")
    return "answer", "Dazu kann ich nichts sagen."


class _LLMHandler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("content-length", 0))) or b"{}")
        owner: FakeLLM = self.server.owner
        owner.requests.append({"body": body, "auth": self.headers.get("authorization")})
        msgs = body["messages"]
        if owner.max_chars and sum(len(json.dumps(m)) for m in msgs) > owner.max_chars:
            return _json(self, 400, {"error": {"message": "This model's maximum context length is 32768 tokens. "
                                              "However, your messages resulted in too many tokens.",
                                              "type": "invalid_request_error", "code": "context_length_exceeded"}})
        question = next(m["content"] for m in reversed(msgs) if m["role"] == "user")
        if isinstance(question, list):
            question = " ".join(p.get("text", "") for p in question)
        kind, payload = decide(question, msgs)
        if kind == "calls":
            n = len([m for m in msgs if m["role"] == "tool"])
            message = {"role": "assistant", "content": None, "tool_calls": [
                {"id": f"call_{n}_{i}", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}
                for i, (name, args) in enumerate(payload)]}
            finish = "tool_calls"
        else:
            message, finish = {"role": "assistant", "content": payload}, "stop"
        _json(self, 200, {"id": "fake", "object": "chat.completion", "created": 0, "model": body.get("model", "fake"),
                          "choices": [{"index": 0, "message": message, "finish_reason": finish}],
                          "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}})


class FakeLLM(_Server):
    def __init__(self):
        self.requests: list = []
        self.max_chars = 0      # >0: refuse larger requests with a context error
        super().__init__(_LLMHandler)

    @property
    def base_url(self):
        return self.url + "/v1"


# --------------------------------------------------------------------------- fake claude
def make_fake_claude(directory, mode: str = "ok") -> tuple[str, str]:
    """Writes an executable fake `claude`; returns (path, log file). It logs its complete argv.
    mode: ok (price from the corpus) | nothing (KEIN KURS) | fail (exit 1)."""
    log = os.path.join(directory, "claude.log")
    path = os.path.join(directory, "claude")
    prices = json.dumps(CORPUS["fake_prices"])
    with open(path, "w") as f:
        f.write(f"""#!/usr/bin/env python3
import json, re, sys
open({log!r}, "a").write(json.dumps(sys.argv[1:]) + "\\n")
mode = {mode!r}
if mode == "fail":
    sys.exit(1)
isin = re.search(r"ISIN ([A-Z0-9]{{12}})", " ".join(sys.argv[1:]))
price = {prices}.get(isin.group(1) if isin else "")
print("KEIN KURS" if mode == "nothing" or price is None else f"KURS={{price}} WAEHRUNG=EUR")
""")
    os.chmod(path, os.stat(path).st_mode | stat.S_IEXEC)
    return path, log
