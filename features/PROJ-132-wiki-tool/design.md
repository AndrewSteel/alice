# Architektur: PROJ-132 Wiki-Tool für den Agenten (#51)

**Spec:** [spec.md](spec.md) · **Stand:** 2026-12-03

## A) Betroffene Bausteine
```
alice-wiki-view (PROJ-131, erweitert)
+-- POST /internal/tools/wiki_search      Titel, Aliase, Kennungen, Volltext, Typ-Liste (Snapshot.ranked, dieselbe Suche wie die Ansicht)
+-- POST /internal/tools/wiki_read_page   Kopf, Abschnitte, Aussagen mit Zustand + Quell-IDs, Seitenlinks, „Verlinkt von“
Rechte: Rolle bei jedem Aufruf frisch aus alice.users, jeder Fehler → access_denied. Keine nginx-Route (nur Docker-Netz).
Liest:  denselben Zwischenspeicher wie die Ansicht (Register, nur lesen), alice.source_stages (Rückstand der Stufe wiki)
Schreibt: nichts.

alice-chat-stream (geändert)
+-- tools.py      Schemas wiki_search / wiki_read_page (Regeln in den Beschreibungen), Aufruf an WIKI_TOOLS_URL,
|                 Angebot nur mit archive_access (admin/haushalt), sonst nicht im Schema und access_denied bei direktem Aufruf
+-- streaming.py  SSE-Ereignis wiki_pages (gelieferte Seiten-IDs, nur WebApp); LinkStripper reduziert bei Sprache
|                 [Text](url) auf Text (auch über Chunk-Grenzen)
+-- memory.py     Systemprompt nennt die Wiki-Tools nur für admin/haushalt
+-- main.py       strip_links für Quelle esphome / esphome:<raum>

frontend
+-- lib/wikiLinks.ts   gelieferte Seiten-IDs je Gespräch (sessionStorage)
+-- AssistantMessage   /wiki/<id>-Link nur für gelieferte Seiten, sonst Klartext
```

## B) Entscheidungen
- **Tools im Wiki-Dienst statt in einem neuen Dienst:** Suche und Seitenauflösung existieren dort schon; „keine zweite Umsetzung“. `Snapshot.search` der Ansicht ruft jetzt dieselbe `ranked()`-Funktion wie das Tool (AK-9).
- **Tools chat-unabhängig:** Schnittstelle `{user_id, arguments}` wie bei alice-search-tools; ein späterer Agent (PROJ-134) ruft sie unverändert.
- **Parameter `type` mit englischen Schlüsseln** (`person`, `organization`, …), akzeptiert auch die deutschen Bezeichnungen.
- **`wiki_search`-Ergebnis:** `results` (id, type, title, aliases ≤ 5, source_count, match, snippet, url, optional `warning`), `total`, `more_available`, dazu `wiki_backlog` / `backlog_unknown` / `wiki_empty`.
- **`wiki_read_page`-Ergebnis:** Kopf, `sections` (Name + Anzahl Aussagen), `content` (Abschnitte mit Aussagen: `state`, `text` ohne Link-Syntax, `sources`, bei `outdated` `date` und `superseded_by`), `page_links` (aufgelöst/`broken`), `linked_from`; je 50 Einträge mit `more_available`. Der rohe Kommentar wird nie geliefert.
- **Aussage ohne lesbaren Kommentar:** Listenzeile ohne Kommentar = Zustand `fact` (wie PROJ-131); anderer Text = Abschnittstext in Absätzen.
- **Obergrenze:** 8.000 Zeichen (`WIKI_TOOL_MAX_CHARS`), gekürzt wird nur an Aussagegrenzen; `truncated`, `not_delivered` (mit Anzahl fehlender Aussagen) und Hinweistext. `section` lädt gezielt nach (ebenfalls begrenzt).
- **Fehlerhafte Seite:** `broken: true` mit `raw_text`, keine Zustände. **Unbekannte/manipulierte ID:** `not_found` (ID muss `[A-Za-z0-9_-]{1,64}` sein und wird nur im Snapshot nachgeschlagen, nie als Pfad).
- **Wiki-Links nur auf gelieferte Seiten:** Der Server meldet je Tool-Ergebnis die gelieferten IDs (Treffer, gelesene Seite, nicht kaputte Seitenlinks, „Verlinkt von“); die WebApp rendert nur dafür einen Link. Die IDs liegen in `sessionStorage` (überleben ein Neuladen im selben Tab, nicht auf einem anderen Gerät; dort erscheinen ältere Wiki-Links als Klartext).
- **Sprache:** nur Quelle `esphome*` gilt als Sprachausgabe (keine URLs, keine `wiki_pages`-Ereignisse).

