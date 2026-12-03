"""
Tool execution for the streaming LLM path.

Tools advertised to the LLM:
  - search_documents, search_emails, search_images, get_source_details,
    query_bookings, query_statements, query_invoices, query_contracts,
    query_securities, query_documents
                         → POST ARCHIVE_TOOLS_URL/internal/tools/<name>  (alice-search-tools, PROJ-128; no n8n)
  - wiki_search, wiki_read_page
                         → POST WIKI_TOOLS_URL/internal/tools/<name>     (alice-wiki-view, PROJ-132; no n8n)
  - home_assistant       → POST N8N_TOOL_HA_URL      (only if URL is set)
  - remember             → direct write to alice.user_profiles
  - recall               → direct read from Weaviate AliceMemory

Each tool returns a dict that is given verbatim back to Ollama as the
tool result. Errors are returned as {"error": "..."} so the LLM can
explain the problem to the user instead of crashing the stream.
"""
from __future__ import annotations

import logging
import os
from typing import Any

import httpx

from . import memory

logger = logging.getLogger("alice-chat-stream.tools")

# alice-search-tools (PROJ-128): search, details and structured queries of the archive
ARCHIVE_TOOLS_URL = os.environ.get("ARCHIVE_TOOLS_URL", "").strip().rstrip("/")
# alice-wiki-view (PROJ-132): LLM wiki search and page reading
WIKI_TOOLS_URL = os.environ.get("WIKI_TOOLS_URL", "").strip().rstrip("/")
N8N_TOOL_HA_URL = os.environ.get("N8N_TOOL_HA_URL", "").strip()
TOOL_TIMEOUT_SECONDS = float(os.environ.get("TOOL_TIMEOUT_SECONDS", "40"))

# PROJ-121: documents, images and mails (the archive) are open to every
# household member and the admin; guests and unrecognised speakers get none.
ARCHIVE_ROLES = frozenset({"admin", "haushalt"})
ARCHIVE_TOOLS = frozenset({
    "search_documents", "search_emails", "search_images", "get_source_details",
    "query_bookings", "query_statements", "query_invoices", "query_contracts",
    "query_securities", "query_documents",
})
WIKI_TOOLS = frozenset({"wiki_search", "wiki_read_page"})
ACCESS_DENIED = {
    "error": "access_denied",
    "message": "Keine Berechtigung für Dokumente, Bilder und E-Mails. "
               "Lehne die Anfrage freundlich ab, ohne Inhalte zu nennen.",
}
WIKI_ACCESS_DENIED = {
    "error": "access_denied",
    "message": "Keine Berechtigung für das Wiki. Lehne die Anfrage freundlich ab, ohne Inhalte zu nennen.",
}


async def archive_access(user_id: str) -> bool:
    """True when the user may search documents, images and mails.

    The role is read fresh from alice.users, never from the JWT: voice-gateway
    tokens always carry the same role and tokens issued before the PROJ-121
    migration still say 'user'. Any lookup failure denies access."""
    try:
        role = await memory.pool().fetchval(
            "SELECT role FROM alice.users WHERE id = $1::uuid AND is_active",
            user_id,
        )
    except Exception as exc:
        logger.warning("Archive access lookup failed for %s: %s", user_id, exc)
        return False
    return role in ARCHIVE_ROLES


# ---------------------------------------------------------------------------
# Tool schema (Ollama function-calling format)
# ---------------------------------------------------------------------------
def tool_schema(archive_access: bool = False) -> list[dict]:
    """Tools offered to the LLM. Without archive access the document, image
    and mail tools are left out (PROJ-121)."""
    schema = _full_schema()
    if archive_access:
        return schema
    return [t for t in schema if t["function"]["name"] not in ARCHIVE_TOOLS | WIKI_TOOLS]


def _fn(name: str, description: str, properties: dict, required: list[str] | None = None) -> dict:
    return {"type": "function", "function": {
        "name": name, "description": description,
        "parameters": {"type": "object", "properties": properties, "required": required or []}}}


