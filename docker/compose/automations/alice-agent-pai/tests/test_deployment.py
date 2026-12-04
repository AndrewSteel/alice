"""AK-13/AK-14: both prototypes start only with the compose profile, have a healthcheck, no published port and no
nginx route; configuration only from the environment (.env.example holds placeholders)."""
import glob
import os
import re

import pytest

AUTOMATIONS = os.path.join(os.path.dirname(__file__), "..", "..")
NGINX = os.path.join(AUTOMATIONS, "..", "infra", "nginx")
PROTOTYPES = ["alice-agent-pai", "alice-agent-dsh"]


def read(*parts):
    with open(os.path.join(AUTOMATIONS, *parts), encoding="utf-8") as f:
        return f.read()


@pytest.mark.parametrize("name", PROTOTYPES)
def test_compose_profile_healthcheck_no_ports(name):
    compose = read(name, "compose.yml")
    assert re.search(r'^\s+profiles:\s*\["agent-spike"\]', compose, re.M)
    assert "healthcheck:" in compose and "/health" in compose
    assert not re.search(r"^\s+ports:", compose, re.M)
    assert 'restart: "no"' in compose              # not a permanent service


@pytest.mark.parametrize("name", PROTOTYPES)
def test_no_nginx_route(name):
    for path in glob.glob(os.path.join(NGINX, "**", "*"), recursive=True):
        if os.path.isfile(path) and not path.endswith((".png", ".ico", ".woff2")):
            try:
                assert name not in open(path, encoding="utf-8").read(), path
            except UnicodeDecodeError:
                pass


@pytest.mark.parametrize("name", PROTOTYPES)
def test_env_example_has_placeholders_for_all_settings(name):
    env = read(name, ".env.example")
    for key in ("LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL", "SEARCH_TOOLS_URL", "WIKI_TOOLS_URL", "CALENDAR_URL",
                "TOOL_USER_ID", "CALENDAR_TOKEN", "CLAUDE_BIN"):
        assert re.search(rf"^{key}=", env, re.M), key
    assert "changeme" in env


def test_makefile_lists_the_prototypes():
    makefile = open(os.path.join(AUTOMATIONS, "..", "scripts", "Makefile"), encoding="utf-8").read()
    for name in PROTOTYPES:
        assert f"automations/{name}" in makefile
