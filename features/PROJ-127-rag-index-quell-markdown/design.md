# Architektur: PROJ-127 RAG-Index aus der Quell-Markdown (#27)

**Spec:** [spec.md](spec.md) · **Stand:** 2026-11-30

## A) Betroffene Bausteine
```
alice-rag-index (neuer Container, Python/FastAPI, Port 8022, nur Docker-Netz, keine nginx-Route)
+-- Arbeitsschleife Stufe `rag` (Arten document, email, image), höchstens N Quellen gleichzeitig (Standard 2)
|   +-- Reihenfolge je Runde: neu fällige Quellen (seit dem ersten Start fällig geworden) → Bestand
|   +-- Quell-Markdown über das Register lesen (nie direkt aus dem Repo, nie schreiben)
|   +-- Chunking: Kopf-Chunk + Volltext-Chunks (~500 Zeichen, Seitenmarken, Überlappung ~10 %)
|   +-- Metadaten je Art aus dem Frontmatter (ungültige Werte → leer + Log)
|   +-- Schreiben nach Weaviate in Portionen (Standard 50 Chunks je Aufruf), danach alte Stände löschen
|   +-- gelöschte Quelle → alle Chunks der Quelle entfernen
+-- GET /health, GET /status
+-- GET /index/sources (Quell-ids je Collection: alle bzw. mit Kopf-Chunk) und
    POST /index/remove (Chunks von Quell-ids entfernen) für den Abgleich

Weaviate (vorhanden, unverändert) — drei neue Collections, Schema in schemas/, angelegt von
scripts/init-weaviate-schema.sh (idempotent, legt nur Fehlendes an)
+-- DocumentChunk   (Dokumente)
+-- EmailChunk      (Mails)
+-- ImageChunk      (Bilder)

alice-source-registry (PROJ-115, kleine Erweiterung der Übernahme)
+-- `settled`: Stufen, die done, skipped ODER failed_permanent sein müssen (classify bei rag)
+-- `changed_since`: nur Arbeit, die seit einem Zeitpunkt fällig wurde (neu vor Bestand), ohne Neuaufbau-Arbeit

alice-etl-rebuild (PROJ-120, Ergänzung)
+-- neue Abgleich-Ebene 9 „Register ↔ RAG-Index“ (über alice-rag-index)

PostgreSQL (Migration 2026-11-30_PROJ-127_rag_index.sql, Abschnitt 24 in init-schema.sql)
+-- Stufe `rag`: resets_on_fields {deleted, parents}
+-- alice.rag_state: Zeitpunkt des ersten Starts (Grenze Bestand/neu)

Alte Collections (Document, Email, Image, Invoice, …), alice-tool-search, n8n-Workflows, Redis: unverändert
```

**Ein neuer Dienst** statt Erweiterung eines vorhandenen: Die Stufe hat eine eigene Last (nur Weaviate und sein Vektorisierer), eine eigene Parallelität und ist der einzige Schreiber der neuen Collections. Aufbau wie die übrigen ETL-Stufen (`alice-document-database`, `alice-thumbnails`).

**Nummer der Abgleich-Ebene:** Die Spec nennt sie „Ebene 5“; die Nummern 5–8 sind seit PROJ-123/124/126 belegt. Die neue Ebene heißt deshalb **Ebene 9 „Register ↔ RAG-Index“** (bei der Prüfung so angekündigt). AK-49 („Ebenen 1–4 laufen“) gilt sinngemäß für alle übrigen Ebenen.

## B) Datenmodell

### Collections (Weaviate)
Je Art eine Collection, ein Objekt = ein Chunk. Vektorisiert (Textvektorisierer, wie bisher) und für die Stichwortsuche (BM25) indexiert wird **nur der Chunk-Text**. Alle anderen Eigenschaften sind Metadaten: filterbar, nicht vektorisiert, nicht in der Stichwortsuche.

