"""AK-13/AK-14: the prototype starts only with the compose profile, have a healthcheck, no published port and no
nginx route; configuration only from the environment (.env.example holds placeholders)."""
import glob
import os
import re

import pytest

AUTOMATIONS = os.path.join(os.path.dirname(__file__), "..", "..")
NGINX = os.path.join(AUTOMATIONS, "..", "infra", "nginx")
PROTOTYPES = ["alice-agent-pai"]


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
    for key in ("TIMEZONE", "TOOL_RESULT_MAX_CHARS", "REQUEST_TIMEOUT_SECONDS", "MAX_AGENT_STEPS",
                "CLOUD_TIMEOUT_SECONDS", "TOOL_TIMEOUT_SECONDS"):
        assert re.search(rf"^#?\s*{key}=", env, re.M), key


def test_dsh_prototype_is_gone():
    assert not os.path.exists(os.path.join(AUTOMATIONS, "alice-agent-dsh"))
    makefile = open(os.path.join(AUTOMATIONS, "..", "scripts", "Makefile"), encoding="utf-8").read()
    assert "alice-agent-dsh" not in makefile


def _env(path):
    out = {}
    for line in open(path, encoding="utf-8"):
        m = re.match(r"^([A-Z_]+)=(.*)$", line.strip())
        if m:
            out[m.group(1)] = m.group(2)
    return out


def _dockerfile_port(service):
    return re.search(r'"--port",\s*"(\d+)"', read(service, "Dockerfile")).group(1)


def test_env_example_matches_neighbours_and_chat_template():  # AK-27
    pai = _env(os.path.join(AUTOMATIONS, "alice-agent-pai", ".env.example"))
    chat = _env(os.path.join(AUTOMATIONS, "alice-chat-stream", ".env.example"))
    # same model as the chat template; LLM endpoint = chat's gateway URL + /v1
    assert pai["LLM_MODEL"] == chat["OLLAMA_MODEL"]
    assert pai["LLM_BASE_URL"] == chat["OLLAMA_URL"] + "/v1"
    pairs = [("LLM_BASE_URL", "alice-llm-gateway"), ("SEARCH_TOOLS_URL", "alice-search-tools"),
             ("WIKI_TOOLS_URL", "alice-wiki-view"), ("CALENDAR_URL", "alice-calendar")]
    for key, service in pairs:
        m = re.match(r"^http://([a-z-]+):(\d+)", pai[key])
        assert m, key
        assert m.group(1) == service, key                    # container name of the neighbour
        assert m.group(2) == _dockerfile_port(service), key  # port the neighbour really listens on
    # and the same addresses the chat uses for these services
    assert pai["SEARCH_TOOLS_URL"] == chat["ARCHIVE_TOOLS_URL"]
    assert pai["WIKI_TOOLS_URL"] == chat["WIKI_TOOLS_URL"]
    assert pai["CALENDAR_URL"] == chat["CALENDAR_URL"]


def test_makefile_lists_the_prototypes():
    makefile = open(os.path.join(AUTOMATIONS, "..", "scripts", "Makefile"), encoding="utf-8").read()
    for name in PROTOTYPES:
        assert f"automations/{name}" in makefile
