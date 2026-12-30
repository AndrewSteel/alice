# Architektur: PROJ-117 Text-Extraktion → Quell-Markdown (#6)

**Spec:** [spec.md](spec.md) · **Stand:** 2026-11-22

## A) Betroffene Bausteine
```
alice-text-extraction (neuer Container, Python/FastAPI, Port 8014, nur Docker-Netz, keine nginx-Route)
+-- Arbeitsschleife: holt fällige Arbeit der Stufe `extract` (nur kind = document) aus dem Register,
|   höchstens N Quellen gleichzeitig (Standard 2)
+-- Lebenszeichen an das Register, solange eine Quelle in Arbeit ist (lange Scans, AK-33)
+-- Formate:
|   +-- PDF: Textebene je Seite; Seiten ohne brauchbare Textebene → OCR (Tesseract) einzeln, je Seite mit Zeitgrenze
|   +-- Textdokumente (doc/docx/docm/dotx/odt/ott/rtf): LibreOffice → HTML → Markdown (Überschriften, Absätze, Tabellen)
|   +-- Tabellen (xls/xlsx/xlsm/ods/ots): LibreOffice → xlsx → je Blatt eine Markdown-Tabelle (gespeicherte Werte)
|   +-- Präsentationen (ppt/pptx/pptm/pps/ppsx/odp/otp): LibreOffice → pptx → je Folie Text, Tabellen, Notizen
|   +-- csv, txt, md: Kodierung (UTF-8, sonst Windows-1252/ISO-8859-1) und Trennzeichen erkennen
+-- Spracherkennung ohne LLM (statistisch), OCR-Bereinigung aus dms-extractor-ocr übernommen
+-- liest die NAS-Freigaben nur (nas-volumes.yml wie die DMS-Container)
+-- schreibt ausschließlich über die Schnittstelle von alice-source-registry
+-- GET /health (healthy / warning / unhealthy mit Grund), GET /status (laufende Arbeit)

alice-source-registry (PROJ-115, kleine Erweiterungen der Schnittstelle)
+-- Abschluss „endgültig fehlgeschlagen“: fail mit Kennzeichen permanent → sofort failed_permanent
+-- Lebenszeichen (heartbeat) für eine übernommene Stufe: verschiebt den „hängend“-Zeitpunkt
+-- Übernahme (claim) optional nur für bestimmte Arten (kinds)
+-- Freigeben (release) optional mit Wartezeit: die Quelle wird erst danach wieder vergeben

alice-file-detection (PROJ-116, Änderung)
+-- Standard-Endungsliste `document` um alle Office-Formate erweitert (AK-14)

PostgreSQL, Redis, Weaviate, MQTT, nginx, Frontend, n8n: keine Änderung
dms-extractor-*: keine Änderung (laufen für das alte System weiter)
```

Ein neuer Dienst statt Erweiterung der alten Extraktoren: Die alten Container hängen an MQTT/Redis des alten Systems und dürfen sich nicht ändern (Spec). Ein Container für alle Formate, weil die Stufe genau einen Abschluss je Quelle meldet und PDF (Textebene + OCR) nicht mehr auf zwei Container verteilt sein darf.

## B) Datenmodell
- **Keine neuen Tabellen.** Zustand, Versuche, Fehler und Backoff liegen im Register (PROJ-115). Der Dienst selbst hält nichts dauerhaft; nach einem Neustart fängt das Register hängende Übernahmen ab.
- **Quell-Markdown** (über das Register geschrieben):
  - Inhaltsteil: Text des Originals ohne Kürzung. PDF mit mehr als einer Seite: je nicht leerer Seite `## Seite <n>`; Präsentation: je Folie mit Inhalt `## Folie <n>`, darunter `### Notizen`; Tabellenkalkulation: je Blatt `## Blatt <Name>` mit Markdown-Tabelle. Überschriften aus Textdokumenten rücken eine Ebene nach unten (Ebene 1 → `##`), weil `#` der Titel ist.
  - Frontmatter `extraction` (Inhaltseigenschaft, kein Zustand): `method` (`text`/`ocr`/`mixed`), `ocr_pages` (Liste der OCR-Seiten, sonst leer), `empty` (`true`, wenn kein Text herauskam).
  - Frontmatter `language`: ISO-Code oder leer.
  - Leeres Ergebnis: Hinweis „Kein Text extrahiert“ und Link(s) aufs Original.
- **Register:** Ursachen endgültiger Fehler stehen verständlich in `last_error` der Stufe (z. B. „PDF ist passwortgeschützt“, „Datei zu groß (250 MB, Grenze 200 MB)“), ohne NAS-Pfade.

## C) Abläufe
1. **Arbeit holen:** Ist ein Platz frei, fragt der Dienst das Register nach fälliger `extract`-Arbeit nur für `document` (so werden Bilder, Mails, Audio, Video nie übernommen, AK-3). Die exklusive Übernahme macht das Register (AK-4). Nichts zu tun → kurze Pause (Standard 10 s).
2. **Original finden:** Fundorte der Quelle aus dem Register. Der erste vorhandene lesbare Fundort wird verarbeitet (EC-8).
   - Kein Fundort lesbar, und die Freigabe (erstes Verzeichnis unter `/mnt/nas`) fehlt oder ist leer → NAS nicht erreichbar: Arbeit ohne Fehlversuch zurückgeben, Warnung im Log, neue Arbeit wird pausiert, bis die Freigabe wieder da ist (AK-24).
   - Freigabe da, nur die Datei fehlt → Arbeit ohne Fehlversuch zurückgeben, mit Wartezeit (Standard 1 h), damit die Quelle nicht dauernd neu vergeben wird; die Datei-Erkennung entscheidet über das Löschen (AK-25, EC-9).
