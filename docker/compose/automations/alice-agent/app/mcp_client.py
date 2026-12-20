"""
PROJ-134: MCP servers as tool sources (network only: MCP "Streamable HTTP" transport, JSON-RPC over POST).

Configuration: env MCP_SERVERS = JSON list, one object per server:
  {"name": "ha", "url": "http://ha-mcp:8080/mcp", "token_env": "MCP_HA_TOKEN",
   "roles": ["admin"], "tools": ["get_state"]}
  - name      server name; part of the tool name on a collision and of the status text
  - url       MCP endpoint
  - token_env NAME of the environment variable holding the bearer token (optional). The token itself never
              appears in the repo, a log line, a tool result or the stream.
  - roles     roles that may use the server's tools; missing or empty = only `admin`
  - cloud     true = the server is a cloud service (PROJ-135: its steps are marked in the chat); optional `provider`
  - tools     optional restriction to these tool names (the server's own names)
  - write     optional (PROJ-150): write tools with enforced confirmation, {tool: {"action": "upsert|delete|toggle",
              "get_tool", "id_arg", "config_arg", "state_arg"}} (see mcp_guard.py). They are offered only to
              `write_roles` (default only admin), never for voice requests unless "voice_write" is true, and a
              call is previewed first and sent only after the user's confirmation in a later message.
              Write tools are allowed even if `tools` does not list them.
  - prompt_rules  true = the rules of mcp_guard.prompt_rules (Home Assistant) are added to the system prompt
  - hints     optional free text about this household's devices (e.g. which prefix names the room sensor), added
              to those rules

The tools of a server are listed per request (cached briefly), only for a user whose role is allowed. An
unreachable server contributes no tools (short negative cache, so a down server does not slow every request) and
is picked up again as soon as it answers — no restart. Calls obey the same rules as own tools: timeout, result
truncation and status text happen in streaming.py.
"""
from __future__ import annotations

import json
import logging
import os
import re
import time
from dataclasses import dataclass, field
from typing import Any

from . import mcp_guard

logger = logging.getLogger("alice-agent.mcp")

PROTOCOL_VERSION = "2025-03-26"
LIST_TTL_SECONDS = float(os.environ.get("MCP_LIST_TTL_SECONDS", "60"))
FAILURE_TTL_SECONDS = float(os.environ.get("MCP_FAILURE_TTL_SECONDS", "15"))
LIST_TIMEOUT_SECONDS = float(os.environ.get("MCP_LIST_TIMEOUT_SECONDS", "5"))
_NAME_RE = re.compile(r"[^a-zA-Z0-9_-]+")


class McpError(Exception):
    pass


@dataclass
class ServerConfig:
    name: str
    url: str
    token_env: str = ""
    roles: frozenset = frozenset({"admin"})
    tools: frozenset | None = None
    write: dict = field(default_factory=dict)            # tool name -> mcp_guard.WriteSpec
    write_roles: frozenset = frozenset({"admin"})
    voice_write: bool = False
    prompt_rules: bool = False
    hints: str = ""

    def permitted(self, name: str) -> bool:
        return name in self.write or self.tools is None or name in self.tools
    cloud: bool = False
    provider: str | None = None

    def token(self) -> str:
        return os.environ.get(self.token_env, "").strip() if self.token_env else ""


@dataclass
class _Server:
    cfg: ServerConfig
    session_id: str | None = None
    tools: list[dict] = field(default_factory=list)     # [{"name", "description", "inputSchema"}] (server names)
    fetched_at: float = 0.0
    failed_at: float = 0.0
    listed: bool = False
    init_done: bool = False


def parse_config(raw: str) -> list[ServerConfig]:
    """MCP_SERVERS → server entries. A broken configuration fails at startup with a clear message."""
    raw = (raw or "").strip()
    if not raw:
        return []
    try:
        entries = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"MCP_SERVERS is not valid JSON: {exc.msg}") from None
    if not isinstance(entries, list):
        raise ValueError("MCP_SERVERS must be a JSON list")
    out: list[ServerConfig] = []
    for i, e in enumerate(entries):
        if not isinstance(e, dict) or not str(e.get("name") or "").strip() or not str(e.get("url") or "").strip():
            raise ValueError(f"MCP_SERVERS[{i}]: name and url are required")
        name = _NAME_RE.sub("_", str(e["name"]).strip())
        if any(c.name == name for c in out):
            raise ValueError(f"MCP_SERVERS: server name {name!r} is used twice")
        roles = frozenset(str(r) for r in (e.get("roles") or [])) or frozenset({"admin"})
        tools = e.get("tools")
        write: dict[str, mcp_guard.WriteSpec] = {}
        for tname, w in (e.get("write") or {}).items():
            if not isinstance(w, dict) or w.get("action") not in ("upsert", "delete", "toggle"):
                raise ValueError(f"MCP_SERVERS[{i}].write.{tname}: action must be upsert, delete or toggle")
            write[str(tname)] = mcp_guard.WriteSpec(**{k: str(v) for k, v in w.items() if k in (
                "action", "get_tool", "id_arg", "config_arg", "state_arg", "hash_arg")})
        out.append(ServerConfig(
            name=name, url=str(e["url"]).strip(), token_env=str(e.get("token_env") or "").strip(), roles=roles,
            tools=frozenset(str(t) for t in tools) if isinstance(tools, list) and tools else None,
            write=write,
            write_roles=frozenset(str(r) for r in (e.get("write_roles") or [])) or frozenset({"admin"}),
            voice_write=bool(e.get("voice_write")), prompt_rules=bool(e.get("prompt_rules")),
            hints=str(e.get("hints") or "").strip()[:2000],
            cloud=e.get("cloud") is True, provider=str(e["provider"]).strip() or None if e.get("provider") else None))
    return out


