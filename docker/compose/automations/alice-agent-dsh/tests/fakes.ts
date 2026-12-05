// Fakes for the prototype tests: OpenAI-compatible LLM (streaming and not), tool services (PROJ-128/132/calendar)
// and `claude`. The fake LLM is deterministic: per question a short script decides the next tool call from the
// messages so far (tool results of earlier steps are read back from the conversation), then answers.
import { createServer, type Server } from "node:http";
import { chmodSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import type { AddressInfo } from "node:net";

export const CORPUS = JSON.parse(readFileSync(
  new URL("../../alice-agent-eval/corpus/corpus.json", import.meta.url), "utf-8"));

export interface Fake { url: string; requests: any[]; close(): Promise<void>; [k: string]: any }

async function listen(handler: (req: any, body: any, res: any) => void): Promise<{ server: Server; url: string; requests: any[] }> {
  const requests: any[] = [];
  const server = createServer((req, res) => {
    let raw = "";
    req.on("data", (d) => (raw += d));
    req.on("end", () => {
      const body = raw ? JSON.parse(raw) : {};
      requests.push({ path: req.url, method: req.method, headers: req.headers, body });
      handler(req, body, res);
    });
  });
  await new Promise<void>((r) => server.listen(0, "127.0.0.1", r));
  return { server, url: `http://127.0.0.1:${(server.address() as AddressInfo).port}`, requests };
}
const sendJson = (res: any, status: number, body: unknown) => {
  res.writeHead(status, { "content-type": "application/json" });
  res.end(JSON.stringify(body));
};
const closer = (server: Server) => () => new Promise<void>((r) => { server.closeAllConnections(); server.close(() => r()); });

// ------------------------------------------------------------------ tool services
export async function mockTools(): Promise<Fake> {
  const state = { down: false };
  const run = (tool: string, body: any) => {
    const args = body.arguments ?? body.args ?? {};
    const q = String(args.query ?? args.security ?? "").toLowerCase();
    const words = q.replace(/,/g, " ").split(/\s+/).filter((w) => w.length > 2);
    const hit = (t: string) => words.some((w) => t.toLowerCase().includes(w));
    if (tool === "search_documents") {
      return { kind: "document", results: CORPUS.documents.filter((d: any) => hit(d.title + d.text))
        .map((d: any) => ({ source_id: d.source_id, kind: "document", title: d.title, text: d.text })) };
    }
    if (tool === "search_emails") {
      return { kind: "email", results: CORPUS.emails.filter((m: any) => hit(m.title + m.text))
        .map((m: any) => ({ source_id: m.source_id, kind: "email", title: m.title, text: m.text })) };
    }
    if (tool === "query_securities") {
      return { mode: "list", results: CORPUS.documents.filter((d: any) => d.isin).map((d: any) => ({
        source_id: d.source_id, title: d.title, isin: d.isin, quantity: d.quantity, amount: d.amount,
        security_name: d.security_name })) };
    }
    if (tool === "wiki_search") {
      return { results: CORPUS.wiki.filter((p: any) => hit(p.title + p.text))
        .map((p: any) => ({ id: p.id, type: p.type, title: p.title })) };
    }
    if (tool === "wiki_read_page") {
      const p = CORPUS.wiki.find((p: any) => p.id === args.page_id);
      return p ? { kind: "wiki_page", ...p } : { error: "not_found", message: "Seite nicht gefunden" };
    }
    if (tool === "list_events") return { status: "ok", events: CORPUS.calendar };
    return { error: "unknown_tool", message: tool };
  };
  const { server, url, requests } = await listen((req, body, res) => {
    if (state.down) return sendJson(res, 503, { error: "down" });
    sendJson(res, 200, run(String(req.url).split("/").pop()!, body));
  });
  return { url, requests, state, close: closer(server) };
}

// ------------------------------------------------------------------ fake LLM
type Decision = { calls: Array<[string, any]> } | { answer: string };
const toolResults = (messages: any[]) => messages.filter((m) => m.role === "tool").map((m) => {
  const c = typeof m.content === "string" ? m.content : (m.content ?? []).map((p: any) => p.text ?? "").join("");
  try { return JSON.parse(c); } catch { return { raw: c }; }
});

export function decide(question: string, messages: any[]): Decision {
  const results = toolResults(messages);
  const n = results.length;
  const q = question.toLowerCase();
  if (q.includes("stromrechnung") && !q.includes("kaltmiete")) {
    if (n === 0) return { calls: [["search_documents", { query: "Stromrechnung 2024" }]] };
    return { answer: "Die Stromrechnung 2024 betrug 123,45 EUR (Quelle: Stromrechnung Stadtwerke Musterstadt 2024)." };
  }
  if (q.includes("kuendigungsfrist")) {
    if (n === 0) return { calls: [["search_documents", { query: "Mietvertrag Kuendigungsfrist" }]] };
    return { answer: "Die Kuendigungsfrist betraegt 3 Monate (Quelle: Mietvertrag Musterweg 5)." };
  }
  if (q.includes("inspektionstermin")) {
    if (n === 0) return { calls: [["search_emails", { query: "Inspektionstermin Werkstatt" }]] };
    return { answer: "Der Termin ist am 14.03. um 9 Uhr (Quelle: Mail Autohaus Beispiel: Inspektionstermin)." };
  }
  if (q.includes("vermieterin")) {
    if (n === 0) return { calls: [["wiki_search", { query: "Vermieter Musterweg" }]] };
    if (n === 1) return { calls: [["wiki_read_page", { page_id: results[0].results[0].id }]] };
    return { answer: "Vermieterin ist Frau Beispiel (Quelle: Mietwohnung Musterweg)." };
  }
  if (q.includes("termine") || q.includes("kalender")) {
    if (n === 0) return { calls: [["calendar_list_events", { range: "week" }]] };
    return { answer: `Du hast den Termin ${results[0].events[0].title} (Kalender).` };
  }
  if (q.includes("depot")) {
    if (n === 0) return { calls: [["query_securities", { mode: "list", depot: "Testbank" }]] };
    const rows = results[0].results;
    if (n === 1) return { calls: rows.map((r: any) => ["cloud_research_price", { isin: r.isin }]) };
    const prices: Record<string, number> = {};
    for (const r of results.slice(1, 1 + rows.length)) if (r.price !== undefined) prices[r.isin] = r.price;
    if (n === 1 + rows.length) {
      const pos = rows.filter((r: any) => r.isin in prices).map((r: any) => ({ isin: r.isin, quantity: r.quantity, price: prices[r.isin] }));
      if (pos.length) return { calls: [["calculate_value", { positions: pos }]] };
    }
    if (!Object.keys(prices).length) {
      const held = rows.map((r: any) => `${r.quantity} Stueck ${r.security_name}`).join(", ");
      return { answer: `Bestand laut Wertpapierabrechnungen: ${held}. Der aktuelle Kurs konnte nicht ermittelt werden.` };
    }
    return { answer: `Der Depotwert bei der Testbank betraegt ${results[results.length - 1].total.toFixed(2)} EUR (Quelle: Wertpapierabrechnung Testbank).` };
  }
  return { answer: "Dazu kann ich nichts sagen." };
}

export async function fakeLlm(): Promise<Fake> {
  const { server, url, requests } = await listen((req, body, res) => {
    if (String(req.url).endsWith("/models")) return sendJson(res, 200, { data: [{ id: body.model ?? "fake" }] });
    const msgs: any[] = body.messages ?? [];
    // the harness appends a <system-reminder> user message: the question is the first user message
    const last = msgs.find((m) => m.role === "user");
    const question = typeof last?.content === "string" ? last.content
      : (last?.content ?? []).map((p: any) => p.text ?? "").join(" ");
    const names: string[] = (body.tools ?? []).map((t: any) => t.function.name);
    const real = (plain: string) => names.find((n) => n === plain || n.endsWith(`__${plain}`)) ?? plain;
    const d = decide(question, msgs);
    const nTool = msgs.filter((m) => m.role === "tool").length;
    const message: any = "calls" in d
      ? { role: "assistant", content: null, tool_calls: d.calls.map(([name, args], i) => ({
          index: i, id: `call_${nTool}_${i}`, type: "function", function: { name: real(name), arguments: JSON.stringify(args) } })) }
      : { role: "assistant", content: d.answer };
    const finish = "calls" in d ? "tool_calls" : "stop";
    if (body.stream) {
      res.writeHead(200, { "content-type": "text/event-stream" });
      const chunk = (delta: any, fin: string | null = null) => res.write(`data: ${JSON.stringify({
        id: "fake", object: "chat.completion.chunk", created: 0, model: body.model ?? "fake",
        choices: [{ index: 0, delta, finish_reason: fin }] })}\n\n`);
      chunk({ role: "assistant", content: message.content ?? "" });
      if (message.tool_calls) chunk({ tool_calls: message.tool_calls });
      chunk({}, finish);
      if (body.stream_options?.include_usage) {
        res.write(`data: ${JSON.stringify({ id: "fake", object: "chat.completion.chunk", created: 0, model: "fake",
          choices: [], usage: { prompt_tokens: 1, completion_tokens: 1, total_tokens: 2 } })}\n\n`);
      }
      res.write("data: [DONE]\n\n");
      return res.end();
    }
    sendJson(res, 200, { id: "fake", object: "chat.completion", created: 0, model: body.model ?? "fake",
      choices: [{ index: 0, message, finish_reason: finish }], usage: { prompt_tokens: 1, completion_tokens: 1, total_tokens: 2 } });
  });
  return { url, requests, close: closer(server) };
}

// ------------------------------------------------------------------ fake claude
/** Executable fake `claude` (node script); logs its complete argv. mode: ok | nothing | fail */
export function makeFakeClaude(dir: string, mode: "ok" | "nothing" | "fail" = "ok") {
  const log = join(dir, "claude.log");
  const path = join(dir, "claude");
  writeFileSync(path, `#!/usr/bin/env node
const fs = require("fs");
fs.appendFileSync(${JSON.stringify(log)}, JSON.stringify(process.argv.slice(2)) + "\\n");
const mode = ${JSON.stringify(mode)};
if (mode === "fail") process.exit(1);
const prices = ${JSON.stringify(CORPUS.fake_prices)};
const m = /ISIN ([A-Z0-9]{12})/.exec(process.argv.slice(2).join(" "));
const price = m && prices[m[1]];
console.log(mode === "nothing" || price === undefined ? "KEIN KURS" : "KURS=" + price + " WAEHRUNG=EUR");
`);
  chmodSync(path, 0o755);
  return { path, log };
}