3. **Prüfen:** Größe über der Grenze → sofort endgültig „Datei zu groß“ (AK-26). Endung nicht unterstützt → endgültig.
4. **Extrahieren** in einem Arbeits-Thread bzw. in Kindprozessen (LibreOffice, Tesseract) mit Zeitgrenzen:
   - PDF: Textebene je Seite. „Brauchbar“ heißt: genug Buchstaben/Ziffern (Mindestanzahl) und ein Mindestanteil lesbarer Zeichen (EC-1). Sonst wird genau diese Seite gerendert (300 dpi) und per OCR gelesen, je Seite mit eigener Zeitgrenze. Seiten mit Text gehen nie an die OCR (EC-2).
   - LibreOffice läuft mit eigenem, frischem Profil, Makros deaktiviert, ohne Netzwerk-Abrufe; Zeitgrenze je Datei.
5. **Lebenszeichen:** Solange eine Quelle in Arbeit ist, meldet der Dienst regelmäßig (Standard 60 s) ein Lebenszeichen ans Register. So wird ein 200-Seiten-Scan nicht nach 30 min als „hängend“ zurückgesetzt (AK-33). Stirbt der Dienst, bleiben die Lebenszeichen aus und PROJ-115 setzt die Stufe nach der Zeitüberschreitung zurück (AK-34).
6. **Schreiben:** Erst nach vollständiger Extraktion: ein Schreibaufruf ans Register mit `extraction`, `language` und dem Inhaltsteil. Das Register schützt `manual`-Felder und `content`, committet vorher Hand-Änderungen, erzeugt genau einen Commit „extract: <id> <title>“ (bzw. Sammel-Commit im Massenlauf), macht bei gleichem Inhalt keinen Commit und setzt bei geändertem Inhalt `database`/`rag`/`wiki` zurück (AK-2, AK-28–31). Danach `done`.
7. **Fehler:**
   - Endgültig (Passwort, kaputt, nicht unterstützt, zu groß) → `fail` mit Kennzeichen permanent → sofort `failed_permanent`, Markdown unverändert (AK-21, AK-22).
   - Vorübergehend (Zeitüberschreitung, Absturz von LibreOffice/Tesseract, Speicher, Unerwartetes) → normales `fail` mit Backoff aus PROJ-115 (AK-23).
   - Register-Repo nicht erreichbar (503) oder Markdown gesperrt (409) → Arbeit ohne Fehlversuch zurückgeben.
8. **Register nicht erreichbar** → keine neue Arbeit, Warnung im Log; nach einer Schonfrist (Standard 60 s) meldet `/health` „unhealthy“ mit Grund; kommt das Register zurück, geht es ohne Eingriff weiter (AK-35).
9. **Massenlauf:** Ist der Schalter für Sammel-Commits gesetzt, schreibt der Dienst mit dem Kennzeichen „Sammel-Commit“ des Registers (PROJ-115-Mechanismus, AK-2). Wie PROJ-120 den Massenlauf auslöst, entscheidet PROJ-120; bis dahin ist es ein Schalter in der `.env`.

## D) Technische Entscheidungen
- **PyMuPDF für PDF**, weil es in einem Paket Textebene je Seite, Erkennung von Passwortschutz/Beschädigung und das Rendern einzelner Seiten für die OCR liefert (das alte System brauchte dafür Node + poppler + zwei Container).
- **Abgeschnittene PDFs** (kein Dateiende-Marker am Ende) gelten als kaputt, auch wenn die Bibliothek Reste reparieren könnte: sonst würde ein halbes Dokument still als vollständig gespeichert (AK-22).
- **Tesseract (deu+eng) als OCR**, wie `dms-extractor-ocr`; Bereinigung aus dem alten OCR-Extraktor übernommen und um das Zusammenfügen von Trennungen am Zeilenende ergänzt (AK-8).
- **LibreOffice als einziger Umwandler** für alle MS-/OpenDocument-Formate in drei einheitliche Zwischenformate (HTML, xlsx, pptx), die dann mit kleinen Lesern (eigener HTML-Leser, openpyxl, python-pptx) in Markdown übersetzt werden. Ein Weg je Gruppe statt je Endung: alte Binärformate, Vorlagen, Makro- und Show-Varianten verhalten sich gleich (AK-9–12). Makros: frisches Profil mit höchster Makro-Sicherheit, Umwandlung führt keine Dokument-Makros aus.
- **Tabellenblätter:** gespeicherte Werte, ausgeblendete Blätter/Zeilen werden mitgenommen (EC-4, EC-5), leere Randzeilen/-spalten werden weggelassen, Zellen vollständig (EC-3).
- **Spracherkennung mit `langdetect`** (statistisch, ohne LLM, fester Zufallswert für reproduzierbare Ergebnisse). Unter der Mindestlänge oder bei Wahrscheinlichkeit unter 0,90 bleibt `language` leer (AK-18, EC-12).
- **Kodierung von txt/md/csv:** UTF-8 (mit/ohne BOM), sonst Windows-1252 (Obermenge von ISO-8859-1 für druckbare Zeichen, u. a. €), notfalls ISO-8859-1. Enthält die Datei Null-Bytes, ist es keine Textdatei → endgültiger Fehler statt Binärmüll im Markdown (EC-6).
- **Schnittstellen-Erweiterungen in PROJ-115 statt Umgehungen:** endgültiger Abschluss (Spec), Lebenszeichen (AK-33; ohne würde jede Übernahme nach 30 min pauschal zurückgesetzt), Übernahme nach Art (sonst müsste der Dienst Bilder/Mails übernehmen und sofort wieder zurückgeben, Endlosschleife), Freigeben mit Wartezeit (sonst würde eine fehlende Datei sekündlich neu vergeben). Alle sind optional; bestehende Aufrufer und Regeln bleiben unverändert. Das Lebenszeichen setzt den Übernahmezeitpunkt neu (kein Schema-Umbau nötig).
- **Kein Postgres, kein Redis, kein MQTT im Dienst:** Arbeit kommt nur aus dem Register (EC-11, AK-37).
- **Healthcheck mit Schonfrist:** Kurze Register-Neustarts (Deploy) machen den Dienst nicht sofort „unhealthy“. Im Container-Test läuft kein Register: Die erste Docker-Prüfung (nach 30 s) liegt innerhalb der Schonfrist von 60 s, der Rauchtest prüft den gemeldeten Grund („Register nicht erreichbar“).

