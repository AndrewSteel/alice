// alice-agent-dsh — spike prototype on the DeepSeek Harness (PROJ-133). Internal only: POST /ask, GET /health.
import { randomUUID } from "node:crypto";
import { createServer, type IncomingMessage, type Server } from "node:http";
import { existsSync } from "node:fs";
import type { AddressInfo } from "node:net";
import { settingsFromEnv, type Settings } from "./config.ts";
import { runDsh } from "./dsh.ts";
import { handleMcp } from "./mcp.ts";
import * as sources from "./sources.ts";
import { Trace } from "./trace.ts";

const traces = new Map<string, Trace>();

async function readJson(req: IncomingMessage): Promise<unknown> {
  const chunks: Buffer[] = [];
  for await (const c of req) chunks.push(c as Buffer);
  const raw = Buffer.concat(chunks).toString("utf-8");
  return raw ? JSON.parse(raw) : undefined;
}

export function createApp(s: Settings, getPort: () => number): Server {
  return createServer(async (req, res) => {
    const send = (status: number, body: unknown) => {
      res.writeHead(status, { "content-type": "application/json" });
      res.end(JSON.stringify(body));
    };
    try {
      const url = new URL(req.url ?? "/", "http://x");
      if (req.method === "GET" && url.pathname === "/health") {
        // shallow on purpose (LLM may be busy) but the harness must be installed
        return existsSync(s.dshBin) || s.dshBin === "dsh" ? send(200, { status: "healthy" }) : send(503, { status: "unhealthy" });
      }
      if (url.pathname.startsWith("/mcp/")) {
        const trace = traces.get(url.pathname.slice(5));
        if (!trace) return send(404, { error: "unknown request" });
        return await handleMcp(req, res, await readJson(req), trace, s);
      }
      if (req.method === "POST" && url.pathname === "/ask") {
        const body = (await readJson(req)) as { question?: unknown } | undefined;
        if (typeof body?.question !== "string" || !body.question.trim() || body.question.length > 4000) {
          return send(422, { error: "question (1-4000 characters) required" });
        }
        const rid = randomUUID();
        const trace = new Trace();
        traces.set(rid, trace);
        try {
          const answer = await runDsh(body.question, `http://127.0.0.1:${getPort()}/mcp/${rid}`, s);
          return send(200, {
            answer, sources: sources.fromToolCalls(trace.toolCalls), tool_calls: trace.toolCalls,
            cloud_calls: trace.cloudCalls, duration_ms: trace.elapsedMs(),
          });
        } catch (e) {
          console.error("ask failed:", (e as Error).message);
          return send(502, { error: "agent_failed", message: (e as Error).message });
        } finally {
          traces.delete(rid);
        }
      }
      send(404, { error: "not found" });
    } catch (e) {
      console.error("request failed:", (e as Error).message);
      if (!res.headersSent) send(500, { error: "internal" });
    }
  });
}

if (import.meta.url === `file://${process.argv[1]}`) {
  const s = settingsFromEnv();
  const server = createApp(s, () => (server.address() as AddressInfo).port);
  server.listen(s.port, "0.0.0.0", () => console.log(`alice-agent-dsh listening on ${s.port}`));
}