| Gruppe | Eigenschaften |
|---|---|
| alle | `text` (Chunk-Text), `source_id`, `chunk_kind` (`head`/`text`), `chunk_index` (laufende Nummer, Kopf = 0), `page_type` (`Seite`/`Folie`/`Blatt`), `page` (z. B. `7` oder Blattname), `page_number` (Zahl bei Seite/Folie), `title`, `language`, `parents` (Mail-ids), `indexed_at`, `generation` (Stand, siehe unten) |
| Dokument | `doc_type`, `document_date`, `sender`, `recipient`, `tags`, `classification_uncertain` |
| Mail | `from_name`, `from_address`, `to_names`, `to_addresses`, `cc_names`, `cc_addresses`, `date`, `category`, `has_attachments`, `message_id`, `in_reply_to` |
| Bild | `taken`, `city`, `district`, `country`, `country_code`, `camera_make`, `camera_model`, `latitude`, `longitude`, `section` (`Beschreibung`/`Text im Bild`) |

- Datumswerte (`document_date`, `date`, `taken`) als Datumstyp: Bereichsfilter und Sortierung. `taken` ohne Zeitzone (Kamerauhr) wird als UTC-Wanduhrzeit abgelegt, so bleibt die Reihenfolge erhalten.
- Ortsfelder mit Wort-Tokenisierung (klein geschrieben): Teilstring-Filter wie in der alten Bildsuche („*rimi*“ trifft Rimini).
- Kennungen, `source_id`, Kategorie, Typ: exakte Werte (Feld-Tokenisierung).
- Keine Rollen- oder Zugriffsinformation im Index (Spec).
- Zu lange Metadaten werden gekürzt (2.000 Zeichen); der Kopf-Chunk und der Chunk-Text nie.

### Kennungen und Stände
- Jeder Chunk hat eine **stabile Kennung**, abgeleitet aus Collection, Quell-id, `generation` und laufender Nummer.
- `generation` = Prüfsumme über alle Chunk-Texte und Metadaten einer Quelle. Unveränderte Markdown → gleiche `generation` → gleiche Kennungen: erneutes Indexieren überschreibt dieselben Objekte, nichts wird doppelt (AK-30), direkt im Index geänderte Objekte werden wieder auf den Markdown-Stand gesetzt (AK-33).
- Geänderte Markdown → neue `generation`: Die neuen Chunks werden **neben** den alten geschrieben, erst danach werden alle Chunks der Quelle mit anderer `generation` gelöscht. Scheitert das Schreiben, bleibt der alte vollständige Stand stehen; bereits geschriebene neue Chunks werden wieder entfernt (AK-34, AK-43). Der Kopf-Chunk wird als letzter geschrieben, damit es höchstens kurz zwei Kopf-Chunks einer Quelle gibt.

### PostgreSQL
- **Stufe `rag`** (vorhanden seit PROJ-115, Position 50, `audio`/`video` übersprungen, setzt bei Inhalts- und Frontmatter-Änderung zurück): zusätzlich `resets_on_fields = {deleted, parents}` — Löschen, Rückkehr und neue Eltern-Mail eines Anhangs lösen einen neuen Lauf aus. Fundorte (`locations`) lösen nichts aus (AK-37).
- **`alice.rag_state (id = 1, first_start)`**: einmal beim ersten Start gesetzt. Neu = Quellen, deren `rag` danach fällig wurde (Registrierung, Änderung, Hand-Korrektur); Bestand = alles übrige. Neuaufbau-Arbeit (PROJ-120) läuft wie bisher nach normaler Arbeit.

### Voraussetzungen je Art (bei der Übernahme im Register geprüft)
| Art | Bedingung |
|---|---|
| document, email | `extract` = done und `classify` ∈ {done, failed_permanent} |
| image | `extract` (Beschreibung, PROJ-125) = done; `classify` ist für Bilder übersprungen |
| audio, video | `rag` = skipped (vom Register bei der Registrierung gesetzt) |

## C) Abläufe

**Indexieren (je Quelle):** Übernahme beim Register → Markdown über das Register lesen → Kopf-Chunk + Volltext-Chunks + Metadaten bauen → vorhandene `generation` der Quelle in Weaviate nachsehen → neue Chunks in Portionen schreiben (Kopf zuletzt) → alte Stände der Quelle löschen → `done` ans Register. Während der Arbeit hält ein Herzschlag die Übernahme.