## E) Abhängigkeiten
- Pakete: `fastapi`, `uvicorn`, `httpx`, `pymupdf`, `openpyxl`, `python-pptx`, `langdetect`; im Container `libreoffice-writer`, `libreoffice-calc`, `libreoffice-impress`, `tesseract-ocr` (+ `deu`, `eng`).
- Neue Umgebungsvariablen (Platzhalter in `.env.example` von `alice-text-extraction`): `REGISTRY_URL`, `EXTRACT_CONCURRENCY` (2), `EXTRACT_POLL_SECONDS` (10), `EXTRACT_HEARTBEAT_SECONDS` (60), `EXTRACT_OCR_PAGE_TIMEOUT_SECONDS` (120), `EXTRACT_FILE_TIMEOUT_SECONDS` (600), `EXTRACT_MAX_FILE_MB` (200), `EXTRACT_LANGUAGE_MIN_CHARS` (100), `EXTRACT_TEXT_MIN_CHARS` (10), `EXTRACT_TEXT_MIN_QUALITY` (0.6), `EXTRACT_OCR_LANGUAGES` (deu+eng), `EXTRACT_OCR_DPI` (300), `EXTRACT_NAS_ROOT` (/mnt/nas), `EXTRACT_MISSING_RETRY_SECONDS` (3600), `EXTRACT_NAS_RETRY_SECONDS` (60), `EXTRACT_REGISTRY_GRACE_SECONDS` (60), `EXTRACT_BATCH` (false).
- `alice-file-detection`: geänderter Standardwert von `DETECT_EXT_DOCUMENT` (nur Kommentar in `.env.example`).

## F) Test- und Deploy-Plan
| AK | Nachweis | Art |
|---|---|---|
| AK-1, AK-2, AK-4 | Worker gegen Register-Attrappe (übernehmen → schreiben → done); Register-Tests: Übernahme exklusiv; Commit „extract: …“/Sammel-Commit über die bestehenden Register-Tests + E2E | Unit + Integration (Test-DB, Temp-Repo) + E2E |
| AK-3 | Register-Test: Übernahme mit Art-Filter liefert keine Bilder/Mails; Worker fragt nur `document` an | Integration + Unit |
| AK-5–8, AK-16, EC-1, EC-2 | Erzeugte Test-PDFs (Textseiten, Bildseiten, leere Seiten, > 50.000 Zeichen); OCR-Attrappe zählt Aufrufe; Bereinigung | Unit |
| AK-9–12 | Leser-Tests mit erzeugten pptx/xlsx/HTML; echte Umwandlung aller Endungen mit LibreOffice im Container-Rauchtest | Unit + Container |
| AK-13, AK-15, EC-6 | csv/txt/md in UTF-8 und ISO-8859-1, Binärdatei mit Endung .txt | Unit |
| AK-14 | Datei-Erkennung registriert `vortrag.pptx` mit Standardliste | Unit/Integration (alice-file-detection) |
| AK-17–20 | Frontmatter-Felder, Spracherkennung de/en/kurz, leeres Ergebnis | Unit + E2E |
| AK-21–27 | Passwort-PDF, abgeschnittenes PDF, kaputtes DOCX, Zeitüberschreitung (Attrappe), NAS weg/Datei weg (Temp-Ordner), Größe; Register-Tests für permanent/Retry | Unit + Integration |
| AK-28–31 | `manual`-Schutz, Hand-Änderung, Zurücksetzen, gleicher Inhalt → kein Commit: Register-Logik (PROJ-115-Tests) + E2E mit echtem Register | Integration + E2E |
| AK-32 | 10 fällige Quellen, Parallelität 2: Attrappe misst gleichzeitige Übernahmen | Unit |
| AK-33 | Lebenszeichen hält die Stufe `running` trotz kurzer „hängend“-Zeit (Register-Test); Worker sendet Lebenszeichen während langer OCR | Integration + Unit |
| AK-34 | Abbruch vor dem Schreiben: kein Schreibaufruf; Register setzt zurück (PROJ-115) | Unit |
| AK-35 | Register-Attrappe nicht erreichbar → Pause, Health „unhealthy“ mit Grund, danach weiter | Unit |
| AK-36 | keine nginx-Route (Konfiguration geprüft), Port nur im Docker-Netz | Prüfung |
| AK-37 | kein MQTT/Redis im Code und in den Abhängigkeiten, alte Container unverändert (git diff) | Prüfung |
| AK-38 | Live auf dem NAS | nur nach Deploy durch den Menschen |

Nicht ohne Produktivsysteme testbar: echtes NAS (Ausfall der Freigabe) → Attrappe: Temp-Ordner, der entfernt/geleert wird; echte Scans → erzeugte Bild-PDFs; Laufzeitverhalten neben Chat/Sprache → nur AK-38.

Deploy-Schritte für den Menschen:
1. `alice-source-registry` neu bauen (Schnittstellen-Erweiterung, keine Migration).
2. `.env` für `alice-text-extraction` aus `.env.example` anlegen; Staging mit `scripts/stage.sh alice-text-extraction <PR>` (Achtung: arbeitet echte Quellen ab).
3. Nach dem Merge: `sync-compose.sh`, `make rebuild s=automations/alice-source-registry`, `make rebuild s=automations/alice-file-detection`, `make up s=automations/alice-text-extraction`.

