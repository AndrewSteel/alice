"""Image description through alice-llm-gateway (OpenAI compatible /v1/chat/completions, PROJ-111).

One call per image (AK-18) answers description, short title and the text in the image as JSON.
Panoramas: one call per tile plus one text-only call that merges them (AK-23). All or nothing:
any failed call fails the whole description (AK-24).
A transcription that does not end (dense or upside-down text: answer cut off at the length limit or no
JSON) is followed at once by a second call without the transcription (AK-49/50).
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass

import httpx

from .errors import Preempted, TransientError

_THINK = re.compile(r"<think>.*?</think>", re.S | re.I)
_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.I)
MIN_DESCRIPTION_CHARS = 20
TITLE_MAX = 80
REPEAT_PENALTY = 1.1  # damps repetition loops when transcribing (AK-51)
TEXT_RULE = ("wörtliche Abschrift gut lesbaren Texts{where}, Zeilen mit \\n getrennt, höchstens etwa 3000 "
             "Zeichen, jede Zeile nur einmal; leer, wenn kein Text lesbar ist")

RULES = (
    "Regeln:\n"
    "- Schreibe auf Deutsch.\n"
    "- Beschreibe ausführlich (etwa 800 bis 1500 Zeichen): Motiv, Personen (Anzahl, Tätigkeit, Kleidung; "
    "niemals wer sie sind), Umgebung, Architektur, Licht, Stimmung und Jahreszeit.\n"
    "- Nenne Orte, Städte, Gebäude oder Sehenswürdigkeiten nur, wenn sie eindeutig erkennbar sind, "
    "z. B. durch eine Beschriftung im Bild, oder wenn sie unten als Aufnahmeort angegeben sind. "
    "Sonst beschreibe sie neutral (z. B. „ein historisches Tor“), rate keine Namen.\n"
    "- Identifiziere keine Personen.\n"
)

SINGLE_PROMPT = (
    "Du beschreibst ein Foto für ein privates Bildarchiv.\n" + RULES +
    "Antworte nur mit einem JSON-Objekt mit genau diesen Schlüsseln:\n"
    '{"description": "<ausführliche Beschreibung>", '
    '"title": "<kurzer Titel aus wenigen Wörtern, ohne Datum>", '
    '"text_in_image": "<' + TEXT_RULE.format(where=" im Bild") + '>"}'
)

SINGLE_PROMPT_NO_TEXT = (
    "Du beschreibst ein Foto für ein privates Bildarchiv.\n" + RULES +
    "Schreibe keinen Text aus dem Bild ab.\n"
    "Antworte nur mit einem JSON-Objekt mit genau diesen Schlüsseln:\n"
    '{"description": "<ausführliche Beschreibung>", '
    '"title": "<kurzer Titel aus wenigen Wörtern, ohne Datum>"}'
)

TILE_PROMPT = (
    "Dies ist Ausschnitt {i} von {n} eines Panoramabilds ({direction}).\n" + RULES +
    "Beschreibe nur diesen Ausschnitt in 3 bis 5 Sätzen. Antworte nur mit einem JSON-Objekt:\n"
    '{{"description": "<Beschreibung des Ausschnitts>", '
    '"text_in_image": "<' + TEXT_RULE.format(where=" in diesem Ausschnitt") + '>"}}'
)

TILE_PROMPT_NO_TEXT = (
    "Dies ist Ausschnitt {i} von {n} eines Panoramabilds ({direction}).\n" + RULES +
    "Beschreibe nur diesen Ausschnitt in 3 bis 5 Sätzen, ohne Text aus dem Bild abzuschreiben. "
    "Antworte nur mit einem JSON-Objekt:\n"
    '{{"description": "<Beschreibung des Ausschnitts>"}}'
)

MERGE_PROMPT = (
    "Die folgenden Texte beschreiben nacheinander überlappende Ausschnitte eines einzigen Panoramabilds, "
    "{direction}.\n" + RULES +
    "Fasse sie zu einer zusammenhängenden Beschreibung des ganzen Bildes zusammen (eine Szene, keine "
    "Aufzählung der Ausschnitte; was in mehreren Ausschnitten vorkommt, nur einmal). Führe die Abschriften "
    "zu einer zusammen, ohne Wiederholungen aus den Überlappungen.\n"
    "Antworte nur mit einem JSON-Objekt mit genau diesen Schlüsseln:\n"
    '{{"description": "<ausführliche Beschreibung>", "title": "<kurzer Titel aus wenigen Wörtern>", '
    '"text_in_image": "<zusammengeführte wörtliche Abschrift, höchstens etwa 3000 Zeichen, sonst leer>"}}'
    '\n\n{parts}'
)


def place_hint(location: dict | None) -> str:
    """`Aufnahmeort laut GPS: <city>, <country>` (AK-19); empty without a place."""
    if not isinstance(location, dict):
        return ""
    parts = [str(location.get(k)).strip() for k in ("city", "country")
             if isinstance(location.get(k), str) and location.get(k).strip()]
    return f"\nAufnahmeort laut GPS (Hinweis): {', '.join(parts)}." if parts else ""


@dataclass
class Description:
    description: str
    title: str
    text: str
    model: str
    text_skipped: bool = False  # second call without transcription (AK-49)


class AnswerUnusable(TransientError):
    """Answer cut off at the length limit or no JSON: the transcription may not have ended (AK-49)."""


class VisionUnavailable(TransientError):
    """Gateway not reachable, timeout, overloaded: failed attempt with backoff, plus a short pause."""


def parse_json(text: str) -> dict:
    text = _THINK.sub("", text or "").strip()
    text = _FENCE.sub("", text).strip()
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
        raise TransientError("Antwort des Vision-Modells ist kein JSON-Objekt")
    return {k.strip() if isinstance(k, str) else k: v for k, v in value.items()}


def _str(value) -> str:
    if isinstance(value, list):
        value = "\n".join(str(v) for v in value if v is not None)
    return value.strip() if isinstance(value, str) else ""


def clean_title(value: str) -> str:
    """One line, no en dash (it separates the place in the image title), at most TITLE_MAX chars."""
    t = " ".join(value.replace("–", "-").replace("—", "-").split()).strip(" \"'„“.#")
    if len(t) > TITLE_MAX:
        cut = t[:TITLE_MAX + 1]
        space = cut.rfind(" ")
        t = (cut[:space] if space > 0 else t[:TITLE_MAX]).rstrip(" -:;,.")
    return t


def clean_text(value: str) -> str:
    lines = [ln.rstrip() for ln in value.replace("\r\n", "\n").split("\n")]
    out = "\n".join(lines).strip("\n")
    return "" if out.strip().lower() in ("", "-", "keiner", "kein text", "none", "null", "leer") else out


def is_preempted(r: httpx.Response) -> bool:
    """PROJ-154: the gateway aborted the request for a chat reservation (own error type, not an LLM failure)."""
    if r.status_code != 503 or r.headers.get("x-alice-preempted") != "1":
        return False
    try:
        return r.json()["error"]["type"] == "preempted"
    except (ValueError, KeyError, TypeError):
        return False


class VisionClient:
    def __init__(self, base_url: str, key: str, model: str, timeout: float, max_tokens: int,
                 client: httpx.AsyncClient | None = None):
        self.model = model
        self.max_tokens = max_tokens
        self.headers = {"Authorization": f"Bearer {key}"} if key else {}
        self.http = client or httpx.AsyncClient(base_url=base_url, timeout=timeout)
        self.calls = 0

    async def close(self) -> None:
        await self.http.aclose()

    async def chat(self, content) -> tuple[str, str]:
        """(answer text, model name reported by the gateway)."""
        body = {"messages": [{"role": "user", "content": content}], "temperature": 0.3,
                "max_tokens": self.max_tokens, "stream": False, "response_format": {"type": "json_object"},
                "repeat_penalty": REPEAT_PENALTY,
                # Hybrid-thinking models think by default: that would block the GPU slot per image (AK-18)
                "chat_template_kwargs": {"enable_thinking": False}}
        if self.model:
            body["model"] = self.model
        self.calls += 1
        try:
            r = await self.http.post("/v1/chat/completions", json=body, headers=self.headers)
        except httpx.TimeoutException as exc:
            raise VisionUnavailable(f"Zeitüberschreitung beim LLM-Gateway ({exc.__class__.__name__})") from exc
        except httpx.TransportError as exc:
            raise VisionUnavailable(f"LLM-Gateway nicht erreichbar ({exc.__class__.__name__})") from exc
        if is_preempted(r):
            raise Preempted("LLM-Gateway hat die Anfrage für den Chat abgebrochen")
        if r.status_code in (401, 403, 429) or r.status_code >= 500:
            raise VisionUnavailable(f"LLM-Gateway antwortet {r.status_code}")
        if r.status_code >= 400:
            raise TransientError(f"LLM-Gateway lehnt die Anfrage ab ({r.status_code}): {r.text[:300]}")
        try:
            data = r.json()
            text = data["choices"][0]["message"]["content"] or ""
            finish = data["choices"][0].get("finish_reason")
        except (ValueError, KeyError, IndexError, TypeError, AttributeError):
            raise TransientError("Antwort des Gateways ohne Inhalt") from None
        if finish == "length":
            raise AnswerUnusable("Antwort des Vision-Modells an der Längengrenze abgeschnitten")
        if not text.strip():
            raise TransientError("Vision-Modell antwortet leer")
        model = data.get("model") if isinstance(data.get("model"), str) and data.get("model").strip() else ""
        return text, (model.strip() or self.model)

    @staticmethod
    def _image(prompt: str, jpeg_b64: str) -> list[dict]:
        return [{"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{jpeg_b64}"}}]

    async def _json(self, content) -> tuple[dict, str]:
        text, model = await self.chat(content)
        return parse_json(text), model

    async def _with_fallback(self, content, fallback) -> tuple[dict, str, bool]:
        """(answer, model, transcription skipped). On a cut-off or non-JSON answer one more call at once
        without the transcription (AK-49); if that fails too, its error counts (AK-50)."""
        try:
            data, model = await self._json(content)
            return data, model, False
        except AnswerUnusable:
            data, model = await self._json(fallback)
            data.pop("text_in_image", None)
            return data, model, True

    async def describe(self, jpegs: list[str], landscape: bool, location: dict | None, progress=None) -> Description:
        hint = place_hint(location)
        skipped = False
        if len(jpegs) == 1:
            data, model, skipped = await self._with_fallback(self._image(SINGLE_PROMPT + hint, jpegs[0]),
                                                             self._image(SINGLE_PROMPT_NO_TEXT + hint, jpegs[0]))
        else:
            direction = "von links nach rechts" if landscape else "von oben nach unten"
            parts = []
            for i, jpeg in enumerate(jpegs, start=1):
                if progress:
                    progress(f"Teilbild {i}/{len(jpegs)}")
                fmt = dict(i=i, n=len(jpegs), direction=direction)
                part, _, cut = await self._with_fallback(self._image(TILE_PROMPT.format(**fmt) + hint, jpeg),
                                                         self._image(TILE_PROMPT_NO_TEXT.format(**fmt) + hint, jpeg))
                skipped = skipped or cut
                desc = _str(part.get("description"))
                if len(desc) < MIN_DESCRIPTION_CHARS:
                    raise TransientError(f"Teilbild {i}: Beschreibung fehlt")
                parts.append((desc, clean_text(_str(part.get("text_in_image")))))
            if progress:
                progress("Zusammenfassung")
            listing = "\n\n".join(f"Ausschnitt {i}: {d}" + (f"\nText in Ausschnitt {i}:\n{t}" if t else "")
                                  for i, (d, t) in enumerate(parts, start=1))
            bare = "\n\n".join(f"Ausschnitt {i}: {d}" for i, (d, _) in enumerate(parts, start=1))
            data, model, cut = await self._with_fallback(
                MERGE_PROMPT.format(direction=direction, parts=listing) + hint,
                MERGE_PROMPT.format(direction=direction, parts=bare) + hint
                + "\nSchreibe keinen Text ab, lasse text_in_image leer.")
            skipped = skipped or cut
        description = _str(data.get("description"))
        title = clean_title(_str(data.get("title")))
        if len(description) < MIN_DESCRIPTION_CHARS:
            raise TransientError("Antwort ohne brauchbare Beschreibung")
        if not title:
            raise TransientError("Antwort ohne Titel")
        return Description(description=description, title=title, text=clean_text(_str(data.get("text_in_image"))),
                           model=model, text_skipped=skipped)
