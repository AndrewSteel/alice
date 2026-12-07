"""Configuration from environment variables only (AK-14)."""
from __future__ import annotations

import os
from dataclasses import dataclass


def _flag(name: str, default: str) -> bool:
    return os.environ.get(name, default).strip().lower() in ("1", "true", "yes", "on")


@dataclass(frozen=True)
class Settings:
    llm_base_url: str
    llm_api_key: str
    llm_model: str
    llm_thinking: bool
    llm_timeout: float
    services: dict           # env name -> base URL of the tool services
    tool_user_id: str
    calendar_token: str
    claude_bin: str
    cloud_timeout: float
    max_steps: int
    tool_timeout: float
    language: str
    timezone: str = "Europe/Berlin"
    tool_result_max_chars: int = 12000   # larger tool results are cut before they reach the LLM (AK-26)
    request_timeout: float = 600.0       # time limit of one whole request (EC-8)

    @staticmethod
    def from_env() -> "Settings":
        e = os.environ
        services = {k: e[k].rstrip("/") for k in ("SEARCH_TOOLS_URL", "WIKI_TOOLS_URL", "CALENDAR_URL") if e.get(k)}
        return Settings(
            llm_base_url=e.get("LLM_BASE_URL", "").rstrip("/"), llm_api_key=e.get("LLM_API_KEY", ""),
            llm_model=e.get("LLM_MODEL", ""), llm_thinking=_flag("LLM_THINKING", "false"),
            llm_timeout=float(e.get("LLM_TIMEOUT_SECONDS", "120")), services=services,
            tool_user_id=e.get("TOOL_USER_ID", ""), calendar_token=e.get("CALENDAR_TOKEN", ""),
            claude_bin=e.get("CLAUDE_BIN", "claude"), cloud_timeout=float(e.get("CLOUD_TIMEOUT_SECONDS", "90")),
            max_steps=int(e.get("MAX_AGENT_STEPS", "24")), tool_timeout=float(e.get("TOOL_TIMEOUT_SECONDS", "30")),
            language=e.get("ANSWER_LANGUAGE", "de"), timezone=e.get("TIMEZONE", "Europe/Berlin"),
            tool_result_max_chars=int(e.get("TOOL_RESULT_MAX_CHARS", "12000")),
            request_timeout=float(e.get("REQUEST_TIMEOUT_SECONDS", "600")))