## Decision Log
| Entscheidung | Alternative | Abwägung |
|---|---|---|
| Ein neuer Dienst für alle Formate | Alte Extraktoren erweitern / vier neue Container | Alte Container bleiben unberührt (Spec); PDF mit OCR je Seite braucht Textebene und OCR im selben Ablauf |
| PyMuPDF | pdfplumber/pypdf + pdf2image/poppler | Ein Paket für Text, Passwort-/Fehlererkennung und Rendern einzelner Seiten |
| LibreOffice → HTML/xlsx/pptx → kleine Leser | je Format eine eigene Bibliothek (python-docx, xlrd, odfpy …) | Ein Umwandler deckt alle alten, neuen, Vorlagen- und Makro-Varianten gleich ab |
| `langdetect` | lingua, fastText-Modell | Klein, ohne Modelldatei, reicht für de/en; unsichere Fälle bleiben leer |
| Lebenszeichen ans Register | längere „hängend“-Zeit im Register | Lange Scans gelingen, abgestürzte Worker werden trotzdem schnell erkannt |
| Übernahme mit Art-Filter | übernehmen und sofort zurückgeben | Keine Endlosschleife, Bilder/Mails werden nicht angefasst |
| Freigeben mit Wartezeit bei fehlender Datei | sofort freigeben | Keine Dauerschleife bis zum nächsten Nachtlauf der Datei-Erkennung |
| Sammel-Commits per Schalter | automatische Erkennung eines Massenlaufs | PROJ-120 bestimmt den Auslöser; Mechanismus ist schon da |

## Umsetzung (Bau, 2026-11-22)
- Gebaut wie oben beschrieben: Dienst `docker/compose/automations/alice-text-extraction/` (Port 8014, keine nginx-Route, Eintrag im `Makefile`), Register-Erweiterungen in `alice-source-registry` (`fail` mit `permanent`, `heartbeat`, `claim` mit `kinds`, `release` mit `delay_seconds`), erweiterte Endungsliste in `alice-file-detection`. Keine Schema-Änderung, keine Migration.
- `extraction` im Frontmatter ist ein Objekt `{method, ocr_pages, empty}`; bei Office-, csv- und Textdateien ist `method` immer `text` und `ocr_pages` leer.
- Seitenmarken nur bei PDFs mit mehr als einer Seite; Folien (`## Folie <n>`) und Blätter (`## Blatt <Name>`) bekommen immer eine Überschrift, csv/txt/md und Textdokumente nie. Notizen stehen unter `### Notizen`.
- Eine PDF-Seite ohne Bilder und ohne Vektorgrafik geht nie an die OCR (dort könnte die OCR nur lesen, was die Textebene schon hat); kurze lesbare Texte wie Seitenzahlen bleiben so erhalten, leere Seiten erzeugen keine OCR-Aufrufe. `ocr_pages` nennt die Seiten, deren Text aus der OCR stammt.
- Die Spracherkennung zählt Buchstaben (Mindestanzahl `EXTRACT_LANGUAGE_MIN_CHARS`, Standard 100) und verlangt eine Wahrscheinlichkeit von mindestens 0,90.
- Der Fall „Freigabe fehlt“ pausiert neue Arbeit für `EXTRACT_NAS_RETRY_SECONDS` und prüft dann erneut (statt eines dauerhaften Überwachungsprozesses).
- Test: Format-Leser und Arbeitsschleife mit Attrappen (OCR, LibreOffice, Register), End-to-End-Tests mit dem echten Register-Code gegen die Wegwerf-Datenbank und ein temporäres Git-Repo, Container-Rauchtest mit echtem LibreOffice und Tesseract (alle 21 Office-Endungen, Makro-Dokument, kaputtes DOCX, gemischtes PDF).
- Abweichungen von der Spec: keine.

## Nachbesserung nach Abnahme Runde 1 (2026-11-22)
- **B-1 Zombies durch LibreOffice:** LibreOffice startet bei zip-basierten Formaten `gpg`, `gpgsm` und `gpgconf`. Diese Prozesse landeten bei PID 1 (`uvicorn`), das sie nie abräumte, ebenso `soffice.bin` nach einer Zeitüberschreitung. Nach etwa 200 DOCX war das Prozesslimit erreicht. Abhilfe: `tini` ist jetzt Init-Prozess im Image von `alice-text-extraction` (`ENTRYPOINT ["/usr/bin/tini", "--"]`). Das gilt damit für Compose, `stage.sh` und die Tests gleichermaßen, ohne Änderung an `compose.yml`.
- **B-2 git-Zombies im Register:** Auch `alice-source-registry` hat jetzt `tini` als PID 1. Außerdem ruft das Register git mit `gc.autoDetach=false` und `maintenance.autoDetach=false` auf: Die automatische Wartung läuft dann im Aufruf selbst und nicht als abgekoppelter Hintergrundprozess.
- Container-Rauchtests beider Dienste prüfen am Ende, dass PID 1 `tini` ist und keine Zombies übrig sind (`tests/no_zombies.py`). Der Selbsttest der Extraktion enthält zusätzlich eine erzwungene Zeitüberschreitung bei der Umwandlung.

