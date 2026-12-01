# Architektur: PROJ-128 Such-Tools als Service (#29)

**Spec:** [spec.md](spec.md) · **Stand:** 2026-12-01

## A) Betroffene Bausteine
```
alice-search-tools (NEUER Container, Python/FastAPI, Port 8023, Netz backend)
+-- POST /internal/tools/{tool}   nur im Docker-Netz, aufgerufen von alice-chat-stream (keine nginx-Route)
|     Suche:        search_documents, search_emails, search_images
|     Details:      get_source_details
|     Strukturiert: query_bookings, query_statements, query_invoices,
|                   query_contracts, query_securities, query_documents
+-- GET  /thumbnail/{quell-id}    JPEG aus dem Ablageordner von alice-thumbnails (nur lesend gemountet)
|                                 nginx-Route /api/search/thumbnail/ -> hier; JWT-Prüfung + Rolle frisch aus der DB
+-- GET  /health
Zugriffe (alle nur lesend):
  Weaviate  DocumentChunk / EmailChunk / ImageChunk (PROJ-127)  - GraphQL über httpx
  PostgreSQL alice.sources, source_stages, source_parents, doc_* (PROJ-119), users, user_profiles
  alice-source-registry  GET /sources/{id}, GET /sources/{id}/document (Quell-Markdown, kein Git-Zugriff im Dienst)

alice-chat-stream (geändert)
+-- tools.py: neue Tool-Schemas + Aufruf von ARCHIVE_TOOLS_URL (statt N8N_TOOL_SEARCH_URL / N8N_TOOL_MAIL_URL)
+-- streaming.py: vision_results aus `source_id` (+ `kind`, `page`)
+-- memory.py: Prompt-Zeilen mit den neuen Tool-Namen
Frontend: VisionResult trägt `source_id`; ThumbnailImage lädt neue Quell-ids über /api/search/thumbnail/,
          alte UUIDs weiter über /api/dms/thumbnail/; Seitenangabe (i18n); Platzhalter bei fehlendem Bild
SQL: tools_allowed der Rollenvorlage `haushalt` auf die neuen Tool-Namen (Migration + init-schema.sql)
```

**Neuer Container statt Erweiterung:** Der Dienst ist reiner Lese-Dienst mit eigener Zeitgrenze (Sprachantwort), eigenem Port und der nginx-Route für Vorschaubilder. `alice-chat-stream` bleibt schlank; PROJ-132 (Wiki-Tool) und der Agent (PROJ-134) können denselben Dienst aufrufen.

## B) Tools (Namen)
`search_documents`, `search_emails`, `search_images` bleiben. `get_document_details` und `get_email_body` entfallen zugunsten von **`get_source_details`** (Quell-`id`). Neu: `query_bookings`, `query_statements`, `query_invoices`, `query_contracts`, `query_securities`, `query_documents` (je `mode` = `list` | `summary`).

