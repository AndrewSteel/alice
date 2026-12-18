# Architektur: PROJ-129 Wiki-Ingest (#31)

**Spec:** [spec.md](spec.md) · **Stand:** 2026-12-02

## A) Betroffene Bausteine
```
alice-wiki-ingest (neuer Container, Python/FastAPI, Port 8024, nur Docker-Netz, keine nginx-Route)
+-- Arbeitsschleife Stufe `wiki` (Arten document, email, image), Parallelität konfigurierbar (Standard 1)
|   +-- Reihenfolge je Runde: neue Quellen (seit dem ersten Start fällig geworden) → Bilder (ohne LLM)
|   |   → Bestand (nur nach Freigabe und nur im Zeitfenster, chronologisch alt → neu)
|   +-- je Quelle: Markdown über das Register lesen → LLM über alice-llm-gateway (Hintergrund-Schlüssel,
|   |   Thinking aus, Zeitgrenze) → Antwort prüfen → Seiten ändern → ein Commit über das Register
|   +-- gelöschte Quelle / Mail nicht mehr `important` / Bild: Beiträge entfernen bzw. `skipped`, ohne LLM
+-- GET /health, GET /status
+-- POST /ingest/{id}      Einzel-Anstoß (Stichprobe), auch bei gesperrtem Bestand und außerhalb des Fensters
+-- POST /rebuild/reset    Wiki verwerfen (für den Neuaufbau ab `wiki`)

alice-source-registry (PROJ-115, erweitert) — einziger Schreiber ins Git-Repo
+-- GET  /wiki/tree        Dateien unter wiki/ mit Blob-ID; Hand-Änderungen werden vorher committet
+-- POST /wiki/read        Dateiinhalte
+-- POST /wiki/commit      Dateien schreiben/löschen + EIN Commit des Pipeline-Autors (ganz oder gar nicht,
|                          Journal gegen Absturz); mit `batch` Sammel-Commit nach PROJ-115
+-- POST /wiki/reset       wiki/ leeren außer SCHEMA.md und README.md (ein Commit)
+-- GET  /stages/{s}/ids   fällige Quellen einer Stufe (nur Liste, keine Übernahme) für die Bestandsreihenfolge
+-- Prüflauf (alle 60 s): uncommittete Änderungen unter wiki/ → Commit „Alice Hand-Korrektur“
    (`manual: wiki …`), setzt nie eine Stufe zurück, nie `manual`
alice-etl-rebuild (PROJ-120, kleine Erweiterung): Start „ab wiki“ ruft POST /rebuild/reset (WIKI_INGEST_URL)
PostgreSQL: alice.wiki_state (erster Start = Grenze Bestand/neu); Stufe `wiki` setzt bei Löschung/Rückkehr zurück
Frontend, n8n, nginx: keine Änderung
```

Ein neuer Dienst statt Erweiterung des Registers: Das Register bleibt dünn (nur Git + Zustand), die LLM-Logik gehört in die Stufe. Das Register bleibt der **einzige Git-Schreiber**: dadurch gibt es keine Sperrkonflikte mit seinem Prüflauf, jeder Commit enthält nur seine Pfade, und der Wiki-Dienst braucht keinen NAS-Mount.

## B) Das Wiki-Format (steht auch in `wiki/README.md`, Vorlage `app/templates/README.md`)
- Ordner `wiki/<typ>/` (persons, organizations, contracts, accounts, securities, places, topics) mit `index.md`, Startseite `wiki/index.md`, `wiki/SCHEMA.md` (Mensch), `wiki/README.md` (Dienst).
- Seite = Datei `<titel>-<seiten-id>.md` mit Frontmatter `type`, `id` (`p-` + 10 Zeichen, stabil), `title`, `aliases`, `sources` (Quell-IDs, vom Dienst aus den Aussagen berechnet), `schema`.
- Aussage = Listenpunkt unter `## Abschnitt`: `- [**Zustand:** ]Text [Quelle](src:<quell-id>)… <!-- s=<aussagen-id> state=<zustand> [date=…] [by=<id>] -->`. Der Kommentar ist maßgeblich (maschinenlesbar für PROJ-131/132), die sieben Zustände heißen `fact`, `synthesis`, `interpretation`, `hypothesis`, `open_question`, `contradiction`, `outdated`.
- Links: `src:<quell-id>` löst über das Register auf (bleibt bei Umbenennung/`deleted/` gültig), `page:<seiten-id>` über das Frontmatter der Seite.