**Inhaltsteil:** Frontmatter und `# Titel` liefert das Register schon getrennt. Entfernt werden die Zeilen „- Original: …“ (Link aufs Original), bei Mails der Abschnitt „## Anhänge“ (immer der letzte), bei Dokumenten ohne Text der Platzhalter „Kein Text extrahiert.“ (Frontmatter `extraction.empty`). Bilder: Text vor „## Text im Bild“ = Abschnitt `Beschreibung`, der Inhalt des Codeblocks darunter = Abschnitt `Text im Bild`.

**Chunking:** Seitenmarken sind Zeilen `## Seite <n>`, `## Folie <n>`, `## Blatt <Name>` am Zeilenanfang (Vorkommen im Fließtext zählen nicht). Je Seite wird der Text in Stücke von höchstens Chunk-Größe geteilt; Schnitt an der letzten guten Grenze vor der Größe (Absatz → Zeile → Satzende → Leerzeichen → hart). Der nächste Chunk beginnt ~10 % vor dem Ende des vorherigen (an einer Wortgrenze). Reste unter der Mindestlänge werden an den vorherigen Chunk derselben Seite angehängt. Am Chunk-Rand werden nur Leerzeichen und Zeilenumbrüche entfernt; Steuerzeichen und leere Chunks fallen weg. Jeder Schritt rückt mindestens ein Zeichen vor (keine Endlosschleife).

**Kopf-Chunk:** Titel, Zusammenfassung und je Art: Dokument Typ/Absender/Empfänger, Mail Absender (Name)/Kategorie, Bild Ort (Stadt, Land). Vorhandene Angaben als eigene Zeilen; fehlt alles, steht der Titel bzw. Platzhalter-Titel der Quelle aus dem Register.

**Gelöschte Quelle:** Das Register gibt gelöschte Quellen mit `deleted` heraus (ohne Voraussetzungen, auch bei gesperrter Markdown); der Dienst löscht alle Chunks der Quelle und meldet `done`. Kehrt sie zurück, geht `rag` wieder auf `pending` und sie wird neu indexiert.

**Fehler:**
- Weaviate (oder Vektorisierer) nicht erreichbar, Collection fehlt: Arbeit ohne Fehlversuch zurückgeben, Warnung ins Log, neue Arbeit für eine Wartezeit (Standard 30 s) pausieren, danach selbständig weiter.
- Einzelne Chunks abgelehnt, Zeitüberschreitung beim Schreiben: Stufe `failed` mit verständlicher Meldung (Backoff aus PROJ-115, nach 5 Fehlversuchen `failed_permanent`); im Index bleibt der alte vollständige Stand.
- Markdown gesperrt oder fehlt (Register 409): Arbeit zurückgeben, Index unverändert.
- Ungültiges Metadatum (z. B. Datum): Feld bleibt leer, Log nennt Feld und Wert, Stufe wird `done`.
- Der Dienst wird während des Ersetzens beendet: alter vollständiger Stand + evtl. ein Teil des neuen; nach der Zeitüberschreitung (PROJ-115) übernimmt der Dienst die Quelle erneut und räumt auf.

**Health:** `unhealthy` (503), wenn Weaviate nicht antwortet (direkte Prüfung bei jedem Aufruf) oder das Register länger als die Karenzzeit (Standard 60 s) nicht erreichbar ist bzw. die Arbeitsschleife steht; `warning` (200) bei kurzer Register-Störung, fehlender Collection oder Pause.

**Abgleich Ebene 9 (alice-etl-rebuild):** liest über `GET /index/sources` von alice-rag-index die Quell-ids je Collection (alle, mit Kopf-Chunk) und vergleicht mit dem Register:
- „fehlt im Index“: nicht gelöschte Quelle der Art document/email/image mit `rag` = done ohne Kopf-Chunk → Reparatur: `rag` erneut (über das Register).
- „verwaist im Index“: Chunks einer gelöschten oder unbekannten Quelle → Reparatur: `POST /index/remove`.
- Sicherung gegen Massenreparatur, Ereignisse, Ergebnis je Ebene wie die übrigen Ebenen. alice-rag-index oder Weaviate nicht erreichbar → Ebene 9 nicht geprüft, Ergebnis „unvollständig“ mit Grund, übrige Ebenen laufen, nichts wird am Index repariert. `RAG_INDEX_URL` leer → Ebene 9 aus.

