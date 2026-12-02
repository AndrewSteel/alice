"""Configuration from environment variables (see .env.example)."""
from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime, time as dtime
from zoneinfo import ZoneInfo

LANGUAGE_NAMES = {"de": "Deutsch", "en": "English", "fr": "Français", "es": "Español", "it": "Italiano"}


def parse_window(value: str) -> tuple[dtime, dtime]:
    """"01:00-06:00" → (01:00, 06:00); the window may wrap around midnight (22:00-04:00)."""
    start, end = value.split("-", 1)
    h1, m1 = start.strip().split(":")
    h2, m2 = end.strip().split(":")
    return dtime(int(h1), int(m1)), dtime(int(h2), int(m2))


@dataclass
class Settings:
    registry_url: str = "http://alice-source-registry:8012"
    registry_timeout_seconds: float = 120
    gateway_url: str = "http://alice-llm-gateway:8011"
    gateway_key: str = ""
    model: str = ""
    postgres_dsn: str = ""
    language: str = "de"
    concurrency: int = 1
    poll_seconds: float = 10
    heartbeat_seconds: float = 60
    llm_timeout_seconds: float = 900
    llm_retry_seconds: float = 60
    max_tokens: int = 8192
    source_chars: int = 20000  # context limit: longer sources go in sections of at most this size
    max_candidates: int = 12  # existing pages handed to the LLM
    max_statements: int = 80  # statements per candidate page shown (the rest is only counted)
    registry_grace_seconds: float = 60
    backlog_released: bool = False  # the admin releases the backlog after the sample (AK-34)
    backlog_window: str = "01:00-06:00"
    timezone: str = "Europe/Berlin"
    backlog_refresh_seconds: float = 900
    batch_commits: bool = True  # backlog and rebuild: collective commits (AK-38)

    @property
    def language_name(self) -> str:
        return LANGUAGE_NAMES.get(self.language, self.language)

    def in_window(self, now: datetime | None = None) -> bool:
        start, end = parse_window(self.backlog_window)
        t = (now or datetime.now(ZoneInfo(self.timezone))).astimezone(ZoneInfo(self.timezone)).time()
        return start <= t < end if start <= end else (t >= start or t < end)

    @classmethod
    def from_env(cls) -> "Settings":
        env = os.environ
        d = cls()

        def num(name, default, typ=float):
            raw = env.get(name)
            return typ(raw) if raw not in (None, "") else default

        def flag(name, default):
            raw = env.get(name)
            return default if raw in (None, "") else raw.strip().lower() in ("1", "true", "yes", "on")

        s = cls(
            registry_url=(env.get("REGISTRY_URL") or d.registry_url).rstrip("/"),
            gateway_url=(env.get("LLM_GATEWAY_URL") or d.gateway_url).rstrip("/"),
            gateway_key=env.get("LLM_GATEWAY_KEY") or "",
            model=env.get("WIKI_MODEL") or "",
            postgres_dsn=env.get("POSTGRES_DSN") or "",
            language=(env.get("WIKI_LANGUAGE") or d.language).strip().lower(),
            concurrency=max(1, num("WIKI_CONCURRENCY", d.concurrency, int)),
            poll_seconds=num("WIKI_POLL_SECONDS", d.poll_seconds),
            heartbeat_seconds=num("WIKI_HEARTBEAT_SECONDS", d.heartbeat_seconds),
            llm_timeout_seconds=num("WIKI_LLM_TIMEOUT_SECONDS", d.llm_timeout_seconds),
            llm_retry_seconds=num("WIKI_LLM_RETRY_SECONDS", d.llm_retry_seconds),
            max_tokens=num("WIKI_MAX_TOKENS", d.max_tokens, int),
            source_chars=max(2000, num("WIKI_SOURCE_CHARS", d.source_chars, int)),
            max_candidates=max(1, num("WIKI_MAX_CANDIDATES", d.max_candidates, int)),
            max_statements=max(10, num("WIKI_MAX_STATEMENTS", d.max_statements, int)),
            registry_grace_seconds=num("WIKI_REGISTRY_GRACE_SECONDS", d.registry_grace_seconds),
            backlog_released=flag("WIKI_BACKLOG_RELEASED", d.backlog_released),
            backlog_window=env.get("WIKI_BACKLOG_WINDOW") or d.backlog_window,
            timezone=env.get("WIKI_TIMEZONE") or d.timezone,
            backlog_refresh_seconds=num("WIKI_BACKLOG_REFRESH_SECONDS", d.backlog_refresh_seconds),
            batch_commits=flag("WIKI_BATCH_COMMITS", d.batch_commits),
        )
        parse_window(s.backlog_window)
        return s