## C) Abläufe
- **Zugriff:** Rolle bei jedem Aufruf frisch aus `alice.users` (aktiv, `admin`/`haushalt`); DB-Fehler oder Nutzer inaktiv ⇒ `access_denied`. Der Chat bietet `guest` die Tools gar nicht an (wie heute).
- **Suche (Dokument/Mail):** Hybridsuche (Alpha konfigurierbar) über alle Chunks mit Metadaten-Filtern; Gruppierung nach `source_id` im Dienst (Überholfenster, wird bei Bedarf bis 3× vergrößert); je Quelle bis zu 3 Textstellen mit Seite; `more_available`, wenn mehr Quellen als `limit` vorhanden. Gelöschte Quellen werden gegen `alice.sources.deleted` gefiltert (Index kann kurz nachhinken). Spam-Mails über `category != spam` (Mails ohne Kategorie bleiben enthalten); Anhänge, deren Eltern *alle* Spam sind, werden über die Spam-Mail-ids (kurz zwischengespeichert) ausgeblendet.
- **Ohne Suchbegriff:** Dokumente exakt aus PostgreSQL (`doc_documents`, Liste nach Datum + exakte Zählung); Mails und Bilder aus Weaviate (Kopf-Chunks, Sortierung nach Datum/Aufnahmezeit, Gesamtzahl über Aggregate).
- **Bildsuche:** Ort als Teilstring (`Like *x*`) auf `city`/`district`/`country`, Zeitraum auf `taken`, Standardanzahl aus `alice.user_profiles.preferences.bilder_standardanzahl` (sonst 5); Bilder ohne `taken` am Ende.
- **Details:** Quelle im Register (`GET /sources/{id}`) → Art, `deleted` ⇒ „gelöscht“, unbekannt ⇒ „nicht gefunden“; Markdown über `GET /sources/{id}/document`. Text bis `DETAIL_MAX_CHARS` an Absatz-/Zeilengrenze; Seitenmarken (`## Seite n`, `## Folie n`, `## Blatt x`) für Seitenliste/-auswahl. Strukturierte Daten aus `doc_*` (Ausfall ⇒ Hinweis, Kopf+Text bleiben). Markdown gesperrt (HTTP 423) ⇒ Stand aus Register/Index mit Hinweis. Register nicht erreichbar ⇒ Fehler `source_unavailable`, oder Stand aus Index + DB mit Hinweis.
- **Strukturierte Abfragen:** feste parametrisierte SQL-Anweisungen; Summe/Anzahl/Durchschnitt `NUMERIC` in der Datenbank, je Währung getrennt; Beträge als Zeichenketten (exakt). Buchungen: Dubletten (`duplicate_of IS NOT NULL`) standardmäßig ausgeschlossen. Ausgang = negativer Betrag. Verträge „monatliche Kosten“: nur Verträge mit Betrag, Anzahl ohne Betrag wird geliefert; Monats-/Jahresbeträge getrennt.
- **Rückstand:** Anzahl Quellen mit Stufe `rag` (bzw. `database`) in `pending`/`running`/`failed` je Art ⇒ Feld `index_backlog`/`database_backlog` mit Text.
- **Fehler:** `search_unavailable` (Weaviate/DB/Zeitgrenze), `not_found`, `deleted`, `invalid_parameter` (Name + Wert), `access_denied`. Nie leere Liste bei Ausfall.
- **Vorschaubild:** `<id>.jpg` aus dem Ablageordner; 401 ohne Token, 403 für `guest`/inaktiv/DB-Fehler, 404 ohne Datei (Frontend zeigt Platzhalter).

## D) Entscheidungen
| Entscheidung | Alternative | Grund |
|---|---|---|
| Interner Aufruf mit `user_id` im Body (Docker-Netz) | JWT durchreichen | wie `alice-lists` `/internal/*`; Rolle wird ohnehin aus der DB gelesen |
| Dokument-Liste ohne Suchbegriff aus PostgreSQL | Weaviate-Aggregate | exakte Zahl, Spam-Anhang-Regel und gelöschte Quellen sauber in SQL |
| Gruppierung je Quelle im Dienst | Weaviate-Gruppierung | Weaviate-`group` liefert keine Fundstellen je Gruppe samt Seite zuverlässig mit Hybridscore |
| Zusammenfassung aus dem Kopf-Chunk | Register-Aufruf je Treffer | ein Weaviate-Aufruf statt N HTTP-Aufrufen (Antwortzeit) |
| Vorschaubild über eigenen Dienst + Volume | Registry/Thumbnails-Dienst | kein Zugriff über Dienst der Pipeline, Ablageordner nur lesend |

## E) Konfiguration (`.env.example` des Dienstes)
`POSTGRES_DSN`, `WEAVIATE_URL`, `REGISTRY_URL`, `JWT_PUBLIC_KEY_PATH`, `THUMBNAIL_DIR`, optional `SEARCH_HYBRID_ALPHA`, `SEARCH_PASSAGES`, `DETAIL_MAX_CHARS`, `SEARCH_LIMIT_DEFAULT`, `LIST_LIMIT_DEFAULT`, `SEARCH_WEAVIATE_TIMEOUT_SECONDS`, `SEARCH_DB_TIMEOUT_SECONDS`, `SEARCH_REGISTRY_TIMEOUT_SECONDS`, `SEARCH_COLLECTION_DOCUMENT/EMAIL/IMAGE`. `alice-chat-stream`: neu `ARCHIVE_TOOLS_URL`; entfernt `N8N_TOOL_SEARCH_URL`, `N8N_TOOL_MAIL_URL`.

