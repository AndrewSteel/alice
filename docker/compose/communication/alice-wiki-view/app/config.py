"""Configuration from environment variables (see .env.example)."""
from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass
class Settings:
    postgres_dsn: str = ""
    jwt_public_key_path: str = ""
    registry_url: str = "http://alice-source-registry:8012"
    search_tools_url: str = "http://alice-search-tools:8023"
    http_timeout_seconds: float = 30
    refresh_seconds: float = 20  # background re-read of the wiki files
    max_age_seconds: float = 55  # nothing older is served: new commits are visible within 1 minute
    search_limit: int = 50
    lint_stale_hours: float = 36
    result_max_chars: int = 12000  # PROJ-183: same variable as alice-agent
    tool_max_chars: int = 8000  # upper limit of wiki_read_page content (PROJ-132)

    @classmethod
    def from_env(cls) -> "Settings":
        env = os.environ
        d = cls()

        def num(name, default, typ=float):
            raw = env.get(name)
            return typ(raw) if raw not in (None, "") else default

        return cls(
            postgres_dsn=env.get("POSTGRES_DSN", ""),
            jwt_public_key_path=env.get("JWT_PUBLIC_KEY_PATH", ""),
            registry_url=(env.get("REGISTRY_URL") or d.registry_url).rstrip("/"),
            search_tools_url=(env.get("SEARCH_TOOLS_URL") or d.search_tools_url).rstrip("/"),
            refresh_seconds=max(1, num("WIKI_VIEW_REFRESH_SECONDS", d.refresh_seconds)),
            max_age_seconds=max(1, num("WIKI_VIEW_MAX_AGE_SECONDS", d.max_age_seconds)),
            search_limit=max(1, num("WIKI_VIEW_SEARCH_LIMIT", d.search_limit, int)),
            lint_stale_hours=num("WIKI_VIEW_LINT_STALE_HOURS", d.lint_stale_hours),
            result_max_chars=max(500, num("TOOL_RESULT_MAX_CHARS", d.result_max_chars, int)),
            tool_max_chars=max(500, num("WIKI_TOOL_MAX_CHARS", d.tool_max_chars, int)),
        )