## D) Technische Entscheidungen
- **Weaviate über die REST/GraphQL-Schnittstelle mit httpx** (wie alice-chat-stream), kein neuer Client: wenige Aufrufe (Batch schreiben, Batch löschen mit Filter, Gruppen zählen), gut nachbildbar im Test.
- **`generation` statt reiner Positions-Kennung:** Nur so bleibt bei einem Fehler mitten im Schreiben der alte Stand vollständig (AK-43). Die Kennungen bleiben aus Quelle, Stand und Position ableitbar und für denselben Markdown-Stand gleich (keine Dubletten).
- **Voraussetzungen im Register prüfen** (`settled`, `changed_since`) statt im Dienst: kein Übernehmen und Zurückgeben in Schleifen, Reihenfolge und Exklusivität bleiben beim Register.
- **Neu vor Bestand nach Fälligkeitszeitpunkt** (`updated_at` der Stufe) statt nach Registrierungszeit wie bei PROJ-125/126: Die Spec zählt auch Änderungen und Hand-Korrekturen alter Quellen als „neu“.
- **Abgleich über den Dienst** statt direkt gegen Weaviate: alice-rag-index bleibt einziger Schreiber der Collections und kennt Collection-Namen und Verbindung.
- **Keine Schema-Anlage durch den Dienst:** Fehlt eine Collection, würde Weaviate sie sonst automatisch mit falschem Schema anlegen. Der Dienst prüft vor dem Schreiben, dass sie existiert, sonst Arbeit zurück + Warnung.

## E) Abhängigkeiten
- Python: `fastapi`, `uvicorn`, `httpx` (wie die übrigen Dienste). Keine neuen Pakete.
- Neue Variablen (Platzhalter in `docker/compose/automations/alice-rag-index/.env.example`): `REGISTRY_URL`, `WEAVIATE_URL`, `POSTGRES_DSN`, optional `RAG_CONCURRENCY`, `RAG_POLL_SECONDS`, `RAG_CHUNK_SIZE`, `RAG_CHUNK_OVERLAP`, `RAG_CHUNK_MIN`, `RAG_BATCH_SIZE`, `RAG_WEAVIATE_TIMEOUT_SECONDS`, `RAG_WEAVIATE_RETRY_SECONDS`, `RAG_COLLECTION_DOCUMENT`, `RAG_COLLECTION_EMAIL`, `RAG_COLLECTION_IMAGE`, …
- alice-etl-rebuild: neue Variable `RAG_INDEX_URL` (leer = Ebene 9 aus).

## F) Test- und Deploy-Plan
- **Unit:** Chunking (Größe, Seitengrenzen, Überlappung, Verlustfreiheit, harte Teilung, Reste, Steuerzeichen, Seitenmarken im Fließtext), Inhaltsteil je Art, Kopf-Chunk, Metadaten (ungültige Werte, leere Werte, Kürzung).
- **Integration (Wegwerf-Postgres):** echter Register-Code im Prozess + temporäres Git-Repo + nachgebildetes Weaviate (gleiche Schnittstelle, Fehler einspielbar): AK-1–9, 15–25, 28–44, Neuaufbau (AK-40/41), Reihenfolge und Parallelität (AK-38/39), Register-Erweiterung.
- **Integration (Wegwerf-Weaviate, `TEST_WEAVIATE_URL`):** Collections aus den Schema-Dateien mit `vectorizer: none`, Vektoren aus einem Test-Vektorisierer: Hybrid-/Stichwortsuche Seite 7 (AK-26), Bildsuche Inhalt/Ort/Zeit/Zählung (AK-27), Ersetzen/Löschen gegen echtes Weaviate, Setup-Skript zweimal (AK-52). Im Container-Test läuft ein Selbsttest gegen das Wegwerf-Weaviate des Container-Tests.
- **alice-etl-rebuild:** Ebene 9 mit nachgebildetem alice-rag-index (AK-46–50).
- **Nicht in der Factory prüfbar:** echter Textvektorisierer (Vektor-Hälfte der Hybridsuche nur mit Test-Vektoren), Live-Tests AK-53–55 (macht der Mensch nach dem Deploy).
- **Deploy-Schritte (Mensch):** Migration anwenden; `./scripts/init-weaviate-schema.sh http://weaviate:8080` (legt nur die drei neuen Collections an); `.env` für alice-rag-index anlegen; `RAG_INDEX_URL` in der `.env` von alice-etl-rebuild; Compose-Sync; `make rebuild` für alice-source-registry, alice-rag-index, alice-etl-rebuild.

