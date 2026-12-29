# Architektur: PROJ-181 Notenblätter erkennen

**Spec:** [spec.md](spec.md) · **Stand:** 2026-12-28

## A) Betroffene Bausteine
```
alice-text-extraction (Stufe `extract`, erweitert; kein neuer Container)
+-- Kandidatenprüfung: OCR-Seiten (method ocr/mixed, auch ohne Text) oder Notensatz-PDF
|   (Notensymbole im Text oder Notenschrift unter den Schriften der ersten Seiten; Wingdings zählt nicht)
+-- Vision-Aufruf über alice-llm-gateway (eigener Hintergrund-Schlüssel, enable_thinking=false),
|   genau ein Bild: erste PDF-Seite bzw. erstes eingebettetes Bild; Dateiname als Hinweis
+-- Inhaltsteil neu zusammensetzen: Angaben oben; OCR-Seiten fallen weg, außer sie sind je Seite
|   lesbar (Wörter-Heuristik ohne LLM); Seiten mit Textebene bleiben immer
+-- Schreiben über das Register (`sheet_music` im Frontmatter: erkannt, Modell, Angaben)
+-- Probelauf über den Bestand (Hintergrundschleife, nur bei Leerlauf der Hauptschleife)
+-- Freigabe-Schleife: schreibt erkannte, nicht ausgenommene Blätter aus den gespeicherten Ergebnissen um
+-- Interne Schnittstelle (nur Docker-Netz, keine nginx-Route):
    GET  /sheet-music/scan                Zähler + Liste der erkannten Notenblätter
    POST /sheet-music/exclude/{id}        dauerhaft ausnehmen (DELETE nimmt zurück)
    POST /sheet-music/release             Freigabe des Bestands

alice-document-classify (Stufe `classify`, kleine Erweiterung)
+-- Hat das Frontmatter `sheet_music.detected`, entsteht das Ergebnis ohne LLM:
    Titel `<Präfix> Notenblatt <Titel> – <Komponist>`, Typ Document, Schlagwörter „Noten“ + Namen,
    deutsche `summary` allein aus den Angaben, Absender/Empfänger/Datum leer

PostgreSQL (Migration 2026-12-28_PROJ-181_sheet_music.sql, Abschnitt 31 in init-schema.sql)
+-- alice.sheet_music_scan: Ergebnis je Quelle (Hash des Originals, Urteil, Angaben, Titel alt/neu,
    Seitenzahlen, ausgenommen, umgeschrieben)
+-- alice.text_extraction_state: Marker `sheet_music_scan` (Probelauf), `sheet_music_release` (Freigabe)
```
**Kein neuer Dienst:** Die Erkennung gehört zur Extraktion (sie ersetzt den OCR-Text, den diese Stufe schreibt), braucht Originale, Rendering (PyMuPDF) und die Schleife samt Register-Anbindung, die dort schon laufen. Die Klassifizierung bekommt nur den Zweig ohne LLM, damit der Titel nicht aus dem Zeichensalat entsteht und kein zweiter Modellaufruf nötig ist.

## B) Datenmodell
`alice.sheet_music_scan` (eine Zeile je Quelle, die geprüft oder ausgenommen wurde):
`source_id` (PK), `file_hash` (Hash des Originals beim Prüfen; weicht er ab, verfällt das Ergebnis, EC-8), `verdict` (`sheet` / `not_sheet` / NULL = nur ausgenommen), `details` (JSONB, Angaben inkl. Modell), `old_title`, `new_title`, `pages_removed`, `pages_kept`, `excluded`, `rewritten_at`, `scanned_at`, `attempts`.
Ausnehmen gilt unabhängig vom Hash, überlebt Neuextraktion und Neuaufbau (AK-22).

Frontmatter-Feld `sheet_music` (nur bei erkannten Blättern):
`{detected: true, model, title, composer, lyricist, arranger, performer, first_line, <name>_latin}`. Leere Angaben entfallen. Bei Rücknahme (ausgenommen) wird das Feld auf `null` gesetzt, nur wenn die Quelle umgeschrieben war.