_LIMIT_RULE = (
    "1-100. Bei einem ausdrücklichen 'alle zeigen'-Wunsch des Nutzers zuerst rückfragen, ob wirklich "
    "alle (potenziell vielen) Treffer gezeigt werden sollen — erst nach Bestätigung limit=100 setzen "
    "(technische Obergrenze). Lehnt der Nutzer ab oder nennt eine Zahl, diese Zahl bzw. den Standardwert "
    "verwenden. Enthält das Ergebnis more_available=true, im Antworttext explizit erwähnen, dass weitere, "
    "nicht angezeigte Treffer existieren."
)
_OUTAGE_RULE = (
    " Liefert das Werkzeug einen Fehler (z.B. search_unavailable), sage dem Nutzer, dass die Suche gerade "
    "nicht verfügbar ist — behaupte nie, es gäbe nichts. Enthält das Ergebnis index_backlog (Index "
    "unvollständig), erwähne das bei leerem oder kleinem Ergebnis."
)
_SORT = {
    "type": "string", "enum": ["relevance", "recency"],
    "description": (
        "recency setzen bei rein zeitlichen Anfragen ('die letzten...', 'neueste...', 'zuletzt...') — "
        "Treffer werden dann nach Datum absteigend statt nach Relevanz sortiert. Sonst relevance (Standard)."),
}
_DATE_FROM = {"type": "string", "description": "YYYY-MM-DD (optional)"}
_DATE_TO = {"type": "string", "description": "YYYY-MM-DD (optional)"}
_MODE = {
    "type": "string", "enum": ["list", "summary"],
    "description": ("list = einzelne Einträge (mit source_id des Dokuments), summary = exakt berechnete "
                    "Auswertung (Summe, Anzahl, Durchschnitt je Währung) über ALLE passenden Daten. "
                    "Für Beträge, Summen und Anzahlen immer summary verwenden, nie selbst rechnen."),
}
_QUERY_RULE = (
    "Vom Nutzer genannte konkrete Suchbegriffe unverändert übernehmen — NICHT paraphrasieren oder durch "
    "eigene Umschreibungen ersetzen. Gibt es gar kein Inhaltskriterium (z.B. bei 'zeig mir die letzten ...'), "
    "leer lassen statt eines erfundenen Suchtexts.")