def _parse_body(resp: Any, req_id: int | None) -> dict:
    """JSON-RPC message from a JSON or an SSE response."""
    ctype = str((getattr(resp, "headers", None) or {}).get("content-type", "")).lower()
    if "text/event-stream" in ctype:
        for line in str(resp.text).splitlines():
            if line.startswith("data:"):
                try:
                    msg = json.loads(line[5:].strip())
                except ValueError:
                    continue
                if isinstance(msg, dict) and (req_id is None or msg.get("id") == req_id):
                    return msg
        raise McpError("no response message in event stream")
    msg = resp.json()
    if not isinstance(msg, dict):
        raise McpError("invalid response")
    return msg


class McpManager:
    def __init__(self, configs: list[ServerConfig]) -> None:
        self.servers = {c.name: _Server(c) for c in configs}
        self._next_id = 0

    @property
    def enabled(self) -> bool:
        return bool(self.servers)

    # -- transport -------------------------------------------------------------------------------------------
    def _headers(self, srv: _Server) -> dict[str, str]:
        h = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
        if srv.cfg.token():
            h["Authorization"] = f"Bearer {srv.cfg.token()}"
        if srv.session_id:
            h["Mcp-Session-Id"] = srv.session_id
            h["MCP-Protocol-Version"] = PROTOCOL_VERSION
        return h

    async def _rpc(self, client: Any, srv: _Server, method: str, params: dict | None, timeout: float,
                   notify: bool = False) -> dict:
        body: dict[str, Any] = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            body["params"] = params
        req_id = None
        if not notify:
            self._next_id += 1
            req_id = self._next_id
            body["id"] = req_id
        resp = await client.post(srv.cfg.url, json=body, headers=self._headers(srv), timeout=timeout)
        if resp.status_code == 404 and srv.session_id and method != "initialize":
            srv.session_id = None          # session expired on the server: caller re-initialises
            raise McpError("session expired")
        if resp.status_code >= 400:
            raise McpError(f"HTTP {resp.status_code}")
        if notify:
            return {}
        msg = _parse_body(resp, req_id)
        if msg.get("error"):
            raise McpError(str((msg["error"] or {}).get("message") or "error")[:200])
        return msg.get("result") or {}

    async def _initialize(self, client: Any, srv: _Server, timeout: float) -> None:
        srv.session_id = None
        body = {"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {
            "protocolVersion": PROTOCOL_VERSION, "capabilities": {},
            "clientInfo": {"name": "alice-agent", "version": "1"}}}
        resp = await client.post(srv.cfg.url, json=body, headers=self._headers(srv), timeout=timeout)
        if resp.status_code >= 400:
            raise McpError(f"HTTP {resp.status_code}")
        msg = _parse_body(resp, 0)
        if msg.get("error"):
            raise McpError("initialize failed")
        hdrs = getattr(resp, "headers", None) or {}
        srv.session_id = hdrs.get("mcp-session-id") or hdrs.get("Mcp-Session-Id") or None
        await self._rpc(client, srv, "notifications/initialized", None, timeout, notify=True)

    async def _request(self, client: Any, srv: _Server, method: str, params: dict, timeout: float) -> dict:
        """One request; initialises on first use and once more after an expired session."""
        for attempt in (0, 1):
            try:
                if not srv.init_done:
                    await self._initialize(client, srv, timeout)
                    srv.init_done = True
                return await self._rpc(client, srv, method, params, timeout)
            except McpError as exc:
                if str(exc) == "session expired" and attempt == 0:
                    srv.init_done = False
                    continue
                raise
        raise McpError("unreachable")

    # -- tool list -------------------------------------------------------------------------------------------
    async def _refresh(self, client: Any, srv: _Server) -> None:
        now = time.monotonic()
        if srv.listed and now - srv.fetched_at < LIST_TTL_SECONDS:
            return
        if not srv.listed and srv.failed_at and now - srv.failed_at < FAILURE_TTL_SECONDS:
            return
        try:
            tools: list[dict] = []
            cursor = None
            for _ in range(10):
                result = await self._request(client, srv, "tools/list", {"cursor": cursor} if cursor else {},
                                             LIST_TIMEOUT_SECONDS)
                tools.extend(t for t in result.get("tools") or [] if isinstance(t, dict))
                cursor = result.get("nextCursor")
                if not cursor:
                    break
            srv.tools, srv.fetched_at, srv.listed, srv.failed_at = tools, now, True, 0.0
        except Exception as exc:
            srv.failed_at = now
            srv.init_done = False
            if srv.listed:
                logger.warning("MCP server %s unreachable, tools withdrawn: %s", srv.cfg.name, type(exc).__name__)
            else:
                logger.warning("MCP server %s unreachable: %s", srv.cfg.name, type(exc).__name__)
            srv.tools, srv.listed = [], False

    def _allowed(self, srv: _Server, role: str | None) -> bool:
        return bool(role) and role in srv.cfg.roles

    @staticmethod
    def _visible(srv: _Server, name: str, role: str | None, voice: bool) -> bool:
        """Read tools: the server's roles. Write tools: only write_roles and (unless allowed) never by voice."""
        if name in srv.cfg.write:
            return bool(role) and role in srv.cfg.write_roles and (srv.cfg.voice_write or not voice)
        return True

    async def view(self, client: Any, role: str | None, own_names: set[str], voice: bool = False,
                   guard: "mcp_guard.GuardCtx | None" = None) -> "McpView":
        """Tools of all reachable servers the role may use, for ONE request. The exposed names depend on the role
        (a collision only exists between the servers the role may use), so the mapping lives per request."""
        if not self.enabled:
            return McpView(self, role, [], {}, voice, guard)
        usable: list[tuple[_Server, dict]] = []
        for srv in self.servers.values():
            if not self._allowed(srv, role):
                continue
            await self._refresh(client, srv)
            for t in srv.tools:
                name = str(t.get("name") or "")
                params = t.get("inputSchema")
                if not name or not isinstance(params, dict) or params.get("type", "object") != "object" \
                        or not isinstance(params.get("properties", {}), dict):
                    logger.warning("MCP server %s: tool %r skipped (invalid parameter description)",
                                   srv.cfg.name, name)
                    continue
                if not srv.cfg.permitted(name) or not self._visible(srv, name, role, voice):
                    continue
                usable.append((srv, t))
        counts: dict[str, int] = {}
        for _, t in usable:
            counts[t["name"]] = counts.get(t["name"], 0) + 1
        mapping: dict[str, tuple[str, str]] = {}
        out: list[dict] = []
        for srv, t in usable:
            name = t["name"]
            exposed = name if name not in own_names and counts[name] == 1 \
                else f"{srv.cfg.name}__{_NAME_RE.sub('_', name)}"
            if exposed in own_names or exposed in mapping:
                logger.warning("MCP tool %r of %s skipped: name %r is taken", name, srv.cfg.name, exposed)
                continue
            mapping[exposed] = (srv.cfg.name, name)
            params = dict(t["inputSchema"])
            params.setdefault("type", "object")
            params.setdefault("properties", {})
            spec = srv.cfg.write.get(name)
            if spec is not None:
                # PROJ-150: only the arguments the guard accepts (no python_transform, BestPracticeKey, …)
                keep = mcp_guard.visible_args(spec)
                params["properties"] = {k: v for k, v in params["properties"].items() if k in keep}
                if isinstance(params.get("required"), list):
                    params["required"] = [r for r in params["required"] if r in keep]
            out.append({"type": "function", "function": {
                "name": exposed, "description": str(t.get("description") or ""), "parameters": params}})
        return McpView(self, role, out, mapping, voice, guard)

    async def _call(self, client: Any, target: tuple[str, str], exposed: str, args: dict, role: str | None,
                    timeout: float, voice: bool = False, guard: "mcp_guard.GuardCtx | None" = None) -> dict:
        """Run a tool; the role is checked again, a rejected call never reaches the server (AK-6)."""
        srv = self.servers[target[0]]
        if not self._allowed(srv, role):
            return {"error": "access_denied", "message": "Keine Berechtigung für dieses Werkzeug."}
        if not srv.cfg.permitted(target[1]):
            return {"error": "access_denied", "message": "Dieses Werkzeug ist nicht freigegeben."}
        spec = srv.cfg.write.get(target[1])
        if spec is not None:
            if not self._visible(srv, target[1], role, voice) or guard is None:
                return {"error": "access_denied", "message": "Keine Berechtigung für dieses Werkzeug.",
                        "executed": False}

            async def execute(tool: str, a: dict) -> dict:
                return await self._exec(client, srv, tool, tool, a, timeout)
            return await mcp_guard.run_write(target[1], spec, args, guard, execute)
        return await self._exec(client, srv, target[1], exposed, args, timeout)

    async def _exec(self, client: Any, srv: _Server, tool: str, exposed: str, args: dict, timeout: float) -> dict:
        try:
            result = await self._request(client, srv, "tools/call", {"name": tool, "arguments": args}, timeout)
        except Exception as exc:
            srv.failed_at, srv.listed, srv.tools = time.monotonic(), False, []
            srv.init_done = False
            logger.warning("MCP call %s on %s failed: %s", tool, srv.cfg.name, type(exc).__name__)
            return {"error": "mcp_unavailable", "tool": exposed,
                    "message": f"Der MCP-Server {srv.cfg.name} ist gerade nicht erreichbar."}
        return _to_result(result, exposed)


