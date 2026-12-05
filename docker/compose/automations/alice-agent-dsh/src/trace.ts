// Per-request protocol: tool calls (name, arguments, result) and calls to the cloud sub-agent.
export class Trace {
  toolCalls: Array<{ name: string; arguments: unknown; result: unknown; ms: number }> = [];
  cloudCalls: Array<{ prompt: string; ok: boolean; result: unknown }> = [];
  started = Date.now();
  tool(name: string, args: unknown, result: unknown, ms: number) {
    this.toolCalls.push({ name, arguments: args, result, ms: Math.round(ms) });
  }
  cloud(prompt: string, ok: boolean, result: unknown) {
    this.cloudCalls.push({ prompt, ok, result });
  }
  elapsedMs() {
    return Date.now() - this.started;
  }
}