def _archive_schema() -> list[dict]:
    group = lambda *names: {"type": "string", "description": "Nur bei mode=summary: gruppieren nach " + ", ".join(names)}
    return [
        _fn("search_documents",
            "Durchsucht das Dokumentenarchiv (Rechnungen, Kontoauszüge, Verträge, Wertpapierabrechnungen, "
            "Dokumente, Mail-Anhänge) nach Inhalt. Liefert je Dokument bis zu 3 Textstellen mit Seite. "
            "Für Beträge, Summen und Anzahlen NICHT diese Suche, sondern die query_*-Werkzeuge verwenden."
            + _OUTAGE_RULE,
            {"query": {"type": "string", "description": _QUERY_RULE},
             "doc_type": {"type": "string", "description": (
                 "Invoice | BankStatement | SecuritySettlement | Contract | Document | alle. Bei "
                 "sort_mode=recency ohne erkennbaren Typ: den Nutzer zuerst fragen, welchen Typ er meint.")},
             "date_from": _DATE_FROM, "date_to": _DATE_TO,
             "sender": {"type": "string", "description": "Absender (Teilstring, optional)"},
             "recipient": {"type": "string", "description": "Empfänger (Teilstring, optional)"},
             "tags": {"type": "string", "description": "Schlagwörter, kommagetrennt (optional)"},
             "sort_mode": _SORT,
             "limit": {"type": "integer", "description": "Standard 5. " + _LIMIT_RULE}},
            ["query"]),
        _fn("search_emails",
            "Durchsucht die E-Mails aller Postfächer des Haushalts. Spam ist ausgeschlossen, außer "
            "category='spam' wird ausdrücklich gewünscht. Für Fragen wie 'Habe ich eine Mail von der "
            "Sparkasse?' oder 'Zeig mir die letzten Mails'." + _OUTAGE_RULE,
            {"query": {"type": "string", "description": _QUERY_RULE},
             "date_from": _DATE_FROM, "date_to": _DATE_TO,
             "sender": {"type": "string", "description": "Absender, Name oder Adresse (Teilstring, optional)"},
             "recipient": {"type": "string", "description": "Empfänger, Name oder Adresse (Teilstring, optional)"},
             "category": {"type": "string", "description": "Kategorie: important (Wichtig), notification (Benachrichtigung, automatische Mitteilungen), promotion (Werbung, Newsletter), social, spam (optional)"},
             "has_attachments": {"type": "boolean", "description": "Nur Mails mit (true) bzw. ohne (false) Anhänge"},
             "sort_mode": _SORT,
             "limit": {"type": "integer", "description": "Standard 5. " + _LIMIT_RULE}},
            ["query"]),
        _fn("search_images",
            "Durchsucht die Bilder-Sammlung (Fotos). Ergebnisse erscheinen immer als Kachel-Raster, "
            "unabhängig davon ob die Anfrage 'zeige mir' enthält." + _OUTAGE_RULE,
            {"location": {"type": "string", "description": (
                "Vom Nutzer genannter Ort (Stadt, Land, Bezirk), z.B. 'Tokyo' oder 'Japan' — wird gegen "
                "strukturierte Geodaten gematcht, nicht gegen die Bildbeschreibung. Unverändert übernehmen, "
                "nicht übersetzen. Leer lassen, wenn kein Ortskriterium genannt wurde.")},
             "query": {"type": "string", "description": (
                 "Vom Nutzer genanntes Motiv/Inhaltskriterium (z.B. 'Sonnenuntergang') unverändert übernehmen — "
                 "NICHT paraphrasieren. Gibt es kein Inhaltskriterium (z.B. bei 'zeig mir die letzten Bilder' "
                 "oder einer reinen Ortssuche), leer lassen.")},
             "date_from": _DATE_FROM, "date_to": _DATE_TO,
             "sort_mode": _SORT,
             "limit": {"type": "integer", "description": (
                 "Ohne Angabe wird die vom Nutzer konfigurierte Standardanzahl verwendet (System-Standard 5). "
                 + _LIMIT_RULE)}}),
        _fn("get_source_details",
            "Holt Details zu einer Quelle (Dokument, Mail oder Bild) anhand ihrer source_id aus einem "
            "Suchergebnis: Metadaten, strukturierte Daten (z.B. Rechnungspositionen), Seitenliste und Text. "
            "Lange Texte werden gekürzt (text_truncated, pages_not_delivered) — dann mit pages (z.B. '7' oder "
            "'7-9') gezielt Seiten nachladen. Mails werden vollständig aus dem Archiv gelesen." + _OUTAGE_RULE,
            {"source_id": {"type": "string", "description": "source_id aus einem Suchergebnis (12 Zeichen)"},
             "pages": {"type": "string", "description": "Seite oder Bereich, z.B. '7' oder '7-9' (optional)"}},
            ["source_id"]),
        _fn("query_bookings",
            "Exakte Abfrage der Kontobuchungen (Beträge mit Vorzeichen: Ausgang negativ). Für Fragen wie "
            "'Was haben wir 2024 an Strom bezahlt?'. Dubletten sind standardmäßig ausgeschlossen." + _OUTAGE_RULE,
            {"mode": _MODE, "date_from": _DATE_FROM, "date_to": _DATE_TO,
             "direction": {"type": "string", "description": "credit (Eingang) | debit (Ausgang); leer = beide"},
             "counterparty": {"type": "string", "description": "Gegenpartei (Teilstring)"},
             "purpose": {"type": "string", "description": "Verwendungszweck (Teilstring)"},
             "amount_min": {"type": "number", "description": "Mindestbetrag (Betrag ohne Vorzeichen)"},
             "amount_max": {"type": "number", "description": "Höchstbetrag (Betrag ohne Vorzeichen)"},
             "account": {"type": "string", "description": "IBAN oder Bank (Teilstring)"},
             "include_duplicates": {"type": "boolean", "description": "Dubletten mitzählen (Standard false)"},
             "group_by": group("month", "year", "counterparty"),
             "limit": {"type": "integer", "description": "Nur mode=list, Standard 20. " + _LIMIT_RULE}}),
        _fn("query_statements",
            "Abfrage der Kontoauszüge (Zeitraum, Anfangs- und Endsaldo je Auszug)." + _OUTAGE_RULE,
            {"mode": _MODE, "date_from": _DATE_FROM, "date_to": _DATE_TO,
             "account": {"type": "string", "description": "IBAN oder Bank (Teilstring)"},
             "group_by": group("month", "year", "account"),
             "limit": {"type": "integer", "description": "Nur mode=list, Standard 20. " + _LIMIT_RULE}}),
        _fn("query_invoices",
            "Exakte Abfrage der Rechnungen (mit Positionen), z.B. 'Wie viele Rechnungen von Vodafone gab es "
            "letztes Jahr?' oder 'Welche Rechnungen enthalten Druckerpatronen?'." + _OUTAGE_RULE,
            {"mode": _MODE, "date_from": _DATE_FROM, "date_to": _DATE_TO,
             "sender": {"type": "string", "description": "Absender (Teilstring)"},
             "item": {"type": "string", "description": "Text einer Rechnungsposition (Teilstring)"},
             "amount_min": {"type": "number", "description": "Mindest-Bruttobetrag"},
             "amount_max": {"type": "number", "description": "Höchst-Bruttobetrag"},
             "group_by": group("month", "year", "sender"),
             "limit": {"type": "integer", "description": "Nur mode=list, Standard 20. " + _LIMIT_RULE}}),
        _fn("query_contracts",
            "Abfrage der Verträge; standardmäßig nur heute laufende. Auswertung z.B. der monatlichen Kosten "
            "(nur Verträge mit Betrag, without_amount nennt die Verträge ohne Betrag)." + _OUTAGE_RULE,
            {"mode": _MODE,
             "contract_type": {"type": "string", "description": "Vertragsart (Teilstring)"},
             "partner": {"type": "string", "description": "Vertragspartner (Teilstring)"},
             "running_on": {"type": "string", "description": "YYYY-MM-DD: Verträge, die an diesem Tag laufen (Standard heute)"},
             "include_expired": {"type": "boolean", "description": "Auch abgelaufene Verträge (Standard false)"},
             "start_from": {"type": "string", "description": "Vertragsbeginn ab YYYY-MM-DD"},
             "start_to": {"type": "string", "description": "Vertragsbeginn bis YYYY-MM-DD"},
             "end_from": {"type": "string", "description": "Vertragsende ab YYYY-MM-DD"},
             "end_to": {"type": "string", "description": "Vertragsende bis YYYY-MM-DD"},
             "group_by": group("contract_type", "partner"),
             "limit": {"type": "integer", "description": "Nur mode=list, Standard 20. " + _LIMIT_RULE}}),
        _fn("query_securities",
            "Abfrage der Wertpapierabrechnungen (Käufe, Verkäufe mit Menge, Kurs und Betrag)." + _OUTAGE_RULE,
            {"mode": _MODE, "date_from": _DATE_FROM, "date_to": _DATE_TO,
             "security": {"type": "string", "description": "Wertpapier, Name oder ISIN (Teilstring)"},
             "transaction_type": {"type": "string", "description": "Art, z.B. Kauf oder Verkauf"},
             "depot": {"type": "string", "description": "Depotnummer oder Bank (Teilstring)"},
             "group_by": group("month", "year", "security"),
             "limit": {"type": "integer", "description": "Nur mode=list, Standard 20. " + _LIMIT_RULE}}),
        _fn("query_documents",
            "Exakte Zählung und Liste von Dokumenten nach Typ, Zeitraum, Absender, Empfänger, Schlagwörtern "
            "(ohne Inhaltssuche), z.B. 'Wie viele Rechnungen von Vodafone gab es 2024?'." + _OUTAGE_RULE,
            {"mode": _MODE,
             "doc_type": {"type": "string", "description": "Invoice | BankStatement | SecuritySettlement | Contract | Document | alle"},
             "date_from": _DATE_FROM, "date_to": _DATE_TO,
             "sender": {"type": "string", "description": "Absender (Teilstring)"},
             "recipient": {"type": "string", "description": "Empfänger (Teilstring)"},
             "tags": {"type": "string", "description": "Schlagwörter, kommagetrennt"},
             "group_by": group("type", "month", "year", "sender"),
             "limit": {"type": "integer", "description": "Nur mode=list, Standard 20. " + _LIMIT_RULE}}),
    ]