class McpView:
    """The MCP tools one request sees."""

    def __init__(self, mgr: McpManager, role: str | None, schemas: list[dict],
                 mapping: dict[str, tuple[str, str]], voice: bool = False,
                 guard: "mcp_guard.GuardCtx | None" = None) -> None:
        self._mgr, self._role, self.schemas, self._mapping = mgr, role, schemas, mapping
        self._voice, self._guard = voice, guard

    def prompt_rules(self, lang: str) -> str:
        """Rules of the servers that asked for them (PROJ-150) and contribute tools to this request."""
        parts = []
        for name in {s for s, _ in self._mapping.values()}:
            cfg = self._mgr.servers[name].cfg
            if cfg.prompt_rules:
                has_write = any(t in cfg.write for s, t in self._mapping.values() if s == name)
                parts.append(mcp_guard.prompt_rules(lang, self._role, self._voice, has_write, cfg.hints))
        return "\n".join(parts)

    def owns(self, exposed: str) -> bool:
        return exposed in self._mapping

    def confirmed_call(self) -> tuple[str, dict] | None:
        """Exposed name and previewed arguments of the write call this request's message confirmed (PROJ-150)."""
        if self._guard is None:
            return None
        p = mcp_guard.STORE.armed(self._guard.user_id, self._guard.session_id)
        for exposed, (srv, name) in self._mapping.items():
            if p is not None and name == p.tool and name in self._mgr.servers[srv].cfg.write:
                return exposed, p.args or {}
        return None

    def server_tool(self, exposed: str) -> tuple[str, str]:
        return self._mapping[exposed]

    def cloud_info(self, exposed: str) -> tuple[bool, str | None]:
        cfg = self._mgr.servers[self._mapping[exposed][0]].cfg
        return cfg.cloud, cfg.provider

    def status(self, exposed: str, lang: str) -> str:
        server, tool = self._mapping[exposed]
        return status_text(server, tool, lang)

    async def call(self, client: Any, exposed: str, args: dict, timeout: float) -> dict:
        return await self._mgr._call(client, self._mapping[exposed], exposed, args, self._role, timeout,
                                    self._voice, self._guard)