## Decision Log
| Entscheidung | Alternativen | Abwägung |
|---|---|---|
| Neuer Dienst alice-rag-index | Stufe in alice-document-database | Andere Last (Weaviate statt Postgres), eigene Parallelität, eigene Collections; Muster der übrigen Stufen |
| Stand-Kennung `generation` | Kennung nur aus Position (überschreiben) | Überschreiben ließe bei Fehlern einen halb ersetzten Stand stehen (AK-43) |
| Ebene 9 statt 5 | Ebene 5 umnummerieren | 5–8 sind belegt; Umnummerieren bräche gespeicherte Ergebnisse und die Status-Ansicht |
| Abgleich über alice-rag-index | alice-etl-rebuild liest Weaviate direkt | ein Schreiber, eine Konfiguration der Collections; Ausfall von Dienst oder Weaviate → Ebene 9 unvollständig |
| Neu = seit erstem Start fällig geworden | Registrierungszeit (PROJ-125/126) | Spec zählt Änderungen/Hand-Korrekturen als neu; zurückgegebene Bestandsarbeit kann dadurch vorgezogen werden (selten, harmlos) |

## Umsetzung (2026-11-30)
- **alice-rag-index** (neu, Port 8022): `app/chunking.py` (Seiten, Schnitt an natürlichen Grenzen, Überlappung, Reste), `app/source.py` (Inhaltsteil je Art, Kopf-Chunk, Metadaten, `generation`), `app/index.py` (Weaviate REST/GraphQL: Batch schreiben, Batch löschen mit Filter in Runden, Gruppen zählen), `app/worker.py` (Arbeitsschleife, neu vor Bestand, Ersetzen ohne halben Stand), `app/main.py` (`/health`, `/status`, `/index/sources`, `/index/remove`). Standardwerte: 500 Zeichen, Überlappung 10 % (50 Zeichen), Rest-Mindestlänge 80, 50 Chunks je Schreibaufruf, Parallelität 2, Abfragefrist 10 s.
- **Register:** Übernahme-Optionen `settled` und `changed_since`; Stufe `rag` mit `resets_on_fields {deleted, parents}`. Zwei bestehende Register-Tests angepasst: Löschung und neue Eltern-Mail setzen jetzt auch `rag` zurück (wie schon `database`), damit gelöschte Quellen aus dem Index verschwinden und `parents` an den Chunks aktuell bleibt. Teure Stufen (extract, classify) bleiben unberührt.
- **Schemas:** `schemas/document-chunk.json`, `email-chunk.json`, `image-chunk.json`; in `scripts/init-weaviate-schema.sh` ergänzt (legt nur Fehlendes an).
- **alice-etl-rebuild:** Ebene 9 (`rag_missing` → `rag` erneut, `rag_orphan` → Entfernen über alice-rag-index), `RAG_INDEX_URL`.
- **Abweichungen/Präzisierungen:** Kopf-Chunk der Bilder trägt keinen Abschnitt (er stammt aus keinem). Fehlen die Collections, nimmt der Dienst gar keine Arbeit an (Warnung in `/health`), statt Arbeit zu übernehmen und zurückzugeben. Eine Inhalts-Hand-Korrektur setzt laut PROJ-118 auch `classify` zurück; der Index wird dann nach der erneuten Klassifizierung aktualisiert.