## F) Test- und Deploy-Plan
- **Unit/Integration (Wegwerf-Postgres, Weaviate nachgebildet, Register nachgebildet, Test-Markdown):** AK-1–5, 6–31 (Suchlogik/Details), 32–48, Chat-Anbindung (gemocktes LLM) AK-49–53.
- **Gegen echtes Wegwerf-Weaviate (`TEST_WEAVIATE_URL`, Vektorisierer `none`, Test-Vektoren):** Filter-, Hybrid-, Zähl-Abfragen, Performance (AK-58).
- **Frontend:** `tsc`, Build; i18n (de/en).
- **Nicht in der Factory prüfbar:** echter Textvektorisierer, produktiver Index, Live-Tests AK-59–61 (Mensch nach dem Deploy).
- **Deploy (Mensch):** `.env` für `alice-search-tools`; Compose-Sync; Migration (`tools_allowed`); nginx-Route; Rebuild von `alice-search-tools` und `alice-chat-stream`; Frontend-Deploy; `ARCHIVE_TOOLS_URL` in der `.env` von `alice-chat-stream`.

## Deployment (2026-12-01)

- Deploy-Schritte 1–5 durchgeführt (`.env` für `alice-search-tools`, `ARCHIVE_TOOLS_URL` in `alice-chat-stream`, Migration `tools_allowed`, Sync, Rebuilds von `alice-search-tools` und `alice-chat-stream`, Frontend). Beide Container `healthy`, keine Fehler im Log.
- **nginx:** Die Route `/api/search/thumbnail/` griff erst nach einem Neustart von nginx (vorher lieferte sie die Startseite der WebApp). Danach ohne Anmeldung `401` aus dem Dienst.
- **AK-59 (bestanden, ohne Vorschaubild):** 461 Aufrufe aus dem Docker-Netz gegen den produktiven Index, ohne LLM. p95: Dokumentsuche 90 ms, Mailsuche 88 ms, Bildsuche 85 ms, strukturierte Abfragen 35–57 ms, Details 233 ms. Ein Ausreißer (Mailsuche 4,9 s, vermutlich erster kalter Aufruf). Die Vorschaubild-Auslieferung (≤ 200 ms) wurde nicht gemessen.
- **Rückstands-Hinweis:** wird geliefert (zum Zeitpunkt des Tests: Dokumente 106, Mails 2, Bilder 50.484 ausstehend, weil PROJ-125 noch läuft).
- **AK-60 (bestanden):** Die Details zu einem Dokument im Chat sind deutlich besser als bei den Auskünften bisher. Die Mailsuche nach einer Person liefert Treffer (zur ING gab es keine Mail). Bilder aus China werden gefunden. Summe und Anzahl der Telekom-Zahlungen 2024 stimmen mit der Kontrollabfrage überein (25 Buchungen, −845,10 EUR).
- **AK-61 (bestanden für neue Treffer):** Zunächst zeigten die Karten keine Vorschaubilder, und beim Dienst kam keine Anfrage an `/api/search/thumbnail/` an. Ursache war der alte Frontend-Stand im Browser-Cache. Nach dem Neuladen mit geleertem Cache zeigen die Karten die neuen Vorschaubilder (Suche „China“: 3 Treffer mit Vorschaubild). Alte Gespräche zeigen keine alten Vorschaubilder, das war schon vor PROJ-128 so. Die Darstellung der Bildtreffer bleibt schwach. Das Frontend wird nach Phase 4 gesondert überarbeitet (Entscheidung des Nutzers).
- **Rückstands-Hinweis im Chat (bestanden):** Die Suche nach „Tokio“ ergab keine Treffer. Alice nannte dabei den Rückstand (50.395 ausstehende Quellen) und behauptete nicht, es gebe keine Bilder.
