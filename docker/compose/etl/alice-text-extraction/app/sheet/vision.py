"""Sheet music recognition through alice-llm-gateway (OpenAI compatible /v1/chat/completions, PROJ-111).

One call per document with exactly one image: the first page. The call goes out with the background key of
this service and without thinking. Unclear answers count as "no sheet music".
"""
from __future__ import annotations

import base64
import json
import re
import unicodedata
from dataclasses import dataclass, field

import httpx

_THINK = re.compile(r"<think>.*?</think>", re.S | re.I)
_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.I)
NAMES = ("title", "composer", "lyricist", "arranger", "performer", "first_line")
EMPTY = {"", "-", "–", "—", "null", "none", "n/a", "na", "unbekannt", "unknown", "keine", "kein", "leer"}
VALUE_MAX = 200

PROMPT = (
    "Du siehst die erste Seite eines Dokuments. Entscheide, ob es ein Notenblatt ist (Notenzeilen mit Noten, "
    "auch das Deckblatt einer Notenausgabe oder eines Liederhefts). Nicht gemeint sind Briefe, Artikel, "
    "Formulare, Programmhefte oder Liedblätter nur mit Text und Akkorden: Einzelne Notenzeilen oder Notensymbole "
    "als Schmuck oder Beispiel machen ein Dokument nicht zum Notenblatt. Bist du nicht sicher, antworte false.\n"
    "Ist es ein Notenblatt, lies diese Angaben vom Blatt ab: Titel des Stücks bzw. Hefts, Komponist, Textdichter, "
    "Bearbeiter, Interpret, erste Liedzeile.\n"
    "Regeln:\n"
    "- Der Dateiname des Dokuments lautet: {filename}\n"
    "- Das Bild hat Vorrang. Den Dateinamen darfst du nutzen, um undeutlich lesbare Namen richtig zu schreiben "
    "oder fehlende Angaben zu füllen.\n"
    "- Ergänze nichts aus deinem eigenen Wissen: Es zählt nur, was auf dem Blatt oder im Dateinamen steht. "
    "Lass jeden Wert leer (\"\"), den du nicht sicher lesen kannst. Schreibe die Noten selbst nicht ab.\n"
    "- Bei zwei Stücken auf der Seite zählt das erste.\n"
    "- Steht ein Name oder Titel in nicht lateinischer Schrift, schreibe ihn in Originalschrift und gib die "
    "lateinische Umschrift im Feld mit der Endung _latin an; sonst bleibt dieses Feld leer.\n"
    "Antworte nur mit einem JSON-Objekt mit genau diesen Schlüsseln:\n"
    '{{"is_sheet_music": true oder false, "title": "", "title_latin": "", "composer": "", "composer_latin": "", '
    '"lyricist": "", "lyricist_latin": "", "arranger": "", "arranger_latin": "", "performer": "", '
    '"performer_latin": "", "first_line": "", "first_line_latin": ""}}'
)


class GatewayUnavailable(Exception):
    """Gateway not reachable, timeout, overloaded or key rejected: wait, no failed attempt (AK-27)."""


class Preempted(Exception):
    """PROJ-154: the gateway aborted the call for a chat reservation: hand the work back at once."""


class AnswerUnusable(Exception):
    """Empty answer, cut off, no JSON or the gateway rejected the request: failed attempt with backoff (AK-28)."""


@dataclass
class Verdict:
    sheet: bool
    info: dict = field(default_factory=dict)  # cleaned names, only non-empty values
    model: str = ""


def is_latin(text: str) -> bool:
    letters = [c for c in text if c.isalpha()]
    return all(unicodedata.name(c, "").startswith("LATIN") for c in letters)


def _clean(value) -> str:
    if isinstance(value, list):
        value = ", ".join(str(v) for v in value if v is not None)
    if not isinstance(value, str):
        return ""
    text = " ".join(value.split()).strip(" \"'„“")
    if text.lower() in EMPTY:
        return ""
    return text[:VALUE_MAX].rstrip()


