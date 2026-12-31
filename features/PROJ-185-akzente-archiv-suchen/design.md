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