## C) Abläufe
**Neue/geänderte Dokumente (Stufe `extract`):** Extraktion wie bisher → ausgenommen? → Kandidat? → Gateway-Aufruf → Urteil.
- nicht eindeutig / „kein Notenblatt“ → alles wie ohne PROJ-181 (AK-5)
- Gateway weg/Zeitüberschreitung → Arbeit zurück ohne Fehlversuch, Pause der Aufrufe (AK-27); nichts wird klassifiziert, weil `extract` offen bleibt
- leere/unbrauchbare Antwort → `fail` mit Backoff; im letzten Versuch läuft das Dokument wie bisher weiter, Warnung im Log (AK-28)
- Notenblatt → Inhaltsteil + `sheet_music`, Ergebnis wird in `sheet_music_scan` vermerkt

**Probelauf:** Nach dem Start einmalig. Kandidaten = `extract` erledigt, Art `document`, nicht gelöscht, ohne passendes Ergebnis. Markdown lesen (OCR-Seiten, Fundorte), Original finden, Kandidat prüfen, Bild rendern, Modell fragen, Ergebnis in die Tabelle. **Nichts wird geschrieben.** Die Schleife läuft nur, wenn die Hauptschleife leer ist: neue Dokumente gehen vor (AK-25). Gateway weg → Pause ohne Fehlversuch; unbrauchbare Antwort → Fehlversuch gezählt (nach 3 = fehlgeschlagen). Neustart: bereits geprüfte Quellen werden übersprungen (AK-24).

**Freigabe:** `POST /release` setzt den Marker. Die Schleife schreibt für jede Zeile `sheet`, nicht ausgenommen, nicht umgeschrieben, deren Hash noch zum Register passt, mit `batch=true` (Sammel-Commits), ohne Modellaufruf. Die Inhaltsänderung setzt `classify` und die Folgestufen zurück (Register, `resets_on_fields content`). Ohne Freigabe schreibt auch ein Neustart nichts (AK-24).

**Ausnehmen:** Zeile `excluded = true`. War die Quelle schon umgeschrieben, wird `extract` über `release_rebuild` zurückgesetzt; die Extraktion sieht die Ausnahme, schreibt den OCR-Text wieder und setzt `sheet_music` auf `null` (AK-23).

## D) Technische Entscheidungen
- **Lesbarkeit je Seite** ohne LLM: Anteil wortähnlicher Tokens (Schwelle konfigurierbar) plus Funktionswörter (de/en); chinesische Seiten über den Anteil CJK-Zeichen.
- **Kandidat Notensatz-PDF:** Prüfung am rohen Text vor dem Entfernen der Private-Use-Zeichen und an den Schriftnamen der ersten Seiten.
- **Gleiche Antwort → kein Commit** (AK-17): der Inhalt ist deterministisch aus Angaben, Fundorten und Seiten; das Register schreibt bei gleichem Text nichts.
- **Interne Schnittstelle ohne Anmeldung:** wie die anderen ETL-Dienste, nur im Docker-Netz.
- **Datenschutz:** Die Liste wird nur ausgeliefert, nie ins Repo geschrieben; im Log stehen Zähler und Quell-IDs, keine Titel.

## E) Umgebungsvariablen (Platzhalter in `.env.example`)
`LLM_GATEWAY_URL`, `LLM_GATEWAY_KEY`, `SHEET_MODEL`, `SHEET_LLM_TIMEOUT_SECONDS`, `SHEET_LLM_RETRY_SECONDS`, `SHEET_READABLE_MIN_RATIO`, `SHEET_IMAGE_MAX_SIDE`, `SHEET_SCAN_PAUSE_SECONDS`, `SHEET_SCAN_PAGE`.

## F) Tests (AK → Nachweis)
| AK | Nachweis |
|---|---|
| 1–5, 9, 26 | Worker-Tests mit Modell-Mock (Zahl/Inhalt der Bilder, Prompt, Schlüssel, `enable_thinking`) |
| 6–8, 10, 11, 18 | Klassifizierungs-Tests, Frontmatter-Test mit Register |
| 12–17 | Inhaltsbau-Tests, Worker-Test, E2E gegen echtes Register (kein Commit bei Wiederholung) |
| 19–25 | Scan-Tests mit In-Memory-Store und Postgres (Probelauf, Liste, Ausnehmen, Freigabe, Neustart) |
| 27, 28 | Worker-Tests (Gateway aus, unbrauchbar bis zum letzten Versuch) |
| 29 | Prüfung: keine nginx-Route |
| 30–32 | Live nach Deploy (Mensch) |