## C) Deploy-Schritte
1. `docker/compose/automations/alice-chat-stream/.env`: `WIKI_TOOLS_URL=http://alice-wiki-view:8025` ergänzen (siehe `.env.example`). Optional `alice-wiki-view/.env`: `WIKI_TOOL_MAX_CHARS`.
2. Compose-Sync, Container `alice-wiki-view` und `alice-chat-stream` neu bauen und starten.
3. Frontend bauen und deployen (`./scripts/deploy-frontend.sh`).
4. Live-Tests AK-38 bis AK-40.

## Erweiterung: Mehrwort-Suche, Teiltreffer, Suchregeln (Issue #53, AK-41..43)

- `wiki_search` nutzt dieselbe Suche wie die Ansicht (siehe PROJ-131/design.md, Erweiterung); gleiche Treffer und Reihenfolge (AK-9).
- Teiltreffer: Ergebnis enthält `partial_matches` (Hinweistext) und je Treffer `missing_words`; `match` ist `partial`.
- Tool-Beschreibung (`alice-chat-stream/app/tools.py`): Suchbegriffe nicht übersetzen (Wiki ist deutsch), kurze markante Begriffe, bei 0 Treffern einmal erneut suchen, Teiltreffer erst mit `wiki_read_page` prüfen.
- Deploy: `alice-wiki-view` und `alice-chat-stream` neu bauen, Frontend deployen. Kein n8n, keine Migration.

## Deployment

- **Datum:** 2026-12-04 (PR #52, Erweiterung Issue #53 / PR #54 gemeinsam mit PROJ-131)
- **Schritte:** Quellen gepulled, Container (`alice-wiki-view`, `alice-chat-stream`) neu gestartet, Frontend neu gebaut und deployed. Keine Migration, kein n8n.
- **Live-Checks:**
  - Chat-Historie (inkl. Sitzungstitel) wird korrekt erzeugt.
  - **AK-38:** bestanden – der Mensch hat im Chat (WebApp) Fragen zu Organisation, Vertrag, Depot, Wertpapier und Entwicklung („früher“) gestellt; alle wurden richtig beantwortet.
  - **AK-39:** teilweise – Voice-Anfragen von Gästen zu internen Themen werden abgelehnt (keine Wiki-Inhalte). Ein vollständiger Voice-Test ist derzeit nicht möglich, weil die Sprechererkennung nicht zuverlässig funktioniert (kein PROJ-132-Fehler).
  - **AK-40:** bestanden – A/B-Messung im Container `alice-chat-stream` am 2026-12-04: gleiche Fragen ohne Wiki-Bezug, produktive Tool-Liste mit und ohne `wiki_search`/`wiki_read_page`, abwechselnd je 8 Läufe, ohne Thinking, 64 Ausgabe-Tokens. Die Wiki-Tools verlängern den Prompt um ca. 1.280 Tokens (5.520 → 6.800); Median 8,0 s ohne bzw. 8,5 s mit Wiki-Tools (+0,5 s je LLM-Runde, Streuung 6,5–10,2 s in beiden Gruppen, GPU stark ausgelastet). Echte Chat-Anfragen dauern unter der aktuellen Last 40–115 s (Thinking, Tool-Runden); der Zuschlag ist nicht spürbar. Gäste bekommen die Wiki-Tools nicht und sind nicht betroffen.
  - **AK-44:** bestanden – Gesprächshistorie: „ING Depot“ (normaler Treffer), „Vanguard FTSE North America“ (Teiltreffer, `match: partial`), „Wärmepumpe“/„enercity“ (normale Treffer, danach `wiki_read_page`); Suchbegriffe jeweils deutsch bzw. unverändert.