def _to_result(result: dict, exposed: str) -> dict:
    texts = [str(c.get("text") or "") for c in result.get("content") or []
             if isinstance(c, dict) and c.get("type") == "text"]
    text = "\n".join(t for t in texts if t)
    if result.get("isError"):
        return {"error": "mcp_tool_error", "tool": exposed, "message": text[:1000] or "Das Werkzeug meldete einen Fehler."}
    out: dict[str, Any] = {}
    if result.get("structuredContent") is not None:
        out["result"] = result["structuredContent"]
    if text or not out:
        out["content"] = text
    return out


# ---------------------------------------------------------------------------
_manager: McpManager | None = None


def manager() -> McpManager:
    global _manager
    if _manager is None:
        _manager = McpManager(parse_config(os.environ.get("MCP_SERVERS", "")))
    return _manager


def set_manager(m: McpManager | None) -> None:
    """Tests, and a restart-free reconfiguration hook."""
    global _manager
    _manager = m


def redact(text: str) -> str:
    """Replace configured MCP URLs (they may carry a secret path) with <mcp:name>. Used on every log line."""
    try:
        servers = manager().servers.values()
    except Exception:  # broken MCP_SERVERS must not break logging
        return text
    for srv in servers:
        if srv.cfg.url in text:
            text = text.replace(srv.cfg.url, f"<mcp:{srv.cfg.name}>")
    return text


def status_text(server: str, tool: str, lang: str) -> str:
    return f"Calling {tool} ({server})…" if lang == "en" else f"Rufe {tool} auf ({server})…"