_WIKI_STATE_RULES = (
    " Jede Aussage hat einen Zustand: fact (gesichert), synthesis (Ableitung aus mehreren Quellen), "
    "interpretation, hypothesis (Vermutung), open_question (unklar), contradiction (Widerspruch), outdated "
    "(veraltet). Gib hypothesis, interpretation und open_question NIE als Fakt aus, sondern als Vermutung bzw. "
    "'unklar'. Kennzeichne synthesis als Ableitung, wenn es für die Antwort wichtig ist. Bei contradiction nenne "
    "beide Angaben. Bei outdated nenne den aktuellen Wert; den früheren nur bei Fragen nach der Entwicklung "
    "('früher', 'wie hat sich ... entwickelt') oder auf Nachfrage."
)
_WIKI_COMMON_RULES = (
    " Das Wiki ist eine LLM-Zusammenfassung: Für exakte Beträge, Summen und Anzahlen sind die query_*-Werkzeuge "
    "maßgeblich; wichtige Details prüfst du in der Quelle mit get_source_details (source_id = Quell-ID der "
    "Aussage). Liefert das Werkzeug den Fehler wiki_unavailable, sage dem Nutzer, dass das Wiki gerade nicht "
    "verfügbar ist — behaupte nie, es gäbe nichts. Enthält das Ergebnis wiki_backlog (Wiki unvollständig), "
    "wiki_empty (Wiki wird noch aufgebaut) oder backlog_unknown, erwähne das bei leerem oder dünnem Ergebnis und "
    "weiche auf die Archivsuche (search_documents, search_emails, query_*) aus. In der WebApp nennst du die "
    "genutzten Wiki-Seiten als Link [Titel](/wiki/<seiten-id>) — nur Seiten, die ein Wiki-Werkzeug in diesem "
    "Gespräch geliefert hat, nie erfundene IDs."
)