def parse_json(text: str) -> dict:
    text = _FENCE.sub("", _THINK.sub("", text or "").strip()).strip()
    try:
        value = json.loads(text)
    except ValueError:
        start, end = text.find("{"), text.rfind("}")
        if start < 0 or end <= start:
            raise AnswerUnusable("Antwort des Vision-Modells ist kein JSON") from None
        try:
            value = json.loads(text[start:end + 1])
        except ValueError:
            raise AnswerUnusable("Antwort des Vision-Modells ist kein JSON") from None
    if not isinstance(value, dict):
        raise AnswerUnusable("Antwort des Vision-Modells ist kein JSON-Objekt")
    return {k.strip() if isinstance(k, str) else k: v for k, v in value.items()}


def is_preempted(r: httpx.Response) -> bool:
    if r.status_code != 503 or r.headers.get("x-alice-preempted") != "1":
        return False
    try:
        return r.json()["error"]["type"] == "preempted"
    except (ValueError, KeyError, TypeError):
        return False


def read_verdict(data: dict, model: str) -> Verdict:
    """Only an explicit `true` makes a sheet; every other answer (false, missing, "maybe") does not."""
    flag = data.get("is_sheet_music")
    sheet = flag is True or (isinstance(flag, str) and flag.strip().lower() in ("true", "ja", "yes"))
    if not sheet:
        return Verdict(False, {}, model)
    info: dict[str, str] = {}
    for name in NAMES:
        value = _clean(data.get(name))
        if value:
            info[name] = value
            latin = _clean(data.get(f"{name}_latin"))
            if latin and latin != value and not is_latin(value) and is_latin(latin):
                info[f"{name}_latin"] = latin
    return Verdict(True, info, model)


class SheetVision:
    def __init__(self, base_url: str, key: str, model: str, timeout: float, max_tokens: int = 1024,
                 client: httpx.AsyncClient | None = None):
        self.model = model
        self.max_tokens = max_tokens
        self.headers = {"Authorization": f"Bearer {key}"} if key else {}
        self.http = client or httpx.AsyncClient(base_url=base_url, timeout=timeout)
        self.calls = 0

    async def close(self) -> None:
        await self.http.aclose()

    async def look(self, jpeg: bytes, filename: str) -> Verdict:
        prompt = PROMPT.format(filename=filename or "(unbekannt)")
        content = [{"type": "text", "text": prompt},
                   {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(jpeg).decode()}}]
        body = {"messages": [{"role": "user", "content": content}], "temperature": 0.0,
                "max_tokens": self.max_tokens, "stream": False, "response_format": {"type": "json_object"},
                # hybrid-thinking models think by default: that would block the GPU slot for nothing
                "chat_template_kwargs": {"enable_thinking": False}}
        if self.model:
            body["model"] = self.model
        self.calls += 1
        try:
            r = await self.http.post("/v1/chat/completions", json=body, headers=self.headers)
        except httpx.TimeoutException as exc:
            raise GatewayUnavailable(f"Zeitüberschreitung beim LLM-Gateway ({exc.__class__.__name__})") from exc
        except httpx.TransportError as exc:
            raise GatewayUnavailable(f"LLM-Gateway nicht erreichbar ({exc.__class__.__name__})") from exc
        if is_preempted(r):
            raise Preempted("LLM-Gateway hat die Anfrage für den Chat abgebrochen")
        if r.status_code in (401, 403, 429) or r.status_code >= 500:
            raise GatewayUnavailable(f"LLM-Gateway antwortet {r.status_code}")
        if r.status_code >= 400:
            raise AnswerUnusable(f"LLM-Gateway lehnt die Anfrage ab ({r.status_code}): {r.text[:200]}")
        try:
            data = r.json()
            text = data["choices"][0]["message"]["content"] or ""
            finish = data["choices"][0].get("finish_reason")
        except (ValueError, KeyError, IndexError, TypeError, AttributeError):
            raise AnswerUnusable("Antwort des Gateways ohne Inhalt") from None
        if finish == "length":
            raise AnswerUnusable("Antwort des Vision-Modells an der Längengrenze abgeschnitten")
        if not text.strip():
            raise AnswerUnusable("Vision-Modell antwortet leer")
        reported = data.get("model") if isinstance(data.get("model"), str) else ""
        return read_verdict(parse_json(text), reported.strip() or self.model)
