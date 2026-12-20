"""
PROJ-134: tool registry of the agent core.

A tool is ONE entry (`ToolSpec`): name, description, parameters, target and status text. The tool list
for the LLM, the dispatch and the status text of the chat stream are all derived from the registry, so a
new tool needs no change in the core (streaming.py / tools.execute_tool).

Target of an entry:
  - `handler`: async callable (name, args, ctx) -> dict   (own logic, e.g. memory, Home Assistant), or
  - `service`: `http_service(url_getter, ...)` — POST <url>/internal/tools/<name> {user_id, arguments}
    (alice-search-tools, alice-wiki-view and every new internal service of this shape).

Access: "all" (everyone), "archive" (admin / haushalt, PROJ-121) or a set of roles.
MCP tools (mcp_client.py) are not entries here; they are listed per request and run through the same loop.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

logger = logging.getLogger("alice-agent.registry")

ACCESS_ALL = "all"
ACCESS_ARCHIVE = "archive"


@dataclass
class ToolContext:
    """What a handler may need besides the tool arguments."""
    user_id: str
    client: Any
    archive_access: bool = False


Handler = Callable[[str, dict, ToolContext], Awaitable[dict]]
Status = Callable[[dict], str] | str | None


@dataclass
class ToolSpec:
    name: str
    description: str
    parameters: dict                    # JSON schema of the arguments
    handler: Handler | None = None
    status: Status = None               # text for the tool_start event (str or callable(args)); None = legacy texts
    access: str = ACCESS_ALL
    denied: dict | None = None          # result for a caller without access
    enabled: Callable[[], bool] | None = None   # tool is offered only while this returns True
    legacy_schema: dict | None = None   # prebuilt OpenAI schema (keeps the exact historic dict)
    cloud: bool = False                 # PROJ-135: the tool sends data to / gets results from a cloud service
    provider: str | None = None         # PROJ-135: name of that service (shown in the step details)

    def schema(self) -> dict:
        if self.legacy_schema is not None:
            return self.legacy_schema
        return {"type": "function", "function": {
            "name": self.name, "description": self.description, "parameters": self.parameters}}

    def is_enabled(self) -> bool:
        return self.enabled is None or bool(self.enabled())

    def status_text(self, args: dict) -> str | None:
        if self.status is None:
            return None
        return self.status(args) if callable(self.status) else str(self.status)


class Registry:
    """The set of own tools. tools.py owns one instance (`tools.REGISTRY`); a new tool is one `register()` call."""

    def __init__(self) -> None:
        self._tools: dict[str, ToolSpec] = {}

    def register(self, spec: ToolSpec) -> ToolSpec:
        """Add a tool. A duplicate name fails at startup (EC-7) instead of yielding two tools with one name."""
        if not spec.name:
            raise ValueError("tool without a name")
        if spec.name in self._tools:
            raise ValueError(f"tool name already registered: {spec.name!r}")
        if spec.handler is None:
            raise ValueError(f"tool {spec.name!r} has no handler or service")
        self._tools[spec.name] = spec
        return spec

    def unregister(self, name: str) -> None:
        self._tools.pop(name, None)

    def get(self, name: str) -> ToolSpec | None:
        return self._tools.get(name)

    def names(self) -> set[str]:
        return set(self._tools)

    def names_with_access(self, access: str) -> frozenset[str]:
        return frozenset(n for n, s in self._tools.items() if s.access == access)

    def schema(self, archive_access: bool = False) -> list[dict]:
        """Tools offered to the LLM, in registration order. Without archive access the archive tools are left out."""
        return [s.schema() for s in self._tools.values()
                if s.is_enabled() and (archive_access or s.access != ACCESS_ARCHIVE)]

    def cloud_info(self, name: str) -> tuple[bool, str | None]:
        spec = self._tools.get(name)
        return (bool(spec.cloud), spec.provider) if spec else (False, None)

    def status_text(self, name: str, args: dict) -> str | None:
        spec = self._tools.get(name)
        return spec.status_text(args) if spec else None


def http_service(url_getter: Callable[[], str], unavailable: dict, timeout_getter: Callable[[], float]) -> Handler:
    """Handler for an internal service: POST <url>/internal/tools/<name>. The service reads the role from the
    database itself; an unreachable service is an explicit error, never an empty result."""
    async def handler(name: str, args: dict, ctx: ToolContext) -> dict:
        url = url_getter()
        if not url:
            return dict(unavailable)
        try:
            resp = await ctx.client.post(f"{url}/internal/tools/{name}",
                                         json={"user_id": ctx.user_id, "arguments": args},
                                         timeout=timeout_getter())
        except Exception as exc:
            logger.warning("Tool service for %s unreachable: %s", name, type(exc).__name__)
            return dict(unavailable)
        try:
            data = resp.json()
        except Exception:
            data = None
        if resp.status_code >= 400 or not isinstance(data, dict):
            return dict(unavailable)
        return data
    return handler
