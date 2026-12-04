# Architektur: PROJ-131 Wiki-Ansicht in der WebApp (#49)

**Spec:** [spec.md](spec.md) · **Stand:** 2026-12-03

## A) Betroffene Bausteine
```
alice-wiki-view (NEU, Port 8025, nur lesen)
+-- GET /wiki/tree             Baum aus den Seiten (7 Typ-Ordner mit Anzahl), Startseite, Datum des Prüfberichts
+-- GET /wiki/pages/{id}       Seitenansicht: Abschnitte, Aussagen mit Zustand, Linktabelle, Quellen, „Verlinkt von“;
|                              Seiten-ID aus merged_ids → verbleibende Seite; idx-start/idx-<typ> auch ohne Datei
+-- GET /wiki/lint             wiki/LINT.md als Seitenansicht (+ Datum, „älter als 36 h“)
+-- GET /wiki/search?q=        Titel, Aliase, Kennungen (IBAN/Konto/Depot gehasht umgerechnet, ISIN/WKN), Volltext
+-- GET /wiki/sources/{id}     Quellenpanel: Kopf aus dem Register (PostgreSQL), Details von alice-search-tools (PROJ-128)
Liest:  alice-source-registry  GET /wiki/tree?scan=false + POST /wiki/read (nur lesen, nichts wird committet)
        PostgreSQL             alice.users (Rolle bei jedem Aufruf), alice.sources + alice.doc_documents (Chips)
        alice-search-tools     /internal/tools/get_source_details (Zusammenfassung, Text, Anhänge, parents)
Schreibt: nichts.  Auth: JWT (RS256) + Rolle admin/haushalt aus der DB, sonst 401/403.
alice-source-registry: GET /wiki/tree bekommt `scan=false` (reiner Lesezugriff, kein Hand-Commit)
alice-search-tools:    get_source_details bekommt optional `offset` (Weiterlesen eines gekürzten Texts; nicht im Tool-Schema für das LLM)
nginx: /api/wiki/ → alice-wiki-view:8025; /wiki/<id> → wiki.html (statischer Export hat eine Seite für alle Wiki-URLs)
Frontend: Route /wiki (+ /wiki/<id>, /wiki/lint), Eintrag „Wiki“ in der UserCard (haushalt/admin), i18n de/en
```

## B) Entscheidungen
- **Eigener Dienst statt Erweiterung** von alice-wiki-ingest: der Ingest ist eine reine Hintergrundstufe ohne nginx-Route und mit Schreibzugriff; die Ansicht braucht eine JWT-geschützte Leseschnittstelle. So bleibt „nur lesen“ (AK-4) strukturell garantiert: der Client hat keine Schreibmethode.
- **Zwischenspeicher:** Der Dienst hält die geparsten Seiten im Speicher, liest alle 20 s im Hintergrund nach (nur Dateien mit geänderter Blob-ID) und liest vor dem Antworten nach, wenn die Daten älter als 55 s sind → neue Commits sind nach spätestens 1 Minute sichtbar (AK-40). Ist das Repo nicht erreichbar und die Daten zu alt, antwortet der Dienst 503 (Fehlermeldung + „Erneut versuchen“, AK-38).
- **Baum aus den Seiten** (Frontmatter), nicht aus den `index.md`. Fehlt eine Index-Seite oder die Startseite, baut der Dienst sie aus dem Baum (leeres Wiki zeigt leere Typ-Ordner und den Hinweis „wird aufgebaut“).
- **Seitenaufruf nur über die ID:** Die URL wird nie zu einem Pfad. Es werden nur Dateien gelesen, die das Register unter `wiki/` aufgelistet hat (AK-42). `SCHEMA.md`/`README.md` erscheinen nie, `LINT.md` nur über `/wiki/lint`.
- **Zustände serverseitig:** Der Dienst entfernt den maschinenlesbaren Kommentar und liefert je Aussage `state/date/by/id`. Fehlt der Kommentar oder ist er unlesbar, ist die Aussage ein Fakt (AK-18). Das Frontend rendert Markdown **ohne HTML**, lässt nur `src:`, `page:`, `http(s):` als Links zu und lässt Bilder weg (AK-24).
- **Linktabelle:** Pro Seite liefert der Dienst für jedes `page:`-Ziel `exists/target/title` (inkl. Auflösung über `merged_ids`); kaputte Links zeigt das Frontend als Klartext (AK-21).
- **Quellen-Chips:** ein SQL für alle Quellen der Seite (auch 300). Gelöscht → durchgestrichen, unbekannt → „unbekannte Quelle“ ohne Klick, Datenbank nicht erreichbar → Chip nur mit Quell-ID, Seite funktioniert weiter (AK-39). Datum = Dokumentdatum, sonst Änderungsdatum der Quelle.
- **Quellenpanel:** Alles aus PROJ-128 (Zusammenfassung, Text, Mail-Absender/-Empfänger, Anhänge, `parents`); Vorschaubild über die bestehende Route `/api/search/thumbnail/<id>`. Kein Original-Download. Gelöschte Quelle: PROJ-128 liefert dafür keinen Inhalt, das Panel zeigt Kopf + Hinweis. Weiterlesen über den neuen `offset`.
- **Statischer Export:** Die URLs `/wiki/<id>` hängen am Client-State (`history.pushState`/`popstate`), nicht am Next-Router; nginx liefert `wiki.html` für alle `/wiki/…`-Pfade.
- **Inhaltsverzeichnis:** ab 4 Abschnitten mit Überschrift (Schwelle von der Factory festgelegt). Datum der letzten Änderung entfällt (nicht einfach ermittelbar).
- **Hinweis zusammengeführte Seite:** Der Titel der aufgelösten Seite ist nirgends gespeichert; der Hinweis nennt den Titel der verbleibenden Seite („Die aufgerufene Seite wurde mit ‚X‘ zusammengeführt“).
- **Mobil:** Baum und Quellenpanel als Sheets (Radix), Panel als Vollbild.

