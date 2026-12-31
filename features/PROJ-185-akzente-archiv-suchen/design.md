# PROJ-185: Design – Akzente bei allen Archiv-Suchen gleichsetzen

## Idee
Eine Schreibweisen-Regel (`fold.py`), überall gleich angewendet. Jeder gespeicherte Text bekommt zwei Schreibweisen
(`base`: Akzente weg, ä/ö/ü → a/o/u, ß → ss; `expanded`: ä/ö/ü → ae/oe/ue). Ein getipptes Wort wird in seinen eigenen
Schreibweisen gesucht (mit Umlaut: beide, ohne Umlaut: eine). So gilt Müller = Mueller = Muller, aber Mueller ≠ Muller.

## Aufbau
1. **`fold.py`**: reine Funktionen (`forms`, `index_text`, `query_text`, `fold_props`). Je eine identische Kopie in
   `alice-search-tools`, `alice-rag-index`, `alice-wiki-view` und `scripts/accent_fold.py` (ein Test prüft Gleichheit).
   Gemeinsame Testfälle: `tests/fold_cases.json`, in Suche und Wiki verwendet.
2. **Weaviate (Bilder, Dokumente, Mails):** je Filterfeld eine Zwillings-Eigenschaft `<feld>_fold` (filterbar) und
   `text_fold` (nur für die Stichwortsuche, nicht vektorisiert). `alice-rag-index` schreibt sie bei jedem neuen Chunk
   (AK-19). Die Filter (`like_words`) suchen jedes Wort in allen Schreibweisen auf `<feld>_fold`; die Textsuche läuft
   als Hybrid über `text` + `text_fold` mit angehängten Wortformen, bei Gleichstand steht die getippte Schreibweise
   vorn (kleiner Zuschlag, AK-7).
3. **PostgreSQL (Dokumentliste, strukturierte Abfragen):** Funktion `alice.fold_search(text)` (Erweiterung `unaccent`)
   liefert beide Schreibweisen; die Filter prüfen `fold_search(spalte) LIKE ANY(muster)`. Gilt für Buchungen, Kontoauszüge,
   Rechnungen (Absender, Position), Verträge, Wertpapiere, Dokumente (Absender, Empfänger, Tags). Gruppen bleiben getrennt.
4. **Passende Empfänger (AK-5):** `to_matched` vergleicht mit denselben Schreibweisen, gibt aber die Originalnamen aus.
5. **Wiki:** `wiki.py` vergleicht Titel, Alias und Text über `Spell` (zwei Schreibweisen). Der Ausschnitt sucht die
   Fundstelle über eine zeichenweise Zuordnung und hebt sie im Originaltext hervor (auch bei getrennt geschriebenem
   Akzent). Gleicher Rang: Seite mit getippter Schreibweise zuerst.
6. **Umstellung des Bestands:** `scripts/accent-fold-migration.py` (`status` / `schema` / `run`): ergänzt die
   Eigenschaften und füllt sie aus den vorhandenen Eigenschaften je Chunk (Merge per Chunk-Id, ohne LLM, ohne
   Markdown, Vektoren unverändert). Chunks werden in Id-Reihenfolge besucht, der letzte Id steht in einer
   Statusdatei → unterbrechbar, keine Lücken, keine Dubletten.
7. **Suche während der Umstellung (AK-16):** `SEARCH_ACCENT_LEGACY=true` (Standard) behält zusätzlich die alten
   PROJ-151-Schreibweisen auf den Originalfeldern. Nach der Umstellung auf `false` setzen (schneller).

## Entscheidungen / Abweichungen
- Kein neuer Container. Weaviate bekommt neue Eigenschaften (einmalige Ergänzung), PostgreSQL eine Funktion.
- SQL-Filter bleiben Teilstring-Suchen über den ganzen Begriff (wie bisher, auch für IBAN/ISIN); Weaviate-Filter
  behalten „jedes Wort muss passen“.
- Titelfilter in ETL-Status und Chatliste bleiben unverändert (außerhalb des Umfangs).
- Annahme: Schreibweisen ohne Eintrag in `unaccent` (sehr selten) werden nicht gleichgesetzt.

## Umsetzungsnotizen
Umgesetzt wie oben beschrieben. Tests: `test_accent_fold.py` (Suche, Postgres), `test_wiki_accents.py`,
`test_index.py::test_write_adds_folded_twins`, `scripts/tests/test_accent_fold_migration.py`.

## Deployment
**Deployt am 2026-12-31** (PR #142, Merge `d6aec98`): Migration, Weaviate-Felder, `alice-rag-index`, `alice-search-tools`, `alice-wiki-view` neu gebaut, nginx neu geladen, Bestand umgestellt.

**Umstellung des Bestands**
- 217.942 Bild-, 121.731 Dokument- und 72.647 Mail-Abschnitte, zusammen unter einer Stunde (rund 300 Abschnitte pro Sekunde, `--pause 0.2`).
- Kontrolllauf mit neuer Statusdatei: 0 Änderungen in allen drei Collections, Anzahl der Abschnitte unverändert. Stichprobe von 20 Bild-Abschnitten: Vektoren und Originalfelder unverändert.
- 18 während der Umstellung neu importierte Mail-Abschnitte trugen die Felder bereits (AK-19).
- Abweichung vom PR: Das Skript lief in einem temporären Container (`python:3.12-slim`, Netz `backend`), weil Weaviate vom Host aus nicht erreichbar ist.
- Während und kurz nach dem Lauf brauchte die Bildsuche mit Suchtext 2 bis 3 s (vermutlich Nacharbeit von Weaviate), wenige Minuten später wieder rund 0,2 s.

**Live-Tests**
- **AK-20 bestanden:** Ort „Mogan“ und „Mogán“ liefern je 85 Bilder (vorher 0 und 85).
- **AK-21 bestanden:** Median der zehn Suchen 108 ms statt 96 ms (erlaubt bis 296 ms), keine Zeitüberschreitung.
- **AK-22 bestanden** (Test durch den Nutzer): „Zeige mir Fotos aus Mogan“ zeigt im Chat Bilder aus Mogán.

| Suche (Median aus 7 Läufen am Suchdienst) | vorher | nachher |
|---|---|---|
| Bilder, Ort „Mogan“ | 39 ms | 46 ms |
| Bilder, Ort „Mogán“ | 47 ms | 49 ms |
| Bilder, „Strand“, Ort „Shanghai“ | 70 ms | 68 ms |
| Bilder, „Sonnenuntergang am Meer“ | 225 ms | 212 ms |
| Dokumente, „Stromrechnung“ | 94 ms | 96 ms |
| Dokumente, „Zählerausbau“ | 121 ms | 141 ms |
| Dokumente, Absender „Müller“ | 40 ms | 112 ms |
| Mails, „Rechnung“ | 97 ms | 104 ms |
| Mails, Absender „Müller“ | 238 ms | 279 ms |
| Mails, „Termin“, Absender „Köhler“ | 476 ms | 564 ms |

**Offen:** `SEARCH_ACCENT_LEGACY=false` in der `.env` von `alice-search-tools` setzen und den Dienst neu erstellen. Der Bestand ist vollständig umgestellt, die alte Suche kostet nur noch Zeit.