## C) Abläufe
1. **Ingest einer Quelle.** Das LLM schreibt nie Seitendateien, es liefert **Operationen** als JSON (`add`, `mark`, `remove`, `cite` je Seite; neue Seiten mit Typ, Titel, Aliasen). Der Dienst prüft sie gegen die Regeln der Spec und wendet sie auf die geparsten Seiten an. Dadurch gilt unabhängig vom Inhalt von `SCHEMA.md` und von der Qualität der Antwort: jede Aussage hat einen Quellenlink; Links nur auf die verarbeitete Quelle, ihre `important`-Eltern-Mails und auf der Seite schon belegte Quellen; Seitenlinks nur auf existierende bzw. im selben Ingest angelegte Seiten (sonst Klartext); Fremdes wird nie gelöscht, nur Widerspruch/Veraltet markiert; Zahlen, Quellen und Texte anderer Quellen bleiben, weil die Seite nie neu geschrieben wird (auch bei 300 Quellen).
2. **Kandidaten.** Der Dienst sucht die Seiten, die das LLM sehen soll: Seiten, die die Quelle schon belegen (Änderung), Seiten der Eltern-Mails, Seiten deren Titel/Alias (auch Originalschrift, ISIN) im Quelltext vorkommen (bis zu 12). Zu jeder Seite: Aliase, Quellen, Aussagen mit ID (bei sehr langen Seiten: die der Quelle und die neuesten, der Rest wird gezählt).
3. **Phase 1 ohne Sperre** (lange): Quelle in Abschnitten (Kontextgrenze, nichts wird ausgelassen) → je Abschnitt ein LLM-Aufruf → Prüfung → Arbeitskopien. Bei Änderung einer Quelle werden vorab ihre Beiträge aus den Arbeitskopien entfernt; das LLM leitet sie aus der neuen Fassung neu ab.
4. **Phase 2 mit Schreibsperre** (kurz): Wiki neu einlesen (Hand-Änderungen!), die aufgezeichneten Operationen auf die **aktuellen** Seiten anwenden, Dateien bauen (inkl. Typ-Index bei neuen/umbenannten Seiten), ein Commit `wiki: <quell-id> <titel>`. So bleiben bei Parallelität 2 die Aussagen beider Quellen erhalten, mit je einem eigenen Commit.
5. **Löschen / Kategoriewechsel / Bild:** Beiträge der Quelle entfernen (Seiten ohne Aussagen dürfen stehen bleiben), kein LLM; `wiki` = `done` bzw. `skipped`. Das Register setzt ein `skipped`-`wiki` bei Feldänderung (z. B. `category`) zurück, damit `promotion → important` eingespielt wird.
6. **Reihenfolge und Freigabe.** Neue Quellen (`changed_since` = erster Start aus `alice.wiki_state`) laufen immer. Bestand: nur mit `WIKI_BACKLOG_RELEASED=true` und im Fenster (Standard 01:00–06:00); Sortierung nach `document_date` / Mail-`date` / `captured`; die Daten liest der Dienst einmal aus den Markdowns (Liste über `/stages/wiki/ids`) und übernimmt die Quellen einzeln in dieser Reihenfolge. Bestand und Neuaufbau schreiben Sammel-Commits.
7. **Fehler.** Gateway weg → Arbeit ohne Fehlversuch zurück, Pause, Warnung. Zeitüberschreitung, kein JSON (nach einem zweiten Versuch), Regelverstoß, Seite mit ungültigem Frontmatter → `failed` mit Meldung (Backoff, 5 → `failed_permanent`), Wiki unverändert. `SCHEMA.md` leer/nicht lesbar → Stufe pausiert (kein Fehlversuch), Healthcheck `unhealthy` mit Grund. Quelle während des Ingests geändert (Heartbeat meldet 409) → Ergebnis verworfen, Arbeit zurück.
8. **Absturz.** `/wiki/commit` führt ein Journal (`.git/alice-wiki-journal.json`): beim Start des Registers werden halb geschriebene Dateien auf den Stand von HEAD zurückgesetzt; vollständig geschriebene Sammel-Dateien werden committet. Es gibt nie einen Teil-Commit.
9. **Hand-Änderungen** unter `wiki/` (auch `SCHEMA.md`) committet der Prüflauf des Registers unter „Alice Hand-Korrektur“; sie setzen keine Stufe zurück. `SCHEMA.md` legt der Dienst nur an, wenn sie fehlt, und überschreibt sie nie; `README.md` hält er aktuell.

