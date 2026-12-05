"""Per-request protocol: tool calls (name, arguments, result) and calls to the cloud sub-agent."""
from __future__ import annotations

import time
from dataclasses import dataclass, field


@dataclass
class Trace:
    tool_calls: list = field(default_factory=list)
    cloud_calls: list = field(default_factory=list)
    started: float = field(default_factory=time.monotonic)

    def tool(self, name: str, arguments: dict, result, ms: float) -> None:
        self.tool_calls.append({"name": name, "arguments": arguments, "result": result, "ms": round(ms)})

    def cloud(self, prompt: str, ok: bool, result) -> None:
        self.cloud_calls.append({"prompt": prompt, "ok": ok, "result": result})

    def elapsed_ms(self) -> int:
        return round((time.monotonic() - self.started) * 1000)
