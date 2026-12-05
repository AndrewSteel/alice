"""Agent core on Pydantic AI: model + tools + loop. Tools come from the registry; the core knows no tool by name."""
from __future__ import annotations

import httpx
from openai import AsyncOpenAI
from pydantic_ai import Agent
from pydantic_ai.exceptions import UsageLimitExceeded
from pydantic_ai.models.openai import OpenAIChatModel, OpenAIChatModelSettings
from pydantic_ai.providers.openai import OpenAIProvider
from pydantic_ai.tools import Tool
from pydantic_ai.usage import UsageLimits

from . import cloud, local_tools, registry, sources
from .config import Settings
from .trace import Trace

SYSTEM = (
    "Du bist Alice, der Assistent eines Haushalts. Beantworte Fragen zu Dokumenten, Mails, Wiki und Terminen "
    "mit den Werkzeugen; rate nie. Nenne in der Antwort immer die Quelle (Titel des Dokuments, der Mail oder der "
    "Wiki-Seite). Für Summen und Beträge nutze die exakten Abfragen oder calculate_value, rechne nie selbst. "
    "Cloud-Recherche gibt es nur für den aktuellen Kurs einer ISIN (cloud_research_price); dorthin geht nur die "
    "ISIN. Meldet ein Werkzeug price_unavailable, nenne den Bestand und sage, dass der aktuelle Kurs nicht "
    "ermittelt werden konnte. Antworte in der Sprache: {lang}.")


def build_model(s: Settings) -> OpenAIChatModel:
    client = AsyncOpenAI(base_url=s.llm_base_url, api_key=s.llm_api_key or "none", timeout=s.llm_timeout,
                         max_retries=0)
    return OpenAIChatModel(s.llm_model, provider=OpenAIProvider(openai_client=client))


def _tool(name: str, description: str, schema: dict, fn) -> Tool:
    return Tool.from_schema(function=fn, name=name, description=description, json_schema=schema)


def build_tools(s: Settings, trace: Trace, client: httpx.AsyncClient) -> list[Tool]:
    tools: list[Tool] = []
    for spec in registry.load_registry():
        def make(spec=spec):
            async def run(**args):
                return await registry.timed(trace, spec["name"], args, registry.call_http_tool(spec, args, s, client))
            return run
        tools.append(_tool(spec["name"], spec["description"], spec["parameters"], make()))

    async def price(isin: str = "", **_ignored):
        # only the ISIN is taken over; anything else the model may pass is dropped here
        result = await cloud.research_price(isin, s, trace)
        trace.tool("cloud_research_price", {"isin": isin}, result, 0)
        return result

    async def value(positions: list):
        result = local_tools.calculate_value(positions)
        trace.tool("calculate_value", {"positions": positions}, result, 0)
        return result

    tools.append(_tool("cloud_research_price", cloud.DESCRIPTION, cloud.SCHEMA, price))
    tools.append(_tool("calculate_value", local_tools.DESCRIPTION, local_tools.SCHEMA, value))
    return tools


async def ask(question: str, s: Settings, client: httpx.AsyncClient, model=None) -> dict:
    trace = Trace()
    agent = Agent(model or build_model(s), system_prompt=SYSTEM.format(lang=s.language),
                  tools=build_tools(s, trace, client),
                  model_settings=OpenAIChatModelSettings(
                      extra_body={} if s.llm_thinking else {"chat_template_kwargs": {"enable_thinking": False}}))
    try:
        result = await agent.run(question, usage_limits=UsageLimits(request_limit=s.max_steps))
        answer = result.output
    except UsageLimitExceeded:
        answer = "Ich konnte die Frage in der vorgesehenen Zahl von Schritten nicht beantworten."
    return {"answer": answer, "sources": sources.from_tool_calls(trace.tool_calls),
            "tool_calls": trace.tool_calls, "cloud_calls": trace.cloud_calls, "duration_ms": trace.elapsed_ms()}