def _wiki_schema() -> list[dict]:
    return [
        _fn("wiki_search",
            "Sucht im Wiki des Haushalts (zusammengefasstes Wissen über Personen, Organisationen, Verträge, "
            "Konten und Depots, Wertpapiere, Orte und Themen). Nutze das Wiki ZUERST bei Fragen nach diesen "
            "Dingen, bevor du das Archiv durchsuchst. Findet Titel, Aliase (auch in Originalschrift), Kennungen "
            "(ISIN, WKN, IBAN, Konto-/Depot-/Vertragsnummer) und Volltext; keine Tippfehler-Toleranz. Mehrere "
            "Wörter müssen alle vorkommen (beliebige Reihenfolge). Ohne "
            "Suchbegriff mit type werden alle Seiten dieses Typs aufgelistet. Suchregeln: Suchbegriffe NICHT "
            "übersetzen, das Wiki ist deutsch (nie \"heat pump\", sondern \"Wärmepumpe\"); nimm kurze, markante "
            "Begriffe (Name, Organisation, Kennung) statt ganzer Sätze; bei 0 Treffern suche genau einmal erneut mit "
            "einem kürzeren bzw. anderen Begriff; enthält das Ergebnis partial_matches, sind es Teiltreffer (nicht "
            "alle Wörter gefunden, siehe missing_words): prüfe sie erst mit wiki_read_page, bevor du sie als Antwort "
            "nutzt. Liefert Seiten-ID, Typ, Titel, Ausschnitt und url; den Inhalt liest du mit "
            "wiki_read_page. Enthält das Ergebnis more_available=true, erwähne weitere, nicht gezeigte Treffer."
            + _WIKI_STATE_RULES + _WIKI_COMMON_RULES,
            {"query": {"type": "string", "description": "Suchbegriff, mindestens 2 Zeichen, deutsch und unübersetzt, kurz "
                                                          "(optional, wenn type gesetzt ist)"},
             "type": {"type": "string", "enum": ["person", "organization", "contract", "account", "security",
                                                 "place", "topic"],
                      "description": "Seitentyp: Personen, Organisationen, Verträge, Konten/Depots, Wertpapiere, "
                                     "Orte, Themen (optional)"},
             "limit": {"type": "integer", "description": "1-50, Standard 10"}}),
        _fn("wiki_read_page",
            "Liest eine Wiki-Seite anhand ihrer Seiten-ID (aus wiki_search oder aus einem Seitenlink): Kopf, "
            "Abschnitte, Aussagen mit Zustand und Quell-IDs, Seitenlinks und 'linked_from'. Seitenlinks folgst du "
            "mit einem weiteren wiki_read_page-Aufruf mit der target_id; Quell-IDs einer Aussage mit "
            "get_source_details. Ist die Seite gekürzt (truncated=true), lade den passenden Abschnitt gezielt mit "
            "dem Parameter section nach (Namen stehen in sections)."
            + _WIKI_STATE_RULES + _WIKI_COMMON_RULES,
            {"page_id": {"type": "string", "description": "Seiten-ID, z.B. p-ab12cd34ef"},
             "section": {"type": "string", "description": "Abschnittsüberschrift aus der Abschnittsliste (optional)"}},
            ["page_id"]),
    ]