## C) Deploy-Schritte
1. `.env` aus `.env.example` anlegen (`POSTGRES_DSN`, `JWT_PUBLIC_KEY_PATH`, `REGISTRY_URL`, `SEARCH_TOOLS_URL`), Compose-Sync, Container `alice-wiki-view` bauen und starten.
2. Container `alice-source-registry` und `alice-search-tools` neu bauen (`scan=false`, `offset`).
3. nginx-Konfiguration neu laden (`/api/wiki/`, `/wiki/`).
4. Frontend deployen (`./scripts/deploy-frontend.sh`).
Keine Datenbank-Migration, kein n8n.

## Deployment (2026-12-03)

- Frontend gebaut und deployt (Route `/wiki`), Compose-Sync (nur alte Build-Chunks entfernt).
- `alice-wiki-view` neu angelegt, gebaut, Health ok. `alice-source-registry` und `alice-search-tools` neu gebaut, Health ok; ETL-Stufen liefen nach dem Neustart des Registers weiter.
- nginx: `nginx -t` ok, neu geladen. `/wiki/<id>` liefert 200, `/api/wiki/` ohne JWT 401.
- Mit dem Sync liegen auch die Lint-Dateien von `alice-wiki-ingest` (PROJ-130) auf dem Server; der Container bleibt gestoppt und wurde nicht neu gebaut.
- **AK-45 (Live-Test):** bestanden – echter Wiki-Bestand (Stichprobe aus PROJ-129) am Desktop und am Handy geprüft.
- **AK-46 (Live-Test):** in der WebApp nicht prüfbar, da es dort keine Gast-Konten gibt und geben wird. Gäste (nur per Sprache) haben keinen Zugriff auf das Wiki. Serverseitig abgedeckt durch `test_access_roles` (403 für `guest` auf allen Routen).

## Erweiterung: Mehrwort-Suche mit Teiltreffern (Issue #53, AK-47..50)

- Eine Implementierung in `alice-wiki-view/app/wiki.py` (`Snapshot.ranked`), genutzt von der Ansicht und von `wiki_search` (PROJ-132).
- Suchbegriff wird an Leerzeichen in Wörter zerlegt (normalisiert, ohne Duplikate). Wort = Teilstring, beliebige Reihenfolge, verteilt über Titel, Aliase, Kennungen (ISIN/WKN, gehashte Kennungen nur als ganzes Wort) und Volltext.
- Rangfolge: exakte Wortfolge in Titel/Kennung/Alias (wie bisher) → alle Wörter in Titel/Alias/Kennung → Wörter im Volltext (exakte Folge vor verteilten Wörtern); danach Titel, ID.
- Teiltreffer nur, wenn keine Seite alle Wörter enthält: mindestens aufgerundete Hälfte der Wörter, sortiert nach Anzahl gefundener Wörter. Einzelwort: nie Teiltreffer.
- Passt der gesamte Begriff (z. B. IBAN in Vierergruppen) auf eine Kennung, wird er nicht zerlegt.
- API: `GET /wiki/search` liefert zusätzlich `partial` (bool) und je Treffer `missing` (fehlende Wörter). Frontend zeigt bei `partial` die Überschrift „Keine exakten Treffer, ähnliche Seiten:“ und je Treffer „Fehlt: …“ (i18n de/en). Hervorhebung: ganzer Begriff, sonst erstes im Text gefundene Wort.
- Annahme: Schwelle = aufgerundete Hälfte der Wörter.

## Deployment Erweiterung (2026-12-04)

- PR #54 (Issue #53, gemeinsam mit PROJ-132): `alice-wiki-view` und `alice-chat-stream` neu gestartet, Frontend gebaut und deployed. Keine Migration, kein n8n, keine nginx-Änderung.
- Live: Die gemeinsame Suche (`Snapshot.ranked`) findet Mehrwort-Begriffe in beliebiger Reihenfolge und liefert Teiltreffer – im Chat über `wiki_search` geprüft („ING Depot“ normaler Treffer, „Vanguard FTSE North America“ Teiltreffer), siehe PROJ-132/design.md, AK-44.