## D) Technische Entscheidungen
- **Operationen statt Seiten-Neuschreiben:** erzwingt die Regeln im Dienst (AK-17–19, 59–61), vermeidet Verlust bei langen Seiten (AK-20), ermöglicht Wiedergabe auf frischen Seiten bei Nebenläufigkeit (AK-45) und hält die Antwort klein. Preis: Das LLM muss das Format kennen; es steht im Systemprompt des Dienstes (nicht in `SCHEMA.md`).
- **Ein Antwortformat, ein Aufruf je Abschnitt** statt Zwei-Schritt-Entitätserkennung: Kandidaten werden vom Dienst ohne LLM bestimmt (Namen, Aliase, ISIN) — spart GPU-Zeit, ist testbar.
- **Gleiche Entität, neuer Titel:** Liefert das LLM eine „neue“ Seite mit gleichem Typ und gleichem (normalisiertem) Titel wie eine vorhandene, wird die vorhandene ergänzt (AK-16).
- **Register als einziger Schreiber** (siehe oben) statt NAS-Mount im neuen Dienst.
- **Index-Seiten erzeugt der Dienst** deterministisch (Liste der Seiten eines Typs), nicht das LLM (AK-13).
- **Stufe `wiki` bei Löschung/Rückkehr:** `resets_on_fields = {deleted}` (Migration `2026-12-02_PROJ-129_wiki_ingest.sql`). Hinweis: Ein neuer Eltern-Mail-Eintrag setzt `wiki` nicht zurück (Test `test_new_parent_keeps_finished_stages` aus PROJ-124 bleibt gültig).
- **Neue Konfiguration** (Platzhalter in `.env.example`): Sprache, Parallelität, Freigabe des Bestands (Standard gesperrt), Zeitfenster, Zeitgrenze je LLM-Aufruf, Kontextgrenze (`WIKI_SOURCE_CHARS`), Kandidatenzahl, Abfragefrist (`WIKI_POLL_SECONDS`).

## E) Test- und Deploy-Plan
| AK | Nachweis | Art |
|---|---|---|
| AK-1–10, 28–31 | Ende-zu-Ende gegen das echte Register (in-process), Wegwerf-Postgres, temporäres Git, Gateway-Mock | `tests/test_e2e.py` |
| AK-11–13, 22–24, 58–60 | Seitenformat, Index, Wertpapiere/Depots, sieben Zustände | `test_pages.py`, `test_e2e.py` |
| AK-14, 15 | `id`-basierte Links (Format-Test), Umbenennung mit stabiler Seiten-ID | `test_pages.py`, README |
| AK-16–21, 61 | Regeln für die LLM-Antwort, 300-Quellen-Seite, Widerspruch, Veraltet | `test_pages.py`, `test_e2e.py` |
| AK-25–27 | Sprache, Aliase in Originalschrift, Kandidaten | `test_e2e.py` |
| AK-32–39 | Gateway-Mock prüft Schlüssel/Thinking, Reihenfolge, Freigabe, Fenster, Einzel-Anstoß, Sammel-Commit, Abschnitte | `test_e2e.py` |
| AK-40–46 | Gateway weg, ungültig, Zeitüberschreitung, Absturz beim Schreiben (Journal), gesperrte Markdown, kaputte Seite, Parallelität 2, Hand-Änderungen | `test_e2e.py`, Registry-Test `test_wiki_interface.py` |
| AK-47, 48 | Reset behält SCHEMA/README, Neuaufbau-Hook | `test_e2e.py`, `alice-etl-rebuild/tests` |
| AK-49 | keine nginx-Route (Container-Test ruft nur intern auf) | Container-Test |
| AK-53–57 | SCHEMA im Prompt, Hand-Änderung, nie überschrieben, Pause bei leer, erste Fassung | `test_e2e.py`, `qa-report.md` |
| AK-50–52 | Live-Tests mit echtem LLM und Daten | nur nach Deploy durch den Menschen |