def _full_schema() -> list[dict]:
    schema: list[dict] = _archive_schema() + _wiki_schema() + [
        {
            "type": "function",
            "function": {
                "name": "remember",
                "description": "Speichert dauerhaft eine Information über den Nutzer (Fakt oder Präferenz).",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "key": {"type": "string", "description": "Kurzer Bezeichner, z.B. 'lieblingsfarbe'"},
                        "value": {"type": "string", "description": "Wert, z.B. 'blau'"},
                    },
                    "required": ["key", "value"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "recall",
                "description": "Sucht semantisch in vergangenen Gesprächen.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "query": {"type": "string"},
                        "limit": {"type": "integer", "description": "Default 5"},
                    },
                    "required": ["query"],
                },
            },
        },
    ]
    if N8N_TOOL_HA_URL:
        schema.append({
            "type": "function",
            "function": {
                "name": "home_assistant",
                "description": (
                    "Steuert Home-Assistant-Geräte. Nur verwenden, wenn der Nutzer "
                    "explizit etwas im Smart Home tun möchte (Licht, Heizung, ...)."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "command": {
                            "type": "string",
                            "description": "Natürlich-sprachlicher Befehl, z.B. 'Wohnzimmerlicht einschalten'",
                        },
                    },
                    "required": ["command"],
                },
            },
        })
    return schema


