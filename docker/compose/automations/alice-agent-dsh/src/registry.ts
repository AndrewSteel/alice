// Tools from the registry file tools.json: a new HTTP tool is a new entry, no code (AK-11).
//   request "user":     POST <service>/internal/tools/<remote>  {"user_id", "arguments"}   (PROJ-128/132)
//   request "calendar": POST <service>/internal/tools/<remote>  {"args"} + Bearer token    (alice-calendar)
import { readFileSync } from "node:fs";
import type { Settings } from "./config.ts";

export interface ToolSpec {
  name: string;
  service: string;
  remote: string;
  request: "user" | "calendar";
  description: string;
  parameters: Record<string, unknown>;
}

export function loadRegistry(path = new URL("./tools.json", import.meta.url)): ToolSpec[] {
  return JSON.parse(readFileSync(path, "utf-8"));
}

const err = (error: string, message: string) => ({ error, message });

export async function callHttpTool(spec: ToolSpec, args: unknown, s: Settings): Promise<unknown> {
  const base = s.services[spec.service];
  if (!base) return err("tool_unavailable", `Dienst ${spec.service} ist nicht konfiguriert.`);
  const headers: Record<string, string> = { "content-type": "application/json" };
  let body: unknown = { user_id: s.toolUserId, arguments: args };
  if (spec.request === "calendar") {
    headers.authorization = `Bearer ${s.calendarToken}`;
    body = { args, channel: "chat" };
  }
  let r: Response;
  try {
    r = await fetch(`${base}/internal/tools/${spec.remote}`, {
      method: "POST", headers, body: JSON.stringify(body), signal: AbortSignal.timeout(s.toolTimeoutMs),
    });
  } catch (e) {
    return err("tool_unavailable", `Der Dienst ist nicht erreichbar (${(e as Error).name}).`);
  }
  if (r.status >= 400) return err("tool_unavailable", `Der Dienst antwortete mit HTTP ${r.status}.`);
  try {
    const result = await r.json();
    return result && typeof result === "object" && !Array.isArray(result) ? result : { result };
  } catch {
    return err("tool_unavailable", "Der Dienst lieferte kein JSON.");
  }
}
