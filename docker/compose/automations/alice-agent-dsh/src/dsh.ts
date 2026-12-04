// Runs one question through the DeepSeek Harness: `dsh --profile headless --patch dsh.patch.yml "<question>"`
// in a throw-away DSH_HOME and working directory; the last assistant message is printed to stdout.
import { execFile } from "node:child_process";
import { mkdtemp, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import type { Settings } from "./config.ts";

const PATCH = new URL("./dsh.patch.yml", import.meta.url).pathname;

export async function runDsh(question: string, mcpUrl: string, s: Settings): Promise<string> {
  const dir = await mkdtemp(join(tmpdir(), "alice-dsh-"));
  try {
    // minimal environment: the harness process gets no tool secrets
    const env = Object.fromEntries([
      ["PATH", process.env.PATH ?? ""], ["HOME", dir], ["DSH_HOME", join(dir, "home")],
      ["LLM_BASE_URL", s.llmBaseUrl], ["LLM_API_KEY", s.llmApiKey], ["LLM_MODEL", s.llmModel],
      ["AGENT_MCP_URL", mcpUrl], ["ANSWER_LANGUAGE", s.language],
    ]);
    return await new Promise<string>((resolve, reject) => {
      execFile(s.dshBin, ["--profile", "headless", "--patch", PATCH, question],
        { cwd: dir, env, timeout: s.agentTimeoutMs, encoding: "utf-8", maxBuffer: 8 << 20 }, (error, stdout, stderr) => {
          if (error) {
            const why = String(stderr).split("\n").filter(Boolean).slice(-2).join(" | ").slice(0, 300);
            return reject(new Error(`dsh failed (${(error as any).code ?? error.name}): ${why}`));
          }
          resolve(stdout.trim());
        }).stdin?.end();
    });
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
}