## Deployment (2026-12-01)

- Deploy-Schritte 1–5 durchgeführt (Migration, Weaviate-Collections `DocumentChunk`/`EmailChunk`/`ImageChunk`, `.env` für `alice-rag-index` und `alice-etl-rebuild`, Sync, Rebuilds von `alice-source-registry`, `alice-rag-index`, `alice-etl-rebuild`).
- **Schritt 6 (bestanden):** `/health` = `healthy`, keine Fehler/Warnungen; `/status` zeigt den Bestandsdurchlauf ohne Anstoß (kurz nach dem Start 103 Quellen / 7.097 Chunks, 0 `failed`, 0 `released`). Größtes Dokument: 1.265 Chunks ohne Probleme geschrieben.
- **Live-Test AK-53, Dokument-Teil (bestanden):** Stichprobe direkt gegen Weaviate mit dem echten Vektorisierer an einem 125-seitigen Dokument: wörtlicher Satz von Seite 45 → Treffer 1 ist Seite 45 (kombinierte Suche); Umschreibung ohne gemeinsame Wörter, nur Vektorsuche → Seite 45 auf Platz 2 (hinter dem thematisch benachbarten Chunk von Seite 41), kombiniert Platz 1. Die Vektorhälfte der Hybridsuche, die die Factory nicht prüfen konnte, funktioniert.
- **Hinweis für PROJ-128:** In Weaviate heißt der Chunk-Typ des Volltexts `text` (nicht `body`); der Kopf-Chunk heißt `head`.
- **Noch offen (Merker angelegt):** AK-53 Mail- und Foto-Teil (beim Test waren `EmailChunk` und `ImageChunk` noch leer, der Bestand arbeitete zuerst die Dokumente ab), AK-54 (Chat-Antwortzeit während des Bestandsdurchlaufs), AK-55 (nächtlicher Abgleich Ebene 9 ohne Lücken; Kopf-Chunks je Collection = nicht gelöschte Quellen mit `rag` = done).
- **Live-Test AK-53, Mail- und Bild-Teil (bestanden, 2026-12-01):** Bestandsdurchlauf hat nachgezogen: Kopf-Chunks `DocumentChunk` 2.799, `EmailChunk` 7.622, `ImageChunk` 2.040 (Bilder wachsen mit der Bestandsbeschreibung PROJ-125); 11.554 Quellen / 134.466 Chunks, 0 `failed`, 0 `released`. Stichprobe gegen Weaviate: Bild „Frau lächelt vor Orchideen im Gewächshaus“ mit Ortsfilter `*hannov*` → richtiges Bild (Hannover, `taken` gesetzt) auf Platz 1 (Score 1,0); Mail „Strickpullover und Wolle entdecken Top Preis-Leistung“ → richtige Mail auf Platz 1 (die Scores der Top 3 sind mit 0,5 gleich, Rangfolge dennoch korrekt).
- **Live-Test AK-54 (bestanden mit Hinweis, 2026-12-04):** Während der Bestand weiter durch den Index läuft (39.005 Bilder warten noch auf ihre Beschreibung aus PROJ-125), beantwortet der Chat die Fragen richtig, braucht unter der aktuellen GPU-Last aber 40–115 s. Die Last kommt hauptsächlich von der Bildbeschreibung (PROJ-125), nicht vom RAG-Index; vom Menschen so abgenommen.
- **Live-Test AK-55 (bestanden, 2026-12-04):** Nächtlicher Abgleich 2026-12-02, -03 und -04 (02:00): Ebene 9 jeweils 0 Lücken. Kopf-Chunks je Collection = nicht gelöschte Quellen mit `rag` = `done`: `DocumentChunk` 2.801 = 2.801, `EmailChunk` 7.652 = 7.652, `ImageChunk` 13.408 = 13.408. Die übrigen Bilder kommen mit der Bestandsbeschreibung (PROJ-125) nach.
