"""AK-9: the prototype offers the LLM exactly the tools alice-chat-stream offers a user of the role `haushalt`
(PROJ-128 archive tools, PROJ-132 wiki tools, calendar reading): same names, parameters, descriptions.

The chat code is loaded from the repo (its `memory` module, which needs a database, is stubbed). If somebody changes a
tool of the chat version, this test fails; the prototype's registry (app/tools.json) must be brought to the same state
before the next measurement run (EC-9)."""
import importlib.util
import os
import sys
import types

import httpx

from app import agent, registry
from app.trace import Trace

CHAT_APP = os.path.join(os.path.dirname(__file__), "..", "..", "alice-chat-stream", "app")
PROTOTYPE_ONLY = {"cloud_research_price", "calculate_value"}


def load_chat():
    pkg = types.ModuleType("chat_app")
    pkg.__path__ = [CHAT_APP]
    sys.modules["chat_app"] = pkg
    sys.modules["chat_app.memory"] = types.ModuleType("chat_app.memory")
    mods = {}
    for name in ("tools", "calendar_tools"):
        spec = importlib.util.spec_from_file_location(f"chat_app.{name}", os.path.join(CHAT_APP, f"{name}.py"))
        mods[name] = module = importlib.util.module_from_spec(spec)
        sys.modules[f"chat_app.{name}"] = module
        spec.loader.exec_module(module)
    return mods["tools"], mods["calendar_tools"]


def chat_tools_for_haushalt() -> dict:
    tools, calendar = load_chat()
    offered = {t["function"]["name"]: t["function"] for t in tools.tool_schema(archive_access=True)
               if t["function"]["name"] in tools.ARCHIVE_TOOLS | tools.WIKI_TOOLS}
    offered.update({t["function"]["name"]: t["function"] for t in calendar.schema()
                    if t["function"]["name"] == "calendar_list_events"})      # reading only
    return offered


def test_registry_equals_the_tools_of_the_chat_version():
    chat = chat_tools_for_haushalt()
    proto = {s["name"]: s for s in registry.load_registry()}
    assert set(proto) == set(chat), (set(proto) ^ set(chat))
    for name, fn in chat.items():
        assert proto[name]["description"] == fn["description"], name
        assert proto[name]["parameters"] == fn["parameters"], name


def test_chat_still_offers_tools_beyond_the_compared_scope_only_as_known():
    """A new archive or wiki tool in the chat is covered above (it is in ARCHIVE_TOOLS/WIKI_TOOLS). Anything else the
    chat offers must be known here, so a new tool group cannot slip through unnoticed."""
    tools, calendar = load_chat()
    others = {t["function"]["name"] for t in tools.tool_schema(archive_access=True)} \
        - tools.ARCHIVE_TOOLS - tools.WIKI_TOOLS
    assert others <= {"remember", "recall", "home_assistant"}
    assert set(calendar.TOOL_ROUTES) == {"calendar_list_events", "calendar_create_event", "calendar_update_event",
                                         "calendar_delete_event", "calendar_confirm_delete"}


async def test_what_the_llm_receives_matches_the_chat(make_settings, llm):
    chat = chat_tools_for_haushalt()
    async with httpx.AsyncClient() as client:
        await agent.ask("Wie hoch war die Stromrechnung 2024?", make_settings(), client)
    sent = {t["function"]["name"]: t["function"] for t in llm.requests[0]["body"]["tools"]}
    assert set(sent) == set(chat) | PROTOTYPE_ONLY
    for name, fn in chat.items():
        assert sent[name]["description"] == fn["description"], name
        # Pydantic AI adds "additionalProperties": false at the top level; nothing else may differ
        assert {k: v for k, v in sent[name]["parameters"].items() if k != "additionalProperties"} == fn["parameters"], name


def test_tool_objects_are_built_from_the_registry_only(make_settings):
    async def build():
        async with httpx.AsyncClient() as client:
            return agent.build_tools(make_settings(), Trace(), client)
    import asyncio
    names = {t.name for t in asyncio.run(build())}
    assert names == {s["name"] for s in registry.load_registry()} | PROTOTYPE_ONLY