Nicht ohne Produktivsysteme testbar: echtes LLM (Qualität der Seitenwahl, Chinesisch), echter NAS, Chat-Latenz (AK-51), 24-h-Aktualität (AK-52) → Attrappen, im Bericht als „nicht live geprüft“.

**Deploy-Schritte für den Menschen:**
1. Migration `sql/migrations/2026-12-02_PROJ-129_wiki_ingest.sql` anwenden.
2. Gateway-Schlüssel `wiki-ingest` (Stufe `background`) in `/srv/warm/llm-gateway/clients` anlegen; `.env` für `alice-wiki-ingest` aus `.env.example` (Standard: Bestand gesperrt).
3. Compose-Sync, `alice-source-registry` neu bauen (neue Wiki-Endpunkte; **zuerst**), dann `alice-wiki-ingest` bauen und starten; `alice-etl-rebuild` mit `WIKI_INGEST_URL` in der `.env` neu bauen.
4. Prüfen: `wiki/` im Repo mit `SCHEMA.md`, `README.md`, Index-Seiten; `SCHEMA.md` lesen und bei Bedarf anpassen (AK-57).
5. Stichprobe von 30–50 Quellen über `POST http://alice-wiki-ingest:8024/ingest/<id>` (AK-50), Ergebnis in Git prüfen; danach `WIKI_BACKLOG_RELEASED=true` setzen und den Dienst neu starten (Bestand läuft nachts, AK-51/52 live prüfen).

## Nachtrag #33 (Fehler aus Live-Test AK-50)
- **Kennungen:** `idents` im Frontmatter (IBAN/Konto-/Depotnummer als gekürzter SHA-256, ISIN/WKN normalisiert; bei deutscher IBAN zusätzlich die Kontonummer). Der Dienst liest sie aus der Quelle (Regex, IBAN mit Prüfsumme) und aus der LLM-Antwort (`identifiers`, nur wenn sie wirklich in der Quelle stehen). Kandidatensuche und Neuanlage nutzen sie: gleiche Kennung + gleicher Typ = vorhandene Seite wird ergänzt, der neue Name wird Alias. Nennt das LLM keine Kennung, gilt die einzige passende Kennung der Quelle.
- **Depot ↔ Wertpapier:** Nennt die Quelle eine Depotnummer, verlinkt der Dienst selbst jedes von der Quelle belegte Wertpapier mit den Depotseiten dieser Nummer (und umgekehrt), als Aussage mit Quellenlink.
- **Kürzung:** Der Dienst kürzt IBAN, Zahlen nach Konto/Depot/account (auf Kontoseiten jede Zahl ab 8 Stellen) in Aussagen, Titeln und Aliasen auf die letzten 4 Stellen (`…1234`), unabhängig von `SCHEMA.md`.
- **Titel:** Ohne lateinische Buchstaben wird der erste lateinische Alias zum Titel (alter Titel → Alias), sonst wird die Antwort abgelehnt.
- **Veraltet:** `by` auf die eigene Aussage wird abgelehnt; `by` auf eine Referenz einer später in derselben Antwort stehenden Aussage funktioniert.

## Decision Log
| Entscheidung | Alternative | Abwägung |
|---|---|---|
| LLM liefert Operationen, Dienst schreibt Seiten | LLM liefert ganze Seiten | Regeln hart durchsetzbar, nichts geht bei langen Seiten verloren, Wiedergabe bei Nebenläufigkeit; dafür festes Operationsformat |
| Wiki-Commits über das Register | eigener Git-Zugriff im neuen Dienst | ein Schreiber, keine Sperrkonflikte, kein NAS-Mount im Dienst |
| Bestandsreihenfolge über Liste fälliger IDs + Datum aus der Markdown | Datumsspalte im Register | keine Schemaänderung an `alice.sources`, kein Backfill; Preis: einmaliges Lesen der Markdowns je Aufbau der Liste |
| Seiten-/Quellenlinks `page:`/`src:` mit stabilen IDs | Dateinamen/Wikilinks | bleibt bei Umbenennung/Verschieben gültig (AK-14/15), einfach für PROJ-131/132 aufzulösen |

