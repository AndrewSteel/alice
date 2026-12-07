"""Cloud sub-agent (hybrid scenario, PROJ-136 pattern): `claude -p` gets ONLY the ISIN.

The tool takes nothing but the ISIN as parameter and builds the prompt itself, so no quantity, amount, name or
document content can reach the cloud, whatever the local model wants to pass. The complete prompt is logged.
"""
from __future__ import annotations

import asyncio
import re

from .config import Settings
from .trace import Trace

ISIN = re.compile(r"^[A-Z]{2}[A-Z0-9]{9}[0-9]$")
PRICE = re.compile(r"KURS=([0-9]+(?:[.,][0-9]+)?)\s+WAEHRUNG=([A-Z]{3})")
PROMPT = ("Ermittle mit der Websuche den aktuellen Börsenkurs des Wertpapiers mit der ISIN {isin}. "
          "Antworte ausschließlich im Format: KURS=<Zahl mit Punkt> WAEHRUNG=<ISO-Code>. "
          "Wenn du keinen Kurs findest, antworte: KEIN KURS.")

SCHEMA = {"type": "object", "properties": {"isin": {"type": "string", "description": "ISIN (12 Zeichen), z.B. aus query_securities"}},
          "required": ["isin"], "additionalProperties": False}
DESCRIPTION = ("Cloud-Recherche: ermittelt den aktuellen Kurs EINER ISIN im Internet. Nur die ISIN wird "
               "weitergegeben, nie Mengen, Beträge oder Namen. Den Wert berechnest du danach lokal (calculate_value).")


async def _stop(proc) -> None:
    if proc is not None and proc.returncode is None:
        proc.kill()
        await proc.wait()


async def research_price(isin: str, s: Settings, trace: Trace) -> dict:
    isin = (isin or "").strip().upper()
    if not ISIN.match(isin):
        return {"error": "invalid_parameter", "message": "Die ISIN ist ungültig (12 Zeichen erwartet)."}
    prompt = PROMPT.format(isin=isin)
    proc = None
    try:
        proc = await asyncio.create_subprocess_exec(
            s.claude_bin, "-p", prompt, "--allowedTools", "WebSearch",
            stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        out, _ = await asyncio.wait_for(proc.communicate(), s.cloud_timeout)
    except (OSError, asyncio.TimeoutError) as exc:
        await _stop(proc)
        trace.cloud(prompt, False, exc.__class__.__name__)
        return {"error": "price_unavailable", "isin": isin,
                "message": "Der aktuelle Kurs konnte nicht ermittelt werden. Nenne nur den Bestand, erfinde keinen Wert."}
    except asyncio.CancelledError:      # the whole request ran out of time: do not leave `claude` running
        await _stop(proc)
        raise
    text = out.decode("utf-8", "replace")
    m = PRICE.search(text)
    if proc.returncode != 0 or not m:
        trace.cloud(prompt, False, text[:200])
        return {"error": "price_unavailable", "isin": isin,
                "message": "Der aktuelle Kurs konnte nicht ermittelt werden. Nenne nur den Bestand, erfinde keinen Wert."}
    price = float(m.group(1).replace(",", "."))
    trace.cloud(prompt, True, {"price": price, "currency": m.group(2)})
    return {"isin": isin, "price": price, "currency": m.group(2)}