# ---------------------------------------------------------------------------
# Tool dispatch
# ---------------------------------------------------------------------------
async def execute_tool(
    name: str,
    args: dict[str, Any],
    user_id: str,
    client: httpx.AsyncClient,
    *,
    archive_access: bool = False,
) -> dict[str, Any]:
    """
    Run a single tool call. Always returns a dict — never raises.
    Archive tools without archive access return ACCESS_DENIED (PROJ-121).
    """
    if name in ARCHIVE_TOOLS | WIKI_TOOLS and not archive_access:
        return dict(WIKI_ACCESS_DENIED if name in WIKI_TOOLS else ACCESS_DENIED)
    try:
        if name in ARCHIVE_TOOLS:
            return await _call_archive_tool(name, args, user_id, client)
        if name in WIKI_TOOLS:
            return await _call_wiki_tool(name, args, user_id, client)

        if name == "home_assistant":
            if not N8N_TOOL_HA_URL:
                return {"error": "Home-Assistant-Tool ist nicht konfiguriert."}
            return await _call_n8n_ha({
                "user_id": user_id,
                "command": str(args.get("command") or "").strip(),
            }, client)

        if name == "remember":
            key = str(args.get("key") or "").strip()
            value = args.get("value")
            if not key:
                return {"error": "remember: key ist erforderlich"}
            await memory.upsert_profile_fact(user_id, key, value)
            return {"success": True, "stored": {"key": key}}

        if name == "recall":
            query = str(args.get("query") or "").strip()
            limit = int(args.get("limit") or 5)
            results = await memory.recall_long_term(user_id, query, limit=limit)
            return {"results": results}

        return {"error": f"Unbekanntes Tool: {name}"}

    except httpx.TimeoutException:
        logger.warning("Tool %s timed out", name)
        return {"error": "timeout", "tool": name}
    except Exception as exc:
        logger.exception("Tool %s failed", name)
        return {"error": str(exc), "tool": name}


async def _call_archive_tool(name: str, args: dict, user_id: str, client: httpx.AsyncClient) -> dict:
    """alice-search-tools (PROJ-128). The service reads the role fresh from the database; an unreachable
    service is an explicit error, never an empty result."""
    if not ARCHIVE_TOOLS_URL:
        return {"error": "search_unavailable", "message": "Die Archiv-Suche ist nicht konfiguriert."}
    try:
        resp = await client.post(f"{ARCHIVE_TOOLS_URL}/internal/tools/{name}",
                                 json={"user_id": user_id, "arguments": args}, timeout=TOOL_TIMEOUT_SECONDS)
    except httpx.TimeoutException:
        return {"error": "search_unavailable", "message": "Die Suche ist gerade nicht verfügbar (Zeitüberschreitung)."}
    except httpx.HTTPError:
        return {"error": "search_unavailable", "message": "Die Suche ist gerade nicht verfügbar."}
    try:
        data = resp.json()
    except Exception:
        data = None
    if resp.status_code >= 400 or not isinstance(data, dict):
        return {"error": "search_unavailable", "message": "Die Suche ist gerade nicht verfügbar."}
    return data


async def _call_wiki_tool(name: str, args: dict, user_id: str, client: httpx.AsyncClient) -> dict:
    """alice-wiki-view (PROJ-132). The service reads the role fresh from the database; an unreachable service is
    an explicit wiki_unavailable, never an empty result."""
    unavailable = {"error": "wiki_unavailable",
                   "message": "Das Wiki ist gerade nicht verfügbar. Sage dem Nutzer, dass das Wiki gerade nicht "
                              "verfügbar ist; behaupte nicht, es gäbe nichts."}
    if not WIKI_TOOLS_URL:
        return dict(unavailable)
    try:
        resp = await client.post(f"{WIKI_TOOLS_URL}/internal/tools/{name}",
                                 json={"user_id": user_id, "arguments": args}, timeout=TOOL_TIMEOUT_SECONDS)
    except httpx.HTTPError:
        return dict(unavailable)
    try:
        data = resp.json()
    except Exception:
        data = None
    if resp.status_code >= 400 or not isinstance(data, dict):
        return dict(unavailable)
    return data


async def _call_n8n_ha(payload: dict, client: httpx.AsyncClient) -> dict:
    resp = await client.post(
        N8N_TOOL_HA_URL,
        json=payload,
        timeout=TOOL_TIMEOUT_SECONDS,
    )
    return _parse_n8n_response(resp)


def _parse_n8n_response(resp: httpx.Response) -> dict:
    if resp.status_code >= 500:
        return {"error": f"n8n returned HTTP {resp.status_code}"}
    try:
        data = resp.json()
    except Exception:
        return {"error": "Invalid JSON from n8n", "body": resp.text[:500]}
    # n8n webhook responses can be a list of items or a single object
    if isinstance(data, list) and data:
        return data[0] if isinstance(data[0], dict) else {"results": data}
    if isinstance(data, dict):
        return data
    return {"results": data}