## Deployment Nachtrag #33 (2026-12-02)

- Compose-Sync, Rebuild und Health von `alice-wiki-ingest`: ok. Beim Start entstand der Commit `wiki: init structure`; die 32 vorhandenen Seiten blieben unverändert.
- Danach als Fehler festgestellt: Die Neuklassifizierung aus PROJ-118 setzt `wiki` als neue Arbeit auf `pending`. Ein Dokument (`o62j7679acs0`, aus der Stichprobe) wurde trotz gesperrtem Bestand eingespielt. Der Dienst ist gestoppt (Folge-Issue #45).
- **Offen:** Wiki-Reset und zweiter Lauf der 40er-Stichprobe (AK-50), nach Abschluss der Neuklassifizierung und dem Deploy von #45.

## Nachtrag (#45): Massen-Neuverarbeitung ist Bestand
**Fehler:** Das Register löschte `rebuild_run` beim Zurücksetzen der Folgestufen (`database`/`rag`/`wiki`) nach einer Neuklassifizierung. Der Wiki-Ingest hielt sie dadurch für neue Arbeit (`changed_since`) und spielte sie rund um die Uhr ein.
**Behebung:** `_reset_dependents` im Register übernimmt die Kennzeichnung der schreibenden Stufe (`rebuild_run` von `classify`, wenn dessen Ergebnis geschrieben wird). Schreibt keine Neuaufbau-Arbeit (neuer Inhalt, Hand-Korrektur, Löschung, Einzel-Anstoß), bleibt das Feld leer, die Quelle gilt weiter als neue Arbeit. Der Wiki-Ingest bleibt unverändert: `changed_since` schließt gekennzeichnete Stufen schon aus, sie laufen nur als Bestand (gesperrt = nie, freigegeben = Zeitfenster, chronologisch). Neuaufbau nach PROJ-120 kennzeichnet `wiki` über `release_rebuild` bereits.
**Test:** `test_reset_by_rebuild_write_keeps_rebuild_flag` (Register).

## Deployment Fehlerbehebung #45 (2026-12-03)

- Compose-Sync, Rebuild und Health von `alice-source-registry`: ok.
- Live geprüft während der laufenden Neuklassifizierung (PROJ-118): Ein Stichproben-Dokument, das schon im Wiki war (`e7aq9cu0z0hv`), stand nach der Neuklassifizierung mit `rebuild_run = 0` auf `wiki` = `pending`, also als Bestand. Eine neu importierte Mail kam ohne Kennzeichnung als neue Arbeit an.
- Schon vor dem Fix ohne Kennzeichnung eingereiht (bleiben neue Arbeit): 18 Quellen aus der 40er-Stichprobe und 7 neue Mails.
- `alice-wiki-ingest` bleibt gestoppt bis zum Wiki-Reset und dem zweiten Lauf der Stichprobe (AK-50) nach Abschluss der Neuklassifizierung.

## Zweiter Lauf der Stichprobe (AK-50, 2026-12-04)

- Neuklassifizierung (PROJ-118) und Neukategorisierung der Mails (PROJ-123) abgeschlossen. Wiki über `POST /wiki/reset` am Register zurückgesetzt (40 Dateien, ein Commit), danach `alice-wiki-ingest` mit dem Stand von PROJ-130 neu gebaut und gestartet; Bestand gesperrt (`WIKI_BACKLOG_RELEASED=false`).
- Die 35 Quellen der Stichprobe vom 2026-12-02 erneut eingespielt (Einzel-Anstoß bzw. als neue Arbeit direkt nach dem Start), je 8–140 s, 0 `failed`.
  - Seiten erzeugt oder ergänzt: 20 Quellen. Ergebnis 26 Seiten: 3 Personen/Konten, 5 Verträge, 5 Organisationen, 12 Wertpapiere (u. a. ein Depot mit verlinkten ETFs, ein Tagesgeldkonto, enercity AG mit Strom-, PULS- und Wärmepumpenvertrag, Telekom/MagentaZuhause L, Anthropic, Enterprise).
  - „Keine wiki-relevanten Aussagen“: 12 Quellen, darunter die China-Quellen (Ctrip-Flugticket, Reiseunterlagen, ein chinesischer Marketing-Pitch), Telekom-Rechnung 2017, Reolink-Rechnung, Hotelrechnung, die weitergeleitete Beratungs-Mail und die Lyxor-/Vanguard-Kaufabrechnung `kwsqr5g7q4ay`.
  - Übersprungen (Mail nach der Neukategorisierung nicht mehr `important`): 3 Quellen (`z7g1bi7u4lri`, `1haj56f2uw2v`, `13dcqhzajubp`).
- **Offen:** AK-50, Prüfung durch den Menschen (Seitenwahl, Richtigkeit, Quellenlinks, Formulierung, Namen/Aliase; besonders: ob die leeren China-Quellen und die Kaufabrechnung wirklich keine Fakten liefern sollen), danach `WIKI_BACKLOG_RELEASED=true`, Sync, Rebuild. AK-51 (Chat-Latenz während des Bestands) und AK-52 (neues Dokument / neue `important`-Mail binnen 24 h) nach der Freigabe.

### Stichprobe mit überarbeiteter SCHEMA.md (2026-12-04, Läufe 2 und 3)

Befund des Menschen nach Lauf 1: Rechnungen mal übernommen, mal verworfen (Hotel, Lidl, Reolink, Onlineprinters, Telekom 2017); Reisen und Vereinsaktivitäten nicht als Zusammenhang erkannt. Ursachen: SCHEMA.md ließ Einzelkäufe nur in die Chronik einer *vorhandenen* Organisation (Reihenfolge-Abhängigkeit; der Lint spielt keine Quellen neu ein), Themen setzten „mehrere Quellen“ voraus, die der Ingest je Aufruf nie sieht.

- **SCHEMA.md** (`dc9952c`, `d4ef40c`, vom Menschen ins Wiki übernommen): jede rechnungsstellende Organisation und jeder Verein mit Bezug bekommt eine Seite; Einzelkäufe, Hotels, Mietwagen sind nie Verträge, sondern Chronik-Ereignisse; laufende Verträge (Strom, Gas, Internet, Abo, Zusatzdienste) sind immer Vertragsseiten; Kundinnen/Kunden bekommen eine Personenseite; Themen (Reise, Verein/Aktivität, größeres Vorhaben) ab der ersten Quelle; Rechnungen an den Haushalt sind immer wiki-relevant.
- **Prompt-Fehler behoben** (`d4ef40c`): Das Beispiel „…1234“ der Kürzungsregel im Prompt (`ingest.py`) wurde in Lauf 2 als Kontoendung in einen Seitentitel übernommen (der Alias mit der echten Endung war richtig). Jetzt: „…“ gefolgt von den tatsächlichen letzten 4 Ziffern. 99 Tests grün; Rebuild.
- **Lauf 3** (45 Quellen: Stichprobe + neue Arbeit seit dem Start; 42 eingespielt, 3 Mails nicht mehr `important`, 0 Fehler, ca. 20 min): 35 Seiten. Hotel, Reolink, Telekom 2017, Onlineprinters, Lidl und eine Kanzlei haben Seiten; der Mietwagen ist kein Vertrag mehr; Strom-, Energiemanager-, Internet- und Wärmepumpenvertrag sind Vertragsseiten; ein Reise-Thema (USA) ist entstanden; kein „…1234“ mehr.
- **Bekannte Fehler und Grenzen (→ Phase 4.6):**
  - Falscher Personenlink: Ein Link mit dem Namen von user2 verweist auf die Personenseite von user1; eine Seite für user2 fehlt. Der Dienst prüft nicht, ob Linktext und Titel/Alias der Zielseite zusammenpassen; der Lint erkennt es nicht (Link nicht kaputt). → `/refine PROJ-129`.
  - Themen-Dubletten: zwei Reise-Themen für dieselbe Reise mit leicht abweichendem Titel (die Kandidatensuche über Titel/Aliase findet das erste nicht). → `/refine PROJ-129` (Kandidatensuche), `/refine PROJ-130` (Zusammenführung).
  - Reihenfolge-Abhängigkeit: Hotel nicht mit dem Reise-Thema verknüpft, Vereinsaktivität nur in der Chronik der Druckerei. → PROJ-146 (Nachlauf mit Bestand).
  - Schwankung zwischen Läufen (einzelne Organisationen in Lauf 2 angelegt, in Lauf 3 „keine wiki-relevanten Aussagen“).
- **AK-50:** vom Menschen abgenommen (2026-12-04); die Fehler oben sind für Phase 4.6 eingeplant.
- **Freigabe des Bestands (2026-12-04 16:14 UTC):** `WIKI_BACKLOG_RELEASED=true`, Sync, Rebuild; `/status`: `backlog_released: true`, Fenster 01:00–06:00. Erster Bestandslauf in der Nacht zum 2026-12-05. Offen: AK-51 (Chat-Latenz während des Bestandsfensters), AK-52 (neues Dokument / neue `important`-Mail binnen 24 h).

## Bugfix Kontextüberlauf (AK-62 bis AK-65, EC-12, EC-13)

- **Gesamtgröße statt nur Quelltext (AK-62):** `Ingest._fit` baut je Abschnitt die Anfrage und schätzt ihre Größe pessimistisch (`WIKI_CHARS_PER_TOKEN`, Standard 2,5 Zeichen/Token) inkl. Systemprompt mit SCHEMA.md und der reservierten Antwortlänge (`WIKI_MAX_TOKENS`). Passt sie nicht: erst weniger Aussagen je Kandidatenseite (EC-12; die Aussagen der Quelle bleiben sichtbar, geschrieben wird weiterhin per Operationen, andere Aussagen und Quellenlinks bleiben unberührt), dann weniger Kandidaten, dann kürzere Eltern-Mail-Texte, zuletzt wird der Abschnitt halbiert (EC-13: nur dieser Abschnitt).
- **Einstellbar (AK-63):** `WIKI_CONTEXT_TOKENS` (Standard 32768; mit dem LLM-Server ab 2026-12-09 auf 65536 setzen).
- **Gateway lehnt trotzdem ab (AK-64):** `LlmClient` erkennt „exceeds the available context size“ als `ContextOverflow`; der Ingest senkt das Limit um 20 % und versucht erneut (bis 8-mal). Bleibt es zu groß: `ContextTooLarge` → `failed` mit Meldung „zu groß für das Kontextfenster“. Da die Registry jedes `fail` zählt, wird beim letzten Versuch stattdessen mit 24 h Verzögerung freigegeben (Ereignis mit Meldung), damit nie `failed_permanent` entsteht.
- **Einmaliger Reset (AK-65):** beim ersten Schleifendurchlauf nach dem Start setzt der Worker alle `wiki`-Stufen mit `failed`/`failed_permanent` und Fehlertext „exceeds the available context size“ über die Registry-Retry-Schnittstelle auf `pending` (Zähler 0) und loggt die Anzahl. Spätere Fehler tragen eine andere Meldung und werden nicht erneut zurückgesetzt.
- **Deploy-Hinweis:** nur `alice-wiki-ingest` neu bauen; `WIKI_CONTEXT_TOKENS=65536` in der `.env` setzen (nur auf dem Server).

## Deployment Bugfix Kontextüberlauf (#67, 2026-12-18)

- PR #68 gemerged, `WIKI_CONTEXT_TOKENS=65536` in der `.env` auf dem Server gesetzt, `alice-wiki-ingest` neu gebaut. Health: ok.
- **AK-65 live:** beim Start „Reset 395 wiki entries with a context overflow error to pending“; die Einträge laufen seitdem wieder durch.
- **Live geprüft:** in den ersten ~8 Minuten mehrere Quellen ohne Fehler abgearbeitet (Seiten geändert bzw. „keine wiki-relevanten Aussagen“); keine `ContextOverflow`-/`ContextTooLarge`-Meldungen, keine Tracebacks.
- **Offen:** AK-64 (Absenken des Limits bei Gateway-Ablehnung) trat bisher nicht auf und ist live nicht beobachtet; Fortschritt des Bestands (395 Quellen) und mögliche `failed`-Einträge mit „zu groß für das Kontextfenster“ im Verlauf prüfen.
