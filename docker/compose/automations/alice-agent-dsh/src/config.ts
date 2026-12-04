// Configuration from environment variables only (AK-14).
export interface Settings {
  llmBaseUrl: string;
  llmApiKey: string;
  llmModel: string;
  llmTimeoutMs: number;
  services: Record<string, string>; // env name -> base URL of the tool services
  toolUserId: string;
  calendarToken: string;
  claudeBin: string;
  cloudTimeoutMs: number;
  toolTimeoutMs: number;
  agentTimeoutMs: number;
  language: string;
  dshBin: string;
  port: number;
}

export function settingsFromEnv(e: Record<string, string | undefined> = process.env): Settings {
  const services: Record<string, string> = {};
  for (const k of ["SEARCH_TOOLS_URL", "WIKI_TOOLS_URL", "CALENDAR_URL"]) {
    if (e[k]) services[k] = e[k]!.replace(/\/+$/, "");
  }
  const num = (k: string, d: number) => Number(e[k] ?? d);
  return {
    llmBaseUrl: (e.LLM_BASE_URL ?? "").replace(/\/+$/, ""),
    llmApiKey: e.LLM_API_KEY ?? "",
    llmModel: e.LLM_MODEL ?? "",
    llmTimeoutMs: num("LLM_TIMEOUT_SECONDS", 120) * 1000,
    services,
    toolUserId: e.TOOL_USER_ID ?? "",
    calendarToken: e.CALENDAR_TOKEN ?? "",
    claudeBin: e.CLAUDE_BIN ?? "claude",
    cloudTimeoutMs: num("CLOUD_TIMEOUT_SECONDS", 90) * 1000,
    toolTimeoutMs: num("TOOL_TIMEOUT_SECONDS", 30) * 1000,
    agentTimeoutMs: num("AGENT_TIMEOUT_SECONDS", 170) * 1000,
    language: e.ANSWER_LANGUAGE ?? "de",
    dshBin: e.DSH_BIN ?? "dsh",
    port: num("PORT", 8072),
  };
}
