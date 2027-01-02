"""
PROJ-151: answer quality of a single chat run — mechanisms that do not depend on the LLM following the prompt.

- `needs_search`: rule-based pre-decision "question about own data?" (no LLM run, a few regex matches). In doubt: search.
- `SearchState`: which stores (mails, documents, wiki) were searched and whether anything was found, so "nothing
  found" is only answered after all stores were searched.
- `user_terms` / `terms_missing`: concrete terms of the user, searched additionally when the LLM paraphrased them.
- `SourceBook`: short reference per hit (`S1`, …), the sources of an answer; `MarkerFilter` removes the LLM's
  markers `[S1]` from the stream; `sources_line` renders the "Sources:" line.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any

from . import fit, fixed_reply, mcp_guard

# --------------------------------------------------------------------------------------------------------------
# Pre-decision "own data or not"
# --------------------------------------------------------------------------------------------------------------


def fold(text: str) -> str:
    """Lower case without accents; umlauts as ae/oe/ue, ß as ss."""
    text = text.lower().replace("ß", "ss").replace("ä", "ae").replace("ö", "oe").replace("ü", "ue")
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


# Words that point to the archive (documents, mails, money, contracts) or the wiki.
_OWN_DATA = re.compile(
    r"rechnung|beleg|quittung|kontoauszug|e-?mail|\bmails?\b|\bpost von\b|\bbrief|vertrag|kuendigung|"
    r"dokument|unterlagen|\bwiki\b|gekostet|\bkosten\b|\bkostet\b|betrag|\bsumme\b|bezahlt|ueberwiesen|"
    r"abbuchung|buchung|\bkonto\b|\bdepot\b|aktie|steuer|versicherung|\bpolice\b|nebenkosten|abrechnung|"
    r"zaehler|garantie|archiv|\bpdf\b|anhang|teilnahme|gebuehr|bestellung|lieferung|absender|"
    r"\binvoice|\bbill\b|\bcontract|\bdocument|\bpaid\b|\bcost|\bemail|\bmail\b|\bletter\b|\binsurance|\btax\b|"
    r"wann kam|wann habe ich|wie viel habe ich|wieviel habe ich|how much did i|when did i get"
)

# Clearly no own data: smalltalk, maths, general knowledge, smart home, calendar, lists, timers.
_NOT_OWN_DATA = re.compile(
    r"^(hallo|hi|hey|moin|servus|guten (morgen|tag|abend)|gute nacht|danke|tschuess|hello|good (morning|evening)|thanks)\b|"
    r"wie geht'?s|wie geht es dir|wer bist du|was kannst du|\bwitz\b|erzaehl|how are you|tell me a joke|"
    r"\d+\s*(%|prozent)\s*(von|of)|\d\s*[+*/x×÷]\s*\d|\d\s-\s\d|wie viel (ist|sind|macht) \d|wieviel (ist|sind|macht) \d|"
    r"\brechne\b|wurzel|what is \d|"
    r"hauptstadt|einwohner|uebersetz|was bedeutet|was heisst|erklaer|definition|capital of|translate|"
    r"\blicht\b|\blampe|leuchte|heizung|thermostat|rollo|jalousie|steckdose|\bschalte|\bdimm|\bheller\b|"
    r"\bdunkler\b|\bmach\b.*\b(an|aus|auf|zu)\b$|turn (on|off)|\blights?\b|"
    # PROJ-150: states and sensors of the smart home (answered by the Home Assistant tools)
    r"wie (warm|kalt|feucht)|temperatur|luftfeuchtigkeit|\bsensor|automation|stromverbrauch|"
    r"(fenster|tuer|\btor|garage)\w*\b.*\b(offen|auf|zu|geschlossen|abgeschlossen)\b|"
    r"how (warm|cold|humid)|humidity|\b(window|door)\b.*\b(open|closed)\b|"
    r"kalender|\btermin|calendar|appointment|meeting|"
    r"einkaufsliste|\bliste\b|aufgabe|\btodo|\bsetz\b.*\bauf die\b|shopping list|"
    r"\btimer\b|wecker|stoppuhr|erinnere mich|remind me|in \d+ minuten"
)


# PROJ-165: pure courtesy / closing phrases ("Vielen Dank.", "Okay, bye"): the whole message consists of these
# words only. Any other word (a question, a topic) makes it a normal message again.
_PLEASANTRY_WORDS = frozenset({
    "vielen", "dank", "danke", "schoen", "dankeschoen", "sehr", "super", "alles", "klar", "okay", "ok", "passt",
    "prima", "bis", "spaeter", "dann", "tschuess", "tschues", "tschau", "ciao", "gute", "nacht", "gut", "und",
    "thank", "you", "thanks", "a", "lot", "bye", "goodbye", "good", "night", "great", "much", "so", "very",
})


def is_pleasantry(text: str) -> bool:
    """True when the folded message is only a thanks / closing phrase (at most 5 words, all from the list)."""
    words = re.sub(r"[^a-z0-9]+", " ", text).split()
    return 0 < len(words) <= 5 and all(w in _PLEASANTRY_WORDS for w in words)


def needs_search(message: str) -> bool:
    """True when the question concerns the household's own data, so the first round must run a search.
    Own-data words win over everything (mixed requests, EC-3); clear non-data requests are no search; every
    unsure case searches (a superfluous search costs seconds, an invented number costs trust)."""
    text = fold((message or "").strip())
    if not text or mcp_guard.is_confirmation(message):    # PROJ-150: "ja" answers Alice, it asks nothing
        return False
    if is_pleasantry(text):    # PROJ-165: a thanks is answered freely, no search
        return False
    if fixed_reply.is_speech_order(message):    # PROJ-167: "Sag bitte Hallo zu Oma" is no question about data
        return False
    if _OWN_DATA.search(text):
        return True
    return not _NOT_OWN_DATA.search(text)


# --------------------------------------------------------------------------------------------------------------
# PROJ-190: requests for pictures go straight to the image search
# --------------------------------------------------------------------------------------------------------------
IMAGE_TOOL = "search_images"
FOLLOWUP_MAX_WORDS = 8

# "Bild"/"Foto"/... as a word or as the end of a compound ("Urlaubsfotos"); not Bildschirm, Bilderrahmen, Bildung,
# Fotovoltaik, Fotograf (nothing may follow the stem except the plural ending).
_IMAGE_WORD = re.compile(
    r"\w*(?:bild|bilder|bildern|bildes|foto|fotos|aufnahme|aufnahmen|schnappschuss|schnappschuesse)\b|"
    r"\b(?:photos?|pictures?|images?|pics?|snapshots?)\b"
)
# Orders that merely mention a picture (devices, lists, timers, calendar entries, creating a picture): no image search.
_ORDER = re.compile(
    r"\bschalte|\bdimm|\bmach\b.*\b(an|aus|auf|zu)\b|turn (on|off)|switch (on|off)|\bsetz\b.*\bauf die\b|"
    r"\bauf die \w*liste|einkaufsliste|todo-?liste|shopping list|to (my|the) \w*\s?list|"
    r"\btimer\b|wecker|stoppuhr|erinner\w* mich|remind me|"
    r"termin\w* (eintragen|anlegen|erstellen|verschieb)|\btrag\b.*\bein\b|\bin (den|meinen) kalender|"
    r"(add|put)\b.*\b(calendar|appointment)|"
    r"\bmale\b|\bzeichne|\bdraw\b|\bpaint\b|(erstell|generier)\w* (mir )?(ein |eine )?(bild|foto)|"
    r"(create|generate|make) (me )?an? (image|picture|photo)"
)


def _is_order(text: str, message: str) -> bool:
    return (bool(_ORDER.search(text)) or mcp_guard.is_confirmation(message) or is_pleasantry(text)
            or fixed_reply.is_speech_order(message))


def _base_kind(message: str) -> str | None:
    """`image` / `mixed` for a message with a picture word (None for orders and everything else)."""
    text = fold((message or "").strip())
    if not text or not _IMAGE_WORD.search(text) or _is_order(text, message):
        return None
    return "mixed" if _OWN_DATA.search(text) else "image"


# Shapes of a real follow-up: "Und aus Peking?", "Und 3 aus Peking", "Und 2023?", "Mehr davon", "Noch mehr",
# "And from X?", "More". A count ("3", "drei", "noch 3") may stand before the preposition, also without "und".
_COUNT = (r"(?:\d{1,3}|ein(?:e[sn]?|s)?|zwei|drei|vier|fuenf|sechs|sieben|acht|neun|zehn|"
          r"one|two|three|four|five|six|seven|eight|nine|ten)")
_PREPOSITION = r"(?:aus|von|vom|in|im|am|auf|bei|fuer|nach|from|at|for|of|during)\b"
_FOLLOWUP_SHAPE = re.compile(
    rf"^\s*(?:und|and)\s+(?:noch\s+)?(?:{_COUNT}\s+(?:(?:weitere|more)\s+)?)?{_PREPOSITION}|"
    rf"^\s*(?:noch\s+)?{_COUNT}\s+(?:(?:weitere|more)\s+)?{_PREPOSITION}|"
    r"^\s*(?:und|and)\s+(?:19|20)\d\d\b|"
    r"^\s*(?:und\s+)?(?:letzte[sn]?|vorletzte[sn]?|diese[sn]?|last|this)\s+(?:jahr|monat|woche|sommer|winter|year|month|week|summer)\b|"
    r"^\s*(?:noch\s+)?(?:mehr|weitere|more|others?)\b(?:\s+(?:davon|bilder|fotos|of\s+(?:them|those)|images|photos|pictures))?\s*[?!.]*\s*$|"
    r"^\s*(?:zeig\w*\s+(?:mir\s+)?)?(?:noch\s+)?(?:mehr|weitere)\s+(?:davon|bilder|fotos)\b|"
    r"^\s*(?:show|any)\s+(?:me\s+)?more\b"
)


def _followup_candidate(message: str) -> bool:
    text = fold((message or "").strip())
    if not text or len(text.split()) > FOLLOWUP_MAX_WORDS or _IMAGE_WORD.search(text):
        return False
    if _is_order(text, message) or _OWN_DATA.search(text) or _NOT_OWN_DATA.search(text):
        return False
    return bool(_FOLLOWUP_SHAPE.search(text))    # only real follow-up shapes; other questions change the topic


def image_request(message: str, history: list[dict] | None = None) -> str | None:
    """PROJ-190: `image` (clear picture request), `mixed` (picture and archive word), `followup` (short question
    right after a picture request) or None. No LLM. The follow-up chain runs back through the user messages of the
    history: follow-ups only, up to a clear picture request; anything else in between breaks it (AK-9)."""
    kind = _base_kind(message)
    if kind:
        return kind
    if not _followup_candidate(message):
        return None
    earlier = [m.get("content") for m in (history or []) if isinstance(m, dict) and m.get("role") == "user"]
    for previous in reversed(earlier):    # unreadable or empty history: no follow-up (EC-4)
        if not isinstance(previous, str):
            return None
        if _base_kind(previous) == "image":
            return "followup"
        if not _followup_candidate(previous):
            return None
    return None


def image_retry_args(args: dict[str, Any], result: dict[str, Any]) -> dict[str, Any] | None:
    """PROJ-190 AK-13: arguments of the one second try when an image search with a location found nothing:
    the location becomes part of the search text; period, sort order and count stay."""
    location = str(args.get("location") or "").strip()
    if not location or "error" in result or has_hits(result):
        return None
    query = " ".join(p for p in (location, str(args.get("query") or "").strip()) if p)
    retry = {k: v for k, v in args.items() if k not in ("location", "query")}
    retry["query"] = query
    return retry


IMAGE_NOTE_NO_HITS = ("No matching images were found. Say so plainly in the user's language and name what was "
                      "searched (location, search text, period). Do not search other stores.")
IMAGE_NOTE_ERROR = ("The image search is currently not available. Say so in the user's language; do not say that "
                    "nothing was found.")
IMAGE_NOTE_RETRY = ("These images were found by image description, not by the location of the shot (the location "
                    "was searched as text). Tell the user this in their language and do not claim the images were "
                    "taken at that place.")


def annotate_image_result(result: dict[str, Any], *, retried: bool) -> None:
    """Instruction for the LLM in the result itself (in place)."""
    if "error" in result:
        result["note"] = IMAGE_NOTE_ERROR
    elif has_hits(result):
        if retried:
            result["match_basis"] = "image_description_not_location"
            result["note"] = IMAGE_NOTE_RETRY
    else:
        result["note"] = IMAGE_NOTE_NO_HITS


# --------------------------------------------------------------------------------------------------------------
# Search stores
# --------------------------------------------------------------------------------------------------------------
STORE_TOOLS: dict[str, tuple[str, ...]] = {
    "mail": ("search_emails",),
    "documents": ("search_documents", "query_bookings", "query_statements", "query_invoices", "query_contracts",
                  "query_securities", "query_documents"),
    "wiki": ("wiki_search",),
}
SOURCE_TOOLS = frozenset(t for names in STORE_TOOLS.values() for t in names) | {"wiki_read_page", "get_source_details"}
# tools whose query text may be paraphrased by the LLM; the user's own terms are searched additionally
TEXT_SEARCH_TOOLS = frozenset({"search_documents", "search_emails", "wiki_search"})


def store_of(tool: str) -> str | None:
    for store, names in STORE_TOOLS.items():
        if tool in names:
            return store
    return None


def hit_items(result: dict[str, Any]) -> list[dict]:
    """The hits of a result: list entries, or the evidence documents of a sum / count."""
    items: list[dict] = []
    for key in ("results", "evidence"):
        value = result.get(key)
        if isinstance(value, list):
            items += [i for i in value if isinstance(i, dict)]
    return items


def has_hits(result: dict[str, Any]) -> bool:
    if hit_items(result):
        return True
    if result.get("mode") == "summary":
        return any((t or {}).get("count") for t in result.get("totals") or []) or bool(result.get("total"))
    return False


class SearchState:
    """Which stores were searched in this request, whether anything was found or a search failed.
    `image_mode` (PROJ-190): None, `image`, `mixed` or `followup` (see `image_request`)."""

    def __init__(self, available_tools: set[str], image_mode: str | None = None) -> None:
        self.stores = {s for s, names in STORE_TOOLS.items() if any(n in available_tools for n in names)}
        self.image_mode = image_mode if IMAGE_TOOL in available_tools else None
        if self.image_mode == "image":
            self.stores = set()
        if self.image_mode:
            self.stores.add("images")
        self.searched: set[str] = set()
        self.found = False
        self.failed = False
        self.image_empty = False

    def record(self, tool: str, result: dict[str, Any]) -> None:
        if tool == IMAGE_TOOL:
            if not self.image_mode:
                return
            if "error" in result:
                self.failed = True
                return
            self.searched.add("images")
            if has_hits(result) or (result.get("total") or 0) > 0:
                if self.image_mode != "mixed":    # mixed: picture hits do not end the search (AK-11)
                    self.found = True
            else:
                self.image_empty = True
            return
        store = store_of(tool)
        if store is None:
            return
        if "error" in result:
            self.failed = True
            return
        self.searched.add(store)
        if has_hits(result):
            self.found = True

    @staticmethod
    def _tools_of(store: str) -> tuple[str, ...]:
        return (IMAGE_TOOL,) if store == "images" else STORE_TOOLS[store]

    def missing_tools(self, available: set[str]) -> list[str]:
        """Tools of the stores not searched yet — while nothing was found and no search failed (AK-6, EC-1)."""
        if self.found or self.failed or self.image_mode == "image":
            return []
        if self.image_mode == "followup" and self.image_empty:    # AK-15: nothing else is forced
            return []
        return [t for s in sorted(self.stores - self.searched) for t in self._tools_of(s) if t in available]

    def first_round_tools(self, available: set[str]) -> list[str]:
        if self.image_mode == "image":
            return [IMAGE_TOOL]
        names = [t for names in STORE_TOOLS.values() for t in names if t in available]
        return names + [IMAGE_TOOL] if self.image_mode else names


# --------------------------------------------------------------------------------------------------------------
# Terms of the user
# --------------------------------------------------------------------------------------------------------------
_STOP = {"wann", "was", "wie", "wer", "wo", "welche", "welcher", "welches", "welchen", "wieviel", "warum", "wieso",
         "habe", "hat", "gibt", "gab", "ist", "sind", "war", "hatte", "kann", "kannst", "sag", "zeig", "gib", "finde", "such", "suche", "mail", "mails",
         "email", "rechnung", "dokument", "wiki", "die", "der", "das", "ein", "eine", "ich", "mein", "meine",
         "what", "when", "how", "which", "who", "where", "did", "does", "show", "find", "tell", "the"}
_TOKEN = re.compile(r"[\w][\w\-]*", re.UNICODE)
_QUOTED = re.compile(r"[\"„“'‚‘»«]([^\"„“'‚‘»«]{3,60})[\"“”'’‘»«]")


def user_terms(message: str) -> list[str]:
    """Concrete terms of the user message: quoted text, words with digits and capitalised words (German nouns,
    names) that are no question or filler words. Never invented: only what the user wrote."""
    terms: list[str] = [q.strip() for q in _QUOTED.findall(message or "")]
    for m in _TOKEN.finditer(message or ""):
        word = m.group(0).strip("-")
        if len(word) < 3 or fold(word) in _STOP:
            continue
        # a capital letter at the start of a sentence says nothing
        sentence_start = not re.search(r"\w", (message or "")[:m.start()].rsplit(".", 1)[-1].rsplit("?", 1)[-1])
        if any(c.isdigit() for c in word) or (word[0].isupper() and not sentence_start):
            terms.append(word)
    out: list[str] = []
    for t in terms:
        if fold(t) not in {fold(o) for o in out}:
            out.append(t)
    return out[:6]


def terms_missing(query: str, terms: list[str]) -> bool:
    """True when there are user terms and none of them occurs in the search text of the LLM."""
    if not terms:
        return False
    q = fold(query or "")
    return not any(fold(t) in q for t in terms)


def item_key(item: dict) -> str | None:
    if item.get("source_id"):
        return str(item["source_id"])
    if item.get("id"):
        return f"wiki:{item['id']}"
    return None


def _full_hits(result: dict) -> list:
    """The hits before the tool shortened them (PROJ-183), otherwise the hits as delivered."""
    meta = result.get("_meta")
    full = meta.get("full_results") if isinstance(meta, dict) else None
    return full if isinstance(full, list) else result.get("results") or []


def merge_results(first: dict, extra: dict, limit: int) -> dict:
    """Add the hits of `extra` that `first` does not contain (result lists of the same tool). Each result keeps the
    limit on its own, both together may not: so the full hits are merged and shortened once, by the tools' rules."""
    hits = _full_hits(first)
    seen = {item_key(i) for i in hits if isinstance(i, dict)}
    added = [i for i in _full_hits(extra) if isinstance(i, dict) and item_key(i) not in seen]
    if not added:
        return first
    merged = {k: v for k, v in first.items() if k not in ("incomplete", "incomplete_note", "texts_shortened")}
    if isinstance(first.get("incomplete"), dict):  # the tool sets `more_available` when it leaves out hits itself
        merged["more_available"] = bool(first["incomplete"].get("found_at_least"))
    if isinstance(first.get("_meta"), dict):
        merged["_meta"] = {k: v for k, v in first["_meta"].items() if k != "full_results"}
    merged["results"] = hits + added
    merged["count"] = len(merged["results"])
    if isinstance(first.get("total"), int):
        merged["total"] = max(first["total"], len(merged["results"]))
    merged["also_searched_with_user_terms"] = True
    return fit.fit_list(merged, limit, "results",
                        [fit.passage_step(), fit.field_step("summary", "snippet"), fit.count_step("aliases")],
                        keep_full=True)


