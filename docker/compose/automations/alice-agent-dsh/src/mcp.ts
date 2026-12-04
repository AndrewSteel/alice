// MCP server with all Alice tools for the harness (dsh-mcp-client, Streamable HTTP, stateless).
// Lives in the wrapper process: tool calls are logged per request (path /mcp/<request id>) and the secrets
// (tool user, calendar token) never reach the harness process.
import type { IncomingMessage, ServerResponse } from "node:http";
import { Server } from "@modelcontextprotocol/sdk/server/index.js";
import { StreamableHTTPServerTransport } from "@modelcontextprotocol/sdk/server/streamableHttp.js";
import { CallToolRequestSchema, ListToolsRequestSchema } from "@modelcontextprotocol/sdk/types.js";
import * as cloud from "./cloud.ts";
import type { Settings } from "./config.ts";
import * as local from "./local.ts";
import { callHttpTool, loadRegistry } from "./registry.ts";
import type { Trace } from "./trace.ts";

export const SERVER_NAME = "alice"; // the harness sees the tools as mcp__alice__<name>

export function buildTools(s: Settings) {
  const tools = loadRegistry().map((spec) => ({
    name: spec.name, description: spec.description, inputSchema: spec.parameters,
    run: (args: unknown, _t: Trace) => callHttpTool(spec, args, s),
  }));
  tools.push({
    name: "cloud_research_price", description: cloud.DESCRIPTION, inputSchema: cloud.SCHEMA,
    // only the ISIN is taken over; anything else the model may pass is dropped here
    run: (args: any, t: Trace) => cloud.researchPrice(args?.isin, s, t),
  });
  tools.push({
    name: "calculate_value", description: local.DESCRIPTION, inputSchema: local.SCHEMA,
    run: async (args: unknown) => local.calculateValue(args),
  });
  return tools;
}

export async function handleMcp(req: IncomingMessage, res: ServerResponse, body: unknown, trace: Trace, s: Settings) {
  const tools = buildTools(s);
  const server = new Server({ name: SERVER_NAME, version: "1.0.0" }, { capabilities: { tools: {} } });
  server.setRequestHandler(ListToolsRequestSchema, async () => ({
    tools: tools.map(({ name, description, inputSchema }) => ({ name, description, inputSchema: inputSchema as any })),
  }));
  server.setRequestHandler(CallToolRequestSchema, async (request) => {
    const tool = tools.find((t) => t.name === request.params.name);
    const args = request.params.arguments ?? {};
    const t0 = Date.now();
    const result = tool ? await tool.run(args, trace) : { error: "unknown_tool", message: request.params.name };
    trace.tool(request.params.name, args, result, Date.now() - t0);
    return {
      content: [{ type: "text", text: JSON.stringify(result) }],
      isError: typeof result === "object" && result !== null && "error" in result,
    };
  });
  const transport = new StreamableHTTPServerTransport({ sessionIdGenerator: undefined });
  res.on("close", () => { void transport.close(); void server.close(); });
  await server.connect(transport);
  await transport.handleRequest(req, res, body);
}
