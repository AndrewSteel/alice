// Prototype tests: the real DeepSeek Harness (dsh) against the fake LLM, the tool mocks and the fake claude.
import assert from "node:assert/strict";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { after, before, describe, test } from "node:test";
import { settingsFromEnv, type Settings } from "../src/config.ts";
import { createApp } from "../src/server.ts";
import { fakeLlm, makeFakeClaude, mockTools, type Fake } from "./fakes.ts";

let llm: Fake, tools: Fake, server: any, base: string, dir: string, claude: { path: string; log: string };
let settings: Settings;

async function ask(question: string) {
  const r = await fetch(`${base}/ask`, { method: "POST", headers: { "content-type": "application/json" },
    body: JSON.stringify({ question }) });
  return { status: r.status, body: (await r.json()) as any };
}

async function start(env: Record<string, string> = {}) {
  settings = settingsFromEnv({
    LLM_BASE_URL: `${llm.url}/v1`, LLM_API_KEY: "test", LLM_MODEL: "fake-model",
    SEARCH_TOOLS_URL: tools.url, WIKI_TOOLS_URL: tools.url, CALENDAR_URL: tools.url,
    TOOL_USER_ID: "user-1", CALENDAR_TOKEN: "test", CLAUDE_BIN: claude.path, DSH_BIN: resolve("node_modules/.bin/dsh"),
    AGENT_TIMEOUT_SECONDS: "100", CLOUD_TIMEOUT_SECONDS: "20", ...env });
  server = createApp(settings, () => server.address().port);
  await new Promise<void>((r) => server.listen(0, "127.0.0.1", r));
  base = `http://127.0.0.1:${server.address().port}`;
}

before(async () => {
  dir = mkdtempSync(join(tmpdir(), "dsh-test-"));
  llm = await fakeLlm();
  tools = await mockTools();
  claude = makeFakeClaude(dir);
  await start();
});
after(async () => {
  await new Promise((r) => server.close(r));
  await llm.close();
  await tools.close();
  rmSync(dir, { recursive: true, force: true });
});

describe("alice-agent-dsh", () => {
  test("health", async () => {
    const r = await fetch(`${base}/health`);
    assert.equal(r.status, 200);
    assert.deepEqual(await r.json(), { status: "healthy" });
  });

  test("document question: answer, sources and tool calls (AK-9, AK-10)", async () => {
    const { status, body } = await ask("Wie hoch war die Stromrechnung 2024?");
    assert.equal(status, 200);
    assert.match(body.answer, /123,45/);
    assert.deepEqual(body.sources, [{ id: "doc000000001", title: "Stromrechnung Stadtwerke Musterstadt 2024" }]);
    const call = body.tool_calls[0];
    assert.equal(call.name, "search_documents");
    assert.deepEqual(call.arguments, { query: "Stromrechnung 2024" });
    assert.equal(call.result.results[0].source_id, "doc000000001");
    // unchanged interface of PROJ-128: {"user_id", "arguments"}
    const req = tools.requests.find((r) => r.path.endsWith("/search_documents"));
    assert.deepEqual(req.body, { user_id: "user-1", arguments: { query: "Stromrechnung 2024" } });
  });

  test("LLM: own client key, thinking off, no coding tools, Alice tools present", async () => {
    const first = llm.requests.find((r) => r.method === "POST" && String(r.path).endsWith("/chat/completions"));
    assert.equal(first.headers.authorization, "Bearer test");
    assert.equal(first.body.model, "fake-model");
    assert.equal(first.body.chat_template_kwargs?.enable_thinking, false);
    const names: string[] = first.body.tools.map((t: any) => t.function.name);
    for (const n of ["search_documents", "wiki_read_page", "calendar_list_events", "cloud_research_price", "calculate_value"]) {
      assert.ok(names.includes(`mcp__alice__${n}`), `${n} missing in ${names}`);
    }
    for (const n of names) assert.ok(!/^(bash|edit|write|read|glob|grep|web_fetch|workflow)$/.test(n), `coding tool ${n} exposed`);
  });

  test("wiki tools, multi-step", async () => {
    const { body } = await ask("Wer ist die Vermieterin der Wohnung am Musterweg?");
    assert.deepEqual(body.tool_calls.map((c: any) => c.name), ["wiki_search", "wiki_read_page"]);
    assert.deepEqual(body.sources, [{ id: "wiki-mietwohnung", title: "Mietwohnung Musterweg" }]);
    assert.match(body.answer, /Beispiel/);
  });

  test("calendar tool: registry entry only (AK-11)", async () => {
    const { body } = await ask("Welche Termine habe ich diese Woche im Kalender?");
    assert.equal(body.tool_calls[0].name, "calendar_list_events");
    assert.match(body.answer, /Elternabend/);
    const req = tools.requests.find((r) => r.path.endsWith("/list_events"));
    assert.equal(req.headers.authorization, "Bearer test");
    assert.deepEqual(req.body, { args: { range: "week" }, channel: "chat" });
  });

  test("hybrid scenario: the cloud sub-agent gets only the ISIN (AK-12, EC-7)", async () => {
    const { body } = await ask("Was ist mein Depot bei der Testbank aktuell wert?");
    assert.match(body.answer, /2500\.00/); // 10 * 150 + 5 * 200, calculated locally
    const calc = body.tool_calls.find((c: any) => c.name === "calculate_value");
    assert.equal(calc.result.total, 2500);
    const logged = readFileSync(claude.log, "utf-8").trim().split("\n").map((l) => JSON.parse(l));
    assert.equal(logged.length, 2);
    assert.equal(body.cloud_calls.length, 2);
    assert.deepEqual(logged.map((a) => a[1]).sort(), body.cloud_calls.map((c: any) => c.prompt).sort());
    for (const argv of logged) {
      assert.equal(argv[0], "-p");
      assert.match(argv[1], /DE000TEST00[12]/);
      for (const secret of ["Beispiel Industrie", "Muster Energie", "1250", "1.250", "800", "Stueck", "Stück", "Testbank", "Wertpapierabrechnung"]) {
        assert.ok(!argv[1].includes(secret), `private data in the cloud prompt: ${secret}`);
      }
    }
  });

  test("no price: no invented value (EC-6)", async () => {
    for (const mode of ["nothing", "fail"] as const) {
      const sub = mkdtempSync(join(dir, mode));
      const bad = makeFakeClaude(sub, mode);
      settings.claudeBin = bad.path;
      const { body } = await ask("Was ist mein Depot bei der Testbank aktuell wert?");
      assert.match(body.answer, /nicht ermittelt/);
      assert.match(body.answer, /Stueck/);
      assert.ok(!body.tool_calls.some((c: any) => c.name === "calculate_value"));
    }
    settings.claudeBin = claude.path;
  });

  test("tool service down: explicit error result (EC-4)", async () => {
    tools.state.down = true;
    try {
      const { body } = await ask("Wie hoch war die Stromrechnung 2024?");
      assert.equal(body.tool_calls[0].result.error, "tool_unavailable");
    } finally {
      tools.state.down = false;
    }
  });

  test("invalid request and failing harness", async () => {
    assert.equal((await ask("")).status, 422);
    settings.dshBin = "/nonexistent/dsh";
    const r = await ask("Wie hoch war die Stromrechnung 2024?");
    settings.dshBin = resolve("node_modules/.bin/dsh");
    assert.equal(r.status, 502);
  });
});