# --------------------------------------------------------------------------------------------------------------
# Sources
# --------------------------------------------------------------------------------------------------------------
FALLBACK_SOURCES = 3
SOURCES_LABEL = {"de": "Quellen:", "en": "Sources:"}


def _title_of(item: dict) -> str:
    for key in ("title", "filename"):
        if item.get(key):
            return str(item[key])
    parts = [str(item[k]) for k in ("counterparty", "bank_name", "security_name", "contract_partner") if item.get(k)]
    when = next((str(item[k])[:10] for k in ("booking_date", "invoice_date", "transaction_date", "period_from",
                                              "date", "document_date") if item.get(k)), None)
    label = " ".join(parts + ([when] if when else []))
    return label or str(item.get("source_id") or item.get("id") or "")


class SourceBook:
    """Hits of this request with a short reference each. A reference of an earlier tool call of the same request
    stays valid (EC-4); references of earlier requests are unknown here."""

    def __init__(self) -> None:
        self.by_ref: dict[str, dict] = {}
        self.by_key: dict[str, str] = {}
        self.ranked: list[tuple[int, int, str]] = []   # (rank in its result, call number, ref)
        self._calls = 0

    def annotate(self, result: dict[str, Any]) -> None:
        """Give every hit of a source tool result its `ref` (in place) and remember it."""
        self._calls += 1
        for rank, item in enumerate(hit_items(result)):
            key = item_key(item)
            if key is None:
                continue
            ref = self.by_key.get(key)
            if ref is None:
                ref = f"S{len(self.by_key) + 1}"
                self.by_key[key] = ref
                self.by_ref[ref] = {"title": _title_of(item), "wiki_id": item.get("id") if key.startswith("wiki:") else None}
            item["ref"] = ref
            self.ranked.append((rank, self._calls, ref))

    def top(self, n: int = FALLBACK_SOURCES) -> list[str]:
        refs: list[str] = []
        for _, _, ref in sorted(self.ranked):
            if ref not in refs:
                refs.append(ref)
        return refs[:n]

    def line(self, refs: list[str], lang: str, *, links: bool) -> str:
        """`Sources: [Title](/wiki/id), Title` — each source once (also by equal title, EC-7)."""
        parts: list[str] = []
        seen_titles: set[str] = set()
        for ref in dict.fromkeys(refs):
            info = self.by_ref.get(ref)
            if not info:
                continue
            title = (info["title"] or ref).replace("[", "(").replace("]", ")").strip()
            if fold(title) in seen_titles:
                continue
            seen_titles.add(fold(title))
            wiki_id = info.get("wiki_id")
            parts.append(f"[{title}](/wiki/{wiki_id})" if links and wiki_id and re.fullmatch(r"[A-Za-z0-9_-]{1,64}", str(wiki_id))
                         else title)
        if not parts:
            return ""
        return f"{SOURCES_LABEL.get(lang, SOURCES_LABEL['de'])} " + ", ".join(parts)


class MarkerFilter:
    """Removes the reference markers `[S1]`, `[S1, S2]` from a stream of text chunks and remembers the order of
    the references used. A possibly unfinished marker at the end of a chunk is held back until it is clear."""
    _MARK = re.compile(r"\s?\[\s*S\d+(?:\s*[,;]\s*S\d+)*\s*\]")
    _OPEN = re.compile(r"(?:\s?\[[S\d,;\s]*|\s)$")
    MAX_HOLD = 40

    def __init__(self) -> None:
        self.buf = ""
        self.used: list[str] = []

    def _take(self, text: str) -> str:
        def repl(m: re.Match) -> str:
            self.used.extend(re.findall(r"S\d+", m.group(0)))
            return ""
        return self._MARK.sub(repl, text)

    def feed(self, chunk: str) -> str:
        text = self._take(self.buf + chunk)
        m = self._OPEN.search(text)
        if m and len(text) - m.start() <= self.MAX_HOLD:
            self.buf = text[m.start():]
            return text[:m.start()]
        self.buf = ""
        return text

    def flush(self) -> str:
        out, self.buf = self.buf, ""
        return out