## Änderungswunsch aus dem Staging: Office-Gruppe aus dem Inhalt (2026-11-23)
- **Befund:** `terrassenberechnung.odt` ist inhaltlich eine Tabelle (ODF-`mimetype` Spreadsheet). Die Gruppe wurde nur aus der Endung bestimmt, also Writer-Export nach HTML; LibreOffice öffnet die Datei als Calc-Dokument und kann sie mit diesem Filter nicht schreiben → `failed_permanent`.
- **Umsetzung:** `content_group()` in `app/formats/office.py` liest die Gruppe (Text / Tabelle / Präsentation) aus dem Inhalt, ohne neue Abhängigkeit:
  - OpenDocument: Eintrag `mimetype` (text/spreadsheet/presentation, jeweils auch `-template`)
  - OOXML: `Override` in `[Content_Types].xml` für `/word/document.xml`, `/xl/workbook.xml` bzw. `/ppt/presentation.xml`
  - Altformate (OLE): Ein kleiner Leser für das Verzeichnis der Compound-Datei (FAT- und DIFAT-Kette) sucht `WordDocument`, `Workbook`/`Book` bzw. `PowerPoint Document` nur unter den direkten Einträgen der Wurzel. So zählen eingebettete Objekte (z. B. eine Excel-Tabelle in `ObjectPool` eines Word-Dokuments) nicht.
- Weicht die erkannte Gruppe von der Endung ab, gilt der Inhalt, und es gibt eine Warnung im Log mit Quell-ID, Endung und erkannter Gruppe, aber ohne NAS-Pfad. Die Quell-ID kommt über eine `ContextVar`, die der Worker vor dem Wechsel in den Arbeits-Thread setzt.
- Ist kein Merkmal lesbar (fehlt, kaputt, unbekannt), bleibt die Gruppe aus der Endung. `precheck()` ist unverändert und läuft vorher. Eine ZIP-Datei mit Endung `.doc` wird also weiterhin als „keine gültige .doc-Datei“ abgelehnt.

## Deployment

