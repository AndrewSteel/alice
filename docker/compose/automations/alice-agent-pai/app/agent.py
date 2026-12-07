"""Agent core on Pydantic AI: model + tools + loop. Tools come from the registry; the core knows no tool by name."""
from __future__ import annotations

import asyncio
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx
from openai import AsyncOpenAI
from pydantic_ai import Agent
from pydantic_ai.exceptions import ModelHTTPError, UsageLimitExceeded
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
    "Wiki-Seite) im Antworttext. Für Summen und Beträge nutze die exakten Abfragen oder calculate_value, rechne nie "
    "selbst. Kalender: Zeiträume über den range-Wert des Kalender-Werkzeugs (today, tomorrow, day_after_tomorrow, "
    "this_week, next_week, date, next), konkrete Tage als YYYY-MM-DD anhand des aktuellen Datums. "
    "Depotwert: Bestand je ISIN aus den Wertpapierabrechnungen (query_securities, Käufe minus Verkäufe), danach je "
    "ISIN genau ein Aufruf von cloud_research_price (dorthin geht nur die ISIN, nie Mengen, Beträge oder Namen), "
    "dann calculate_value mit allen Positionen. Nenne je Wertpapier Stückzahl, Kurs und Wert sowie die Summe. "
    "Meldet ein Werkzeug price_unavailable, nenne dieses Wertpapier ohne Wert und sage, dass der Kurs nicht "
    "ermittelt werden konnte; schätze nie. Sage, dass der Bestand aus den Abrechnungen berechnet ist und vom "
    "tatsächlichen Depot abweichen kann. Ist ein Werkzeug-Ergebnis gekürzt (truncated), behaupte keine "
    "Vollständigkeit. Antworte in der Sprache: {lang}.\n\n{now}")

_WEEKDAYS = {"de": ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"],
             "en": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]}
# Fixed texts the prototype itself adds to an answer (no LLM involved), per answer language
_TEXTS = {
    "de": {"now": "Aktuell: {weekday}, {date}, {time} Uhr, Zeitzone {tz}.",
           "depot": "Hinweis: Der Bestand ist aus den Wertpapierabrechnungen berechnet und kann vom tatsächlichen "
                    "Depotbestand abweichen.",
           "no_price": "Kein aktueller Kurs ermittelbar (ohne Wert, nichts geschätzt): {isins}.",
           "truncated": "Hinweis: Mindestens ein Ergebnis war zu groß und wurde gekürzt. Die Antwort ist nicht "
                        "vollständig.",
           "overflow": "Die Ergebnisse waren zu umfangreich für eine vollständige Auswertung. Die Antwort ist "
                       "unvollständig; bitte die Frage enger fassen (Zeitraum, Filter).",
           "limit": "Ich konnte die Frage im vorgesehenen Schritt- oder Zeitrahmen nicht vollständig beantworten.",
           "found": "Ermittelt: {what}.", "missing": "Es fehlt die abschließende Auswertung."},
    "en": {"now": "Now: {weekday}, {date}, {time}, time zone {tz}.",
           "depot": "Note: the holdings are calculated from the securities settlements and may differ from the "
                    "actual depot.",
           "no_price": "No current price available (no value, nothing estimated): {isins}.",
           "truncated": "Note: at least one result was too large and was cut. The answer is not complete.",
           "overflow": "The results were too large for a complete evaluation. The answer is incomplete; please "
                       "narrow the question (period, filter).",
           "limit": "I could not answer the question completely within the step or time limit.",
           "found": "Determined: {what}.", "missing": "The final evaluation is missing."},
}


def texts(lang: str) -> dict:
    return _TEXTS.get(lang, _TEXTS["en"])


def now_context(now: datetime, lang: str) -> str:
    """Date, weekday and time zone for the LLM (AK-25): the model must not guess them."""
    days = _WEEKDAYS.get(lang, _WEEKDAYS["en"])
    return texts(lang)["now"].format(weekday=days[now.weekday()], date=now.strftime("%Y-%m-%d"),
                                     time=now.strftime("%H:%M"), tz=str(now.tzinfo))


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
                return await registry.timed(trace, spec["name"], args, registry.call_http_tool(spec, args, s, client),
                                            s.tool_result_max_chars)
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


_CONTEXT_HINTS = ("context", "too long", "maximum", "exceed", "token")


def _is_context_error(exc: ModelHTTPError) -> bool:
    return exc.status_code in (400, 413) and any(h in str(exc.body).lower() + str(exc).lower() for h in _CONTEXT_HINTS)


def _partial(trace: Trace, lang: str, head: str) -> str:
    """Answer when the run stops early: what was determined, what is missing. Never empty (EC-8)."""
    t = texts(lang)
    names = [c["name"] for c in trace.tool_calls]
    prices = [f"{c['result']['isin']} = {c['result']['price']} {c['result']['currency']}" for c in trace.tool_calls
              if c["name"] == "cloud_research_price" and "price" in (c["result"] or {})]
    what = ", ".join(sorted({n for n in names})) or "-"
    parts = [head, t["found"].format(what=what + (f"; Kurse: {'; '.join(prices)}" if prices else "")), t["missing"]]
    return " ".join(parts)


def _finish(answer: str, trace: Trace, lang: str) -> str:
    """Fixed notes that must not depend on the wording of the model: depot hint, securities without price, cut results."""
    t = texts(lang)
    used = {c["name"] for c in trace.tool_calls}
    notes = []
    if used & {"cloud_research_price", "calculate_value"} and t["depot"] not in answer \
            and "abweich" not in answer and "differ" not in answer:
        notes.append(t["depot"])
    missing = sorted({(c["arguments"] or {}).get("isin", "") for c in trace.tool_calls
                      if c["name"] == "cloud_research_price" and (c["result"] or {}).get("error") == "price_unavailable"}
                     - {""})
    missing = [i for i in missing if i.upper() not in answer.upper()]
    if missing:
        notes.append(t["no_price"].format(isins=", ".join(missing)))
    if any(isinstance(c["result"], dict) and c["result"].get("truncated") for c in trace.tool_calls):
        notes.append(t["truncated"])
    return "\n".join([answer, *notes]) if notes else answer


async def ask(question: str, s: Settings, client: httpx.AsyncClient, model=None, clock=None) -> dict:
    trace = Trace()
    now = clock() if clock else datetime.now(ZoneInfo(s.timezone))
    lang = s.language
    agent = Agent(model or build_model(s), system_prompt=SYSTEM.format(lang=lang, now=now_context(now, lang)),
                  tools=build_tools(s, trace, client),
                  model_settings=OpenAIChatModelSettings(
                      extra_body={} if s.llm_thinking else {"chat_template_kwargs": {"enable_thinking": False}}))
    try:
        result = await asyncio.wait_for(
            agent.run(question, usage_limits=UsageLimits(request_limit=s.max_steps)), s.request_timeout)
        answer = _finish(result.output, trace, lang)
    except (UsageLimitExceeded, asyncio.TimeoutError):
        answer = _finish(_partial(trace, lang, texts(lang)["limit"]), trace, lang)
    except ModelHTTPError as exc:
        if not _is_context_error(exc):
            raise
        # the LLM refused the request as too large: answer with what we have instead of failing (AK-26)
        answer = _finish(_partial(trace, lang, texts(lang)["overflow"]), trace, lang)
    return {"answer": answer, "sources": sources.from_tool_calls(trace.tool_calls),
            "tool_calls": trace.tool_calls, "cloud_calls": trace.cloud_calls, "duration_ms": trace.elapsed_ms()}