## G) Deploy-Schritte (Mensch)
1. Migration `sql/migrations/2026-12-28_PROJ-181_sheet_music.sql` anwenden.
2. Gateway-Schlüssel `text-extraction background <key>` in `/srv/warm/llm-gateway/clients`, Gateway neu laden; `.env` von `alice-text-extraction` um die Variablen ergänzen.
3. `alice-text-extraction` und `alice-document-classify` neu bauen. Der Probelauf startet von selbst, Bestand bleibt unverändert.
4. Liste prüfen (`GET /sheet-music/scan`), Fehler ausnehmen, dann `POST /sheet-music/release`.

## Deployment

**2026-12-29** (PR #128): Migration angewendet, Gateway-Schlüssel eingetragen und Gateway neu gestartet, `alice-text-extraction` und `alice-document-classify` neu gebaut.

- Geprüft: beide Dienste und das Gateway `healthy`, beide Tabellen vorhanden, keine Fehler in den Logs, Probelauf um 08:26 UTC gestartet, erste Ergebnisse ohne Fehlversuche.
- **Probelauf abgeschlossen:** 878 Kandidaten angesehen, 104 Notenblätter erkannt, 2 Originale nicht lesbar (`tnkzk1n8niir`, `x89ee5y480fp`).
- **AK-30 bestanden:** `d3wwpkkafyol` und `a3owa9nk4wbr` mit richtigem Titel, kein Brief oder Formular in der Liste (beurteilt nach Dateiname, altem Titel und erster Liedzeile).
- **Freigabe durch den Admin** ohne Ausnahmen: 104 Dokumente umgeschrieben; `classify`, `database` und `rag` fertig, `wiki` läuft nach.
- **Übersehene Noten:** `cxrjfn2mhb36`, `7sy313tn38xc`, `omr6pgl4vgp6` (Modell: kein Notenblatt) und etwa sieben Notensatz-PDFs, die nicht als Kandidaten erkannt wurden; ihre Titel sind brauchbar.
- **Schwache Titel, von Hand korrigierbar:** `011ewco1uk52`, `zm5cycv3tfih`, `guto3oe7k92r`, `fmmml4xe1w79`, `zpo0dirymg8g`.
- **Befund: Dateiname fehlt im Suchindex.** Der Dateiname steht im Inhaltsteil nur als Zeile `- Original: [...]`. `alice-rag-index` entfernt genau diese Zeilen (`strip_links`), deshalb ist ein Notenblatt nicht über seinen Dateinamen auffindbar.
- **Behebung (deployt 2026-12-29):** Die Angaben enthalten je Dateiname zusätzlich eine Zeile `- Dateiname: …`, die der Suchindex behält; die Original-Zeile bleibt als Link. Neue Notenblätter bekommen sie automatisch. Schon umgeschriebene ergänzt ein einmaliger Lauf ohne Modellaufruf: `python -m app.sheet.add_file_names` im Container `alice-text-extraction` (zählt nur), mit `--write` schreibt er. Von Hand korrigierte und ausgenommene Dokumente bleiben unverändert, ein zweiter Lauf ändert nichts. Ergebnis: 104 ergänzt, 0 Fehler; `classify`, `database` und `rag` danach wieder fertig, `wiki` läuft nach. Stichwortsuche im Index: `zm5cycv3tfih` steht bei „Notenblatt Elias“ auf Platz 1, bei „Elias“ allein auf Platz 27 von 30, weil viele Konzerttexte das Wort ebenso enthalten.
- **AK-31 bestanden** (2026-12-29, vom Nutzer im Chat geprüft).
- **AK-32 bestanden** (2026-12-29): `lszs66dczyav` (aufrecht) und `ytf08yf4gza3` (kopfstehend, 180°) haben den richtigen Titel und das Schlagwort „Noten“. Die Dateinamen enthielten den Titel ebenfalls; dass auch das gedrehte Bild gelesen wurde, zeigt die erste Liedzeile, die nur auf dem Blatt steht.
- Beobachtet an `ytf08yf4gza3`: Der Chorname aus der Fußzeile gilt als Interpret und ist verlesen („Isenhagen“ statt „Isernhagen“), steht also so im Titel; ein Teil des OCR-Zeichensalats blieb stehen, weil die Seite genug lesbaren Text hat.
- Keine offenen Live-Tests.