**Datum:** 2026-11-23, von `dev` (Phase 4, PR #8).

**Schritte:**
1. Staging (`scripts/stage.sh alice-text-extraction 8`) vor dem Merge, mit dem Register aus PR #8: Das Produktions-Register wurde dafür vorab mit dem PR-Stand neu gebaut (die Schnittstellen-Erweiterungen sind abwärtskompatibel). Workaround wie bei PROJ-116: `extends: ../nas-volumes.yml` findet im Staging-Verzeichnis nichts; Link `~/alice-staging/nas-volumes.yml` → `/srv/compose/automations/nas-volumes.yml` (bleibt für künftige Stagings liegen).
2. `.env` für `alice-text-extraction` (durch den Nutzer). Stolperstein: `.env`-Dateien liegen lokal unter `docker/compose/…` und werden mitsynchronisiert (`sync-compose.sh` mit `--delete`). Eine nur auf dem Server angelegte `.env` löscht der nächste Sync; die `.env` muss lokal angelegt werden.
3. Compose-Sync, Rebuild `alice-source-registry` und `alice-file-detection`, Start `alice-text-extraction`; alle drei `healthy`. Staging-Container entfernt.
4. Hinweis: `make up s=…` ignoriert `s=` und startet alle Stacks (`up` hat keinen Stack-Filter). Für einen einzelnen neuen Dienst `make rebuild s=automations/<dienst>` verwenden.

**Live-Test (AK-38, im Staging auf Produktionsdaten):**
- Über 530 Dokumente ohne Fehlversuch: Text-PDFs mit `## Seite <n>` und `extraction.method: text`, gescannte Dokumente mit `ocr` und gemischte mit `mixed`; je Quelle ein Commit `extract: <id> <title>`; `language: de` gesetzt.
- AK-35 live: Kompletter NAS-Ausfall (Quelle der Wahrheit liegt auf dem NAS, Register `503 repo_unavailable` bzw. ReadTimeout) → Arbeit ohne Fehlversuch zurückgegeben, Pause, danach selbstständig weiter; kein halber Commit.
- AK-25 live: Original einer Quelle fehlt bei erreichbarer Freigabe → zurückgegeben ohne Fehlversuch.
- AK-27 live: „erneut versuchen“ für `terrassenberechnung.odt` (Tabelle mit Endung `.odt`) nach dem Änderungswunsch → `done` mit `## Blatt Tabelle1`.
- AK-24 (eine einzelne Freigabe fehlt, Quelle der Wahrheit erreichbar) nicht live geprüft, nur im Factory-Test mit Testordner.
- Nach dem Deploy war keine `extract`-Arbeit mehr fällig (das Staging hatte den Bestand abgearbeitet). Neue Office-Endungen (pptx, rtf, csv …) kommen mit den nächsten Läufen der Datei-Erkennung.

## Nachtrag Fehlerbehebung #34: Office-Dateien mit eingebetteten Bildern (2026-12-02)

**Ursache:** LibreOffice schreibt beim HTML-Export eingebettete Bilder als eigene Dateien neben die HTML-Datei. `libreoffice_convert` nahm die erste Datei des Ausgabeordners; war das ein Bild, wurde dessen Binärinhalt als „Text“ gelesen.

**Änderungen** (Entscheidung des Menschen im Issue: Option A, OCR für Office ohne Text; der Spec-Absatz „kein OCR“ für Office wird per `/refine` nachgezogen, die Spec bleibt unverändert):
- Die Umwandlung wählt gezielt die Ergebnisdatei mit der erwarteten Endung (nicht mehr „die erste“).
- **Binärschutz für alle Formate** (`looks_binary` in `app/text.py`): überwiegend nicht druckbare Zeichen oder Binärsignaturen (`IHDR`, `JFIF`, `Exif` …) → Abschnitt wird wie „kein Text“ behandelt (`extraction.empty: true`, PROJ-118 überspringt das LLM).
- Textdokument ohne Text, aber mit Bildern → OCR der eingebetteten Bilder (`extraction.method: ocr`, `ocr_pages` = Bildnummern). Hat das Dokument Text, erscheint nur der Text (keine OCR).
- **Bestand:** `alice-source-registry` prüft beim Start (`reextract_binary_sources`) die Quell-Markdowns extrahierter Dokumente; bei Binärinhalt (und `content` nicht in `manual`) werden `extract` und alle späteren Stufen auf `pending` gesetzt. Danach laufen sie neu (PROJ-115-Mechanik). Ohne Treffer passiert nichts.

### Deployment Fehlerbehebung #34 (2026-12-02)

- Compose-Sync (rsync-Code 23 nur wegen eines Zeitstempels auf `mqtt/config`, ohne Bezug), Rebuild und Health von `alice-text-extraction` und `alice-source-registry`: ok.
- Registry-Start 13:00:28: „PROJ-117: 29 source(s) with binary content set back to extract“ (die 28 aus dem Issue plus eine weitere). Alle 29 wurden danach neu extrahiert (`extract` done); die Folgestufen laufen nach PROJ-115 neu, zum Prüfzeitpunkt waren 20 davon noch in `classify` offen.
- Live-Prüfung der Quell-Markdowns unter `documents/`: kein Zeichen unter 0x20, `language: bn` kommt nicht mehr vor, Inhalt ist echter Text (Stichproben `54iy5q0hxskl` Tabelle, `6zu7yrzff9di` Brief). Einziger Treffer auf `JFIF` ist Fließtext („Bilddatei (JFIF)“), keine Binärdaten.
- Offen: Titel und Zusammenfassungen der betroffenen Quellen (z. B. „Unlesbares PNG-Bild“) bleiben bis zum Ende der Neuklassifizierung alt. Die OCR rein bildhafter Office-Dokumente wurde nicht an echten Dateien geprüft.
- Nachprüfung der 29 Quellen (13:06–13:10 UTC): Sprache bei allen plausibel (27 × `de`, 2 × `en`: englische Mustervorlage einer Visitenkarte, Preisliste mit lateinischen Pflanzennamen), kein `bn` mehr. OCR eingebetteter Bilder funktioniert live (`go83fsbuwyhy` Zuschnittplan, `tpral8zbw6y6` Visitenkarte, `method: ocr`). 28 von 29 neu klassifiziert mit sinnvollen Titeln (z. B. „Unlesbares PNG-Bild“ → „Chorrepertoire … Oktober 2024“, „Unlesbares PNG-Dokument“ → „Kalender 2022 …“); `go83fsbuwyhy` („Unlesbares Dokument“) stand noch in der Warteschlange.
- **Fehlalarm des Binärschutzes:** Die 29. Quelle `9acspjld9p6v` ist eine PDF mit Notenschrift. `looks_binary` zählt Zeichen aus dem Unicode-Privatbereich (`Co`) als nicht druckbar (> 30 %), deshalb jetzt `empty: true`, obwohl vorher echter Text (Titel, Stimmen) zwischen den Notenzeichen stand. Folge-Issue #41.

### Fehlerbehebung #41 (Privatbereich-Zeichen, Noten-PDF)

- Zeichen des Unicode-Privatbereichs (`Co`: Notenschrift, Wingdings-Aufzählungszeichen) zählen in `looks_binary` nicht mehr mit (weder als nicht druckbar noch in der Gesamtzahl); in `alice-text-extraction/app/text.py` und der gespiegelten `alice-source-registry/app/text_check.py`.
- Sie werden aus dem Inhaltsteil entfernt: `strip_control` (damit `tidy`, Tabellenzellen, Office, Text) und zusätzlich im Extraktor je Abschnitt vor der Binärprüfung. Der übrige Text bleibt; Signaturen wie `JFIF` zählen weiterhin nur zusammen mit nicht druckbaren Zeichen.
- Bestand: kein Automatismus; `9acspjld9p6v` per Neuaufbau ab `extract` neu extrahieren (AK-44, Live-Test durch den Menschen).

### Deployment Fehlerbehebung #41 (2026-12-02)

- Compose-Sync (rsync-Code 23 wieder nur wegen `mqtt/config`), Rebuild und Health von `alice-text-extraction` und `alice-source-registry`: ok, keine Fehler im Log. Beim Start der Registry keine Quelle mit Binärinhalt gefunden (kein „PROJ-117: …“-Eintrag).
- AK-44 live: `9acspjld9p6v` über `POST /sources/9acspjld9p6v/stages/extract/retry` neu extrahiert (für eine einzelne Quelle statt Neuaufbau). Ergebnis: `empty: false`, `method: text`; Inhaltsteil mit Titel (chinesisch und deutsch), Komponist, Stimmen (Bariton, Klavier) und Liedtext in Pinyin; 0 Zeichen aus dem Privatbereich, 0 Steuerzeichen. Danach automatisch neu klassifiziert.
- Bestand: keine Quell-Markdown unter `documents/` enthält Steuerzeichen (Binärdaten), keine `language: bn`. Die 28 Office-Quellen aus #34 bleiben sauber.
- Beobachtung (kein Fehler dieses Fixes): Die Noten-PDF bekommt `language: vi`, weil der Liedtext als Pinyin mit Tonzeichen vorliegt.

### Abschluss (2026-12-04)

- Neuklassifizierung (PROJ-118) abgeschlossen: Die Quellen aus #34 tragen jetzt sinnvolle Titel, auch `go83fsbuwyhy` („Schnittplan Tischplatte und Gestell …“) und `9acspjld9p6v` („Notenblatt ‚In einem fernen Land‘ …“).
- Die Spec ist für OCR eingebetteter Bilder, Binärschutz und Unicode-Privatbereich überarbeitet (`48c2ad2`).
- Nicht live geprüft bleibt nur AK-24 (eine einzelne Freigabe fehlt bei erreichbarer Quelle der Wahrheit), abgedeckt im Factory-Test.
- Beobachtung ohne Bezug zu den Fehlerbehebungen: zwei Altdokumente von 2015 heißen nach der Klassifizierung „Unlesbares Dokument“ bzw. „Unlesbarer Text“ (`41ugji5pm9s8`, `o4j1g8x4h7m5`); vermutlich wirklich unlesbare Originale, bei Bedarf von Hand prüfen.

## Erweiterung 2026-12-27: gedrehte Scans und chinesische Dokumente (Issue #118)

**Was gebaut wurde** (alles in `alice-text-extraction`, die Spec bleibt unverändert):
- **Ausrichtung und Schrift je OCR-Seite** (`app/ocr.py`): Vor jeder OCR läuft Tesseract OSD (`--psm 0`) auf der gerenderten Seite. Bei sicherem Ergebnis (Orientierungs-Sicherheit ≥ `EXTRACT_OSD_MIN_ORIENTATION_CONFIDENCE`, Standard 2.0) wird das Bild mit Pillow aufrecht gedreht; das Original wird nie verändert. Ist die Schrift „Han“ (Sicherheit ≥ `EXTRACT_OSD_MIN_SCRIPT_CONFIDENCE`, Standard 0.5, an einer echten chinesischen Seite mit deutschem Briefkopf gemessen), liest die OCR mit `EXTRACT_OCR_LANGUAGES_ZH` (`chi_sim+deu+eng`), sonst wie bisher mit `deu+eng`. Unsicher, Fehler oder Zeitüberschreitung der Erkennung → ungedreht, Standardsprachen, kein Fehler (AK-47). Die Erkennung zählt zur Zeitgrenze je Seite (sie bekommt höchstens ein Viertel). Da PDF-Seiten so gerendert werden, wie sie angezeigt werden, wird eine gesetzte PDF-Drehung nicht doppelt angewendet (EC-20). Eine Ausrichtung je Seite, keine Aufteilung (EC-17).
- Eingebettete Bilder in Textdokumenten laufen durch dieselbe OCR-Funktion und bekommen damit Ausrichtung und Schrift (AK-48).
- **Textebene** (`app/text.py`): Buchstaben aller Schriften gelten als lesbar (bisher nur lateinische). Chinesische/kyrillische Textebenen werden übernommen (AK-51); Symbole, Ersatz- und Privatbereichszeichen gehen weiter an die OCR (AK-52). Die OCR-Bereinigung entfernt chinesische Zeichen nicht und löscht die von Tesseract eingefügten Leerzeichen zwischen chinesischen Zeichen. `language` wird für `zh-cn`/`zh-tw` zu `zh`.
- **Einmaliges Neulesen** (`app/reread.py`): Nach dem Start läuft im Hintergrund eine Aufgabe, die seitenweise (`EXTRACT_REREAD_PAGE`) alle Dokumente mit `extract` = `done` (gelöschte und `failed_permanent` sind damit ausgeschlossen) liest, `extraction.method` ∈ {`ocr`,`mixed`} und `content` ∉ `manual` prüft und nur deren `extract` über `POST /rebuild/release` als markierte Hintergrundarbeit zurücksetzt. Die Registry gibt sie nach neuen Dokumenten aus; der Worker schreibt markierte Arbeit mit Sammel-Commits. Ein Marker mit Cursor in `alice.text_extraction_state` (neue Tabelle, `sql/init-schema.sql` und Migration `2026-12-27_PROJ-117_text_extraction_state.sql`) verhindert eine Wiederholung und macht den Lauf nach Neustart fortsetzbar. Ohne `POSTGRES_DSN` läuft das Neulesen nicht (Warnung im Log).
- **Gleicher Inhalt (AK-54)**: Das Schreiben über die Registry löst bei gleichem Inhalt keinen Commit und keinen Reset der Folgestufen aus (bestehende Mechanik, AK-31); es wurde nichts Neues dafür gebaut.
- Image: `tesseract-ocr-osd`, `tesseract-ocr-chi-sim`; Python: `pillow`, `asyncpg`.

**Annahmen:** Pillow rotiert das gerenderte PNG (kein zusätzliches Programm); traditionelles Chinesisch wird mit `chi_sim` gelesen (EC-18). Für das Neulesen nutzt der Dienst eine eigene feste Lauf-Kennung (900000117), wie das Neuklassifizieren in `alice-mail-import`.

**Deploy:** Migration anwenden, `.env` von `alice-text-extraction` um `POSTGRES_DSN` ergänzen, Container neu bauen.

## Erweiterung 2026-12-28: Vergleich beider Lagen, zweites Neulesen (Issue #121)

**Was gebaut wurde** (nur `alice-text-extraction`, Spec unverändert):
- **Vergleich beider Lagen** (`app/ocr.py`): Die OSD-Erkennung liefert nur noch einen *Vorschlag*. Ohne Vorschlag oder bei unsicherem Ergebnis bleibt es bei genau einer OCR (AK-61). Bei einem Vorschlag (90/180/270, auch bei sehr hoher Sicherheit) wird zuerst die ungedrehte Lage gelesen, danach die vorgeschlagene. Nur eine der beiden Texte wird zurückgegeben (AK-59).
- **Lesbarkeit** (`readable_score`): zählt Buchstaben in wortähnlichen Wörtern (3–24 Buchstaben, mindestens ein Vokal, keine Folge von fünf Konsonanten) plus chinesische Zeichen in zusammenhängenden Folgen (mindestens 2). Die reine Zeichenmenge zählt nicht (AK-60). Ohne Wörterbuch, damit es ohne weitere Pakete und für alle lateinischen Sprachen funktioniert.
- **Entscheidung:** Der gedrehte Text gewinnt nur, wenn sein Wert mindestens `EXTRACT_OCR_ROTATION_MIN_DIFF` (Standard 15) höher ist und mehr als das `EXTRACT_OCR_ROTATION_MIN_RATIO`-Fache (Standard 1.5) des ungedrehten beträgt. Gleichstand, kleiner Unterschied oder zweimal kein lesbarer Text → ungedreht (AK-57, AK-58, AK-59).
- **Zeit und Fehler:** Erkennung, erste und zweite Lesung teilen sich die Zeitgrenze je Seite. Schlägt die zweite Lesung fehl oder ist keine Zeit mehr, gilt der ungedrehte Text ohne Fehler (AK-62). Schlägt die erste Lesung fehl, bleibt es wie bisher ein vorübergehender Fehler.
- **Zweites Neulesen** (`app/reread.py`): neuer Marker `reread_ocr_orientation_compare` (gleiche Tabelle, kein Schema-Update nötig). Der Marker des ersten Neulesens zählt nicht; ein noch offenes erstes Neulesen wird als abgelöst abgeschlossen, damit nicht doppelt zurückgesetzt wird. Regeln wie bisher (AK-53, AK-54); ein weiterer Start wiederholt nichts (AK-63).

**Annahmen:** Schwelle 15 Zeichen und Faktor 1.5 sind Startwerte; sie sind konfigurierbar und am Live-Test (AK-64) nachzujustieren. Die Heuristik erkennt Zeichensalat, keine Rechtschreibung. Ein Wertepaar in `ocr.py` genügt, keine neuen Dienste.

**Deploy:** Container `alice-text-extraction` neu bauen; keine Migration. Beim Start läuft das zweite Neulesen im Hintergrund (etwa zwei Stunden). Danach AK-64 mit den sieben Dokumenten prüfen.

### Deployment Erweiterung Lagenvergleich (2026-12-28)

Von `dev` (PR #123), durch den Nutzer: Compose-Sync, Rebuild `alice-text-extraction`. Das zweite Neulesen hat 867 Quellen freigegeben; laut ETL-Status abgearbeitet.

**AK-64: nicht bestanden bei den Titeln (Nutzer, 2026-12-28).** `d3wwpkkafyol` und `a3owa9nk4wbr` sind Notenblätter und haben weiter falsche Titel. Auch bei anderen Notenblättern ist der OCR-Text unbrauchbar. Ursache ist nicht die Ausrichtung (`d3wwpkkafyol` ist aufrecht), sondern dass OCR Notenlinien nicht lesen kann. Gelöst wird das mit PROJ-181 (Notenblätter erkennen); PROJ-117 gilt mit dieser bekannten Lücke als abgeschlossen. Zu den übrigen fünf Dokumenten aus AK-64 liegt kein Ergebnis vor.

### Fehlerbehebung: `locate` bei Dokumenten dauerhaft wartend (2026-12-29)

- **Befund:** 29 Dokumente standen in der ETL-Übersicht dauerhaft auf `locate` = `pending`. `reextract_binary_sources` (Fehlerbehebung #34, Lauf vom 2026-12-02) setzte alle Stufen ab `extract` zurück, auch solche, die für die Art übersprungen sind (`skip_kinds`). `locate` wird nur für Bilder abgeholt.
- **Korrektur:** Die Abfrage lässt für die Art übersprungene Stufen auf `skipped` (Regel wie `_reset_after`); Test `test_binary_reset_keeps_stages_skipped_for_the_kind`.
- **Bestand:** `sql/migrations/2026-12-29_PROJ-117_locate_skipped.sql` setzt die 29 Einträge auf `skipped` (idempotent).

### Fehlerbehebung: übergroße PDF-Seiten („Overly large image“, 2026-12-30)

- **Befund:** Zwei Notenscans aus Mails (`crnnybxb8jr6`, `l1gu7aig9bpx`) scheiterten in `extract` mit `FzErrorLimit: code=5: Overly large image`. Die Scans (5100 × 7015 Pixel) sind im PDF mit 72 statt 600 dpi eingetragen, die Seite ist dadurch 180 × 247 cm groß; bei 300 dpi wären das rund 620 Megapixel.
- **Korrektur:** `app/formats/pdf.py` senkt die Auflösung je Seite so, dass das OCR-Bild höchstens etwa 40 Megapixel hat (`MAX_OCR_PIXELS`, etwas mehr als A2 bei 300 dpi). Seiten bis A2 werden unverändert mit `EXTRACT_OCR_DPI` gerendert, größere (z. B. A1- und A0-Pläne) mit weniger dpi. Originale bleiben unverändert. Test `test_pdf_oversized_page_rendered_smaller`.
- **Deploy 2026-12-30:** Container neu gebaut, `extract` für beide Quellen neu angestoßen; beide extrahiert und als Notenblatt erkannt.

### Fehlerbehebung: Office-Dateien mit Endung der anderen Formatfamilie (2026-12-30)

- **Befund:** Zwei intakte OpenDocument-Texte mit der Endung `.doc` (`6whzjydfdrtd`, `uxfnnjwup5xr`) wurden von `precheck()` als „beschädigt oder keine gültige .doc-Datei“ endgültig abgelehnt.
- **Korrektur:** `precheck()` in `app/formats/office.py` prüft nach dem Inhalt, wenn dieser ein lesbares Merkmal hat (`content_group`): ZIP-Formate mit alter Endung (`.doc`, `.xls`, `.ppt`, `.pps`) und alte OLE-Formate mit neuer Endung (z. B. `.docx`) werden angenommen (EC-6). Das ersetzt die Regel vom 2026-11-23, nach der eine ZIP-Datei mit Endung `.doc` abgelehnt wird. Ohne Merkmal, bei abgeschnittenen und bei passwortgeschützten Dateien bleibt der Fehler. Tests `test_precheck_accepts_wrong_family`, `test_precheck_wrong_family_still_rejects`.
- **Deploy 2026-12-30:** Container neu gebaut, `extract` für beide Quellen neu angestoßen.
