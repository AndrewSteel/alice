# Architektur: PROJ-126 Vorschaubilder aus dem neuen ETL (#25)

**Spec:** [spec.md](spec.md) · **Stand:** 2026-11-30

## A) Betroffene Bausteine
```
alice-thumbnails (neuer Container, Python/FastAPI, Port 8021, nur Docker-Netz, keine nginx-Route)
+-- Arbeitsschleife Stufe `thumbnail` (kinds document, image, email), höchstens N Quellen gleichzeitig (Standard 2)
|   +-- Reihenfolge je Runde: neue Quellen (registriert nach dem ersten Start) → Bestand
|   +-- Original lesen (Dokument, Bild; erster lesbarer Fundort) bzw. Mail-Markdown über das Register (Mail)
|   +-- Darstellung in einem eigenen Kindprozess mit Zeitlimit (Standard 120 s, ganze Prozessgruppe wird beendet)
|   |   +-- pdf: erste Seite (PyMuPDF)
|   |   +-- Office/OpenDocument/Präsentation/rtf: LibreOffice → PDF → erste Seite/Folie (frisches Profil, Makros aus)
|   |   +-- txt/md/csv: Textvorschau (Anfang des Textes, UTF-8 bzw. Windows-1252/ISO-8859-1)
|   |   +-- Bilder inkl. HEIC: EXIF-Drehung, mittig quadratisch, Alphakanal/CMYK → RGB auf Weiß
|   |   +-- Mail: Karte aus Betreff (`title`) und Anfang des Mailtexts aus der Mail-Markdown
|   +-- 400×400 JPEG, atomar abgelegt als /srv/warm/thumbnails/<id>.jpg (temporäre Datei + rename)
+-- GET /health, GET /status, GET /files (Dateinamen für den Abgleich)

alice-source-registry (PROJ-115, kleine Erweiterung)
+-- Stufen-Rücksetzung nach Feldern (`resets_on_fields`) optional nur für bestimmte Arten (`reset_kinds`)

alice-etl-rebuild (PROJ-120, Ergänzung)
+-- neue Abgleich-Ebene 8 „Quelle ↔ Vorschaubild“ (Dateiliste über GET /files von alice-thumbnails)

PostgreSQL (Migration 2026-11-30_PROJ-126_thumbnails.sql, Abschnitt 23 in init-schema.sql)
+-- pipeline_stages.reset_kinds; Stufe `thumbnail`: resets_on_fields {title,content}, reset_kinds {email}
+-- alice.thumbnail_state: Zeitpunkt des ersten Starts (Grenze Bestand/neu)

n8n: alice-dms-thumbnailer und alice-dms-thumbnailer-backfill als inaktiv markiert
alice-dms-thumbnailer (Container), nginx, alice-dms-lifecycle, alice-mail-reconcile, Frontend: unverändert
```

**Ein neuer Dienst** statt Erweiterung von `alice-text-extraction` oder `alice-image-processing`: Die Stufe braucht LibreOffice (wie die Text-Extraktion) und Pillow/HEIF (wie die Bildverarbeitung) zugleich, hat eine eigene Parallelität und ein eigenes Zeitlimit und schreibt als einziger ETL-Dienst in einen Ablageordner. Der alte Container `alice-dms-thumbnailer` bleibt unberührt (Spec), seine Darstellungslogik (Zuschnitt oben/mittig, LibreOffice → PDF → erste Seite, Textvorschau) wird übernommen und erweitert.

## B) Datenmodell
- **Ablage:** eine Datei je Quelle, `<id>.jpg` (12 Zeichen `[a-z0-9]`), 400×400 JPEG (Qualität 85) in `THUMBNAIL_DIR` (Server: `/srv/warm/thumbnails`). Temporäre Dateien beginnen mit `.` und enden auf `.tmp`; sie zählen nie als Vorschaubild.
- **Register:** Zustand, Versuche, Fehler und Backoff der Stufe `thumbnail` wie bei allen Stufen (PROJ-115). Ursachen endgültiger Fehler verständlich, ohne NAS-Pfad („PDF ist passwortgeschützt“, „Format nicht unterstützt (.xyz)“).
- **`alice.pipeline_stages.reset_kinds TEXT[]`** (neu, Standard leer = alle Arten): Arten, für die `resets_on_fields` gilt. `thumbnail` bekommt `resets_on_fields = {title, content}` und `reset_kinds = {email}`: Ändern sich Betreff oder Inhaltsteil einer Mail (Hand-Korrektur oder Pipeline), geht `thumbnail` auf `pending` (AK-25). Bei Dokumenten und Bildern ändert die Extraktion/Klassifizierung `title` und Inhalt laufend; dort löst das nichts aus (Spec: das Bild entsteht einmal). Andere Frontmatter-Felder (Kategorie) lösen nichts aus (AK-26). `resets_on_content_change` bleibt `false`.
- **`alice.thumbnail_state (id = 1, first_start)`**: einmal beim ersten Start gesetzt. Bestand = Quellen mit `sources.created_at < first_start`, neu = danach registrierte (Muster aus PROJ-125).
- Keine neue Tabelle für den Abgleich: Ebene 8 nutzt `reconcile_results`/`reconcile_gaps` (Ebene 1–9 erlaubt).

## C) Abläufe

### Stufe `thumbnail`
1. **Arbeit holen:** Ist ein Platz frei, `claim` mit `kinds = [document, image, email]`, zuerst `registered_since = first_start` (neu), dann `registered_before = first_start` (Bestand, AK-22). Audio/Video bekommt der Dienst nie (deren Stufe steht laut PROJ-115 auf `skipped`, AK-2), gelöschte Quellen ebenfalls nicht (AK-3). Die exklusive Übernahme macht das Register (AK-4). Neuaufbau-Arbeit (PROJ-120) kommt über dieselben Aufrufe, nach der normalen Arbeit.
2. **Ablage prüfen:** Ist der Ablageordner nicht beschreibbar oder voll (Probe-Datei schreiben scheitert) → Arbeit ohne Fehlversuch zurück, neue Arbeit pausiert kurz, `/health` „unhealthy“ (EC-10).
3. **Eingabe besorgen:**
   - **Dokument/Bild:** Fundorte aus dem Register, der erste lesbare wird verwendet (EC-8). Freigabe fehlt → zurück ohne Fehlversuch, Pause; nur die Datei fehlt → zurück mit Wartezeit (1 h), die Datei-Erkennung entscheidet über das Löschen (AK-18, wie PROJ-117). Mail-Anhänge haben ihren Fundort im Mail-Archiv und laufen genauso (AK-13).
   - **Mail:** `GET /sources/<id>/document` des Registers: `title` und Inhaltsteil (AK-11). Kein Weaviate, kein IMAP. Register/Repo weg oder Markdown gesperrt → zurück ohne Fehlversuch.
4. **Weg bestimmen:** Art und Endung des gefundenen Fundorts → Darstellungsweg. Endung ohne Weg (z. B. nach Erweiterung der Endungsliste) → sofort `failed_permanent` „Format nicht unterstützt (.xyz)“ (AK-14).
5. **Darstellen im Kindprozess** (`python -m app.render`), neue Prozessgruppe, Zeitlimit je Quelle (`THUMBNAIL_TIMEOUT_SECONDS`). Bei Überschreitung wird die ganze Gruppe (inkl. LibreOffice) beendet → vorübergehender Fehler (AK-16, EC-12). Absturz/Speichermangel des Kindprozesses → vorübergehender Fehler; der Dienst selbst bleibt stehen (EC-2). Das Ergebnis schreibt der Kindprozess in ein eigenes Arbeitsverzeichnis unter `/tmp`.
6. **Ablegen** (AK-19, AK-28): Bild in `.<id>.<zufall>.tmp` im Ablageordner schreiben, `fsync`, `os.replace` nach `<id>.jpg`. Ein vorhandenes Bild wird so in einem Schritt ersetzt; nach einem Abbruch liegt höchstens eine temporäre Datei herum, die beim nächsten Start (älter als das doppelte Zeitlimit) entfernt wird.
7. **Abschluss:** `done` mit Claim-Token. Hat das Register die Stufe inzwischen zurückgesetzt (z. B. Hand-Korrektur der Mail während der Darstellung, EC-9), lehnt es `done` ab, die Stufe bleibt `pending` und die Karte wird mit dem neuen Stand neu erzeugt.
8. **Fehler:**
   - Endgültig (sofort `failed_permanent`, AK-15): Format nicht unterstützt, Passwortschutz, strukturell kaputte Datei, Binärinhalt mit Textendung (EC-7).
   - Vorübergehend (Backoff aus PROJ-115, nach 5 Versuchen `failed_permanent`, AK-16/17): Zeitüberschreitung, Absturz von LibreOffice/Kindprozess, Speichermangel, Unerwartetes.
   - Kein Platzhalter: Bei Fehlern wird nichts abgelegt.
9. **Lebenszeichen** alle 60 s an das Register, solange eine Quelle in Arbeit ist; nach einem Neustart setzt das Register hängende `running`-Stufen zurück (EC-11).
10. **Register nicht erreichbar:** keine neue Arbeit, Warnung, nach der Schonfrist (60 s) `/health` „unhealthy“ mit Grund, danach geht es selbstständig weiter (AK-36).

### Darstellung
| Weg | Endungen | Darstellung |
|---|---|---|
| pdf | `pdf` | erste Seite mit PyMuPDF (Breite ~800 px), oben quadratisch zugeschnitten. Kein PDF-Kopf → „Datei ist kein PDF“, nicht öffenbar → „PDF ist beschädigt“, Passwort → „PDF ist passwortgeschützt“. Leere erste Seite wird gezeigt (EC-1). |
| office | `doc docx docm dot dotx dotm odt ott rtf xls xlsx xlsm xlt xltx xltm ods ots ppt pptx pptm pps ppsx ppsm pot potx potm odp otp` | Vorprüfung aus PROJ-117 (Passwort, kaputter Container) → LibreOffice `--convert-to pdf` mit frischem Profil (Makros deaktiviert, AK-7) → erste Seite bzw. Folie wie pdf (AK-8) |
| text | `txt md csv` | Anfang des Textes (`THUMBNAIL_TEXT_CHARS`, Standard 2000) in Monospace auf weißer Seite, umbrochen, oben zugeschnitten. UTF-8 (mit/ohne BOM), sonst Windows-1252, notfalls ISO-8859-1 (AK-9); Null-Bytes → „Datei ist keine Textdatei“ (EC-7); leer → leere Seite (EC-6) |
| image | `jpg jpeg png webp heic heif tif tiff gif bmp` | erstes Bild bzw. erste Seite (EC-4), JPEG per `draft()` schon beim Dekodieren verkleinert (EC-2), EXIF-Drehung, Alpha auf Weiß, CMYK/Palette → RGB (EC-3), mittig quadratisch (AK-10). Nicht dekodierbar → „Bild ist beschädigt oder kein unterstütztes Bildformat“ |
| mail | (Art `email`) | Karte 800×800: Betreff fett (bis 3 Zeilen), darunter der Anfang des Mailtexts (`THUMBNAIL_TEXT_CHARS`). Der Mailtext ist der Inhaltsteil ohne die Kopfzeilen (`**Von:**` … `**Datum:**`) und ohne den Abschnitt `## Anhänge`. Keine fest eingebauten Beschriftungen. Leerer Text bzw. „(ohne Betreff)“ → Karte mit dem, was da ist (EC-5); 100.000 Zeichen → nur der Anfang (AK-12) |

Alle Wege: Ergebnis wird quadratisch zugeschnitten (Dokument/Mail/Text oben, Bild mittig), auf 400×400 verkleinert (LANCZOS) und als RGB-JPEG gespeichert. Schriften: DejaVu (Umlaute, Sonderzeichen), im Image installiert.

### Abgleich-Ebene 8 „Quelle ↔ Vorschaubild“ (alice-etl-rebuild)
1. `GET /files` von `alice-thumbnails` liefert alle Dateinamen im Ablageordner (ohne temporäre Dateien). Nicht erreichbar → Hinweis, Ergebnis `incomplete` mit Grund, die anderen Ebenen gelten (wie die Mail-Ebenen). `THUMBNAIL_URL` leer → Ebene 8 abgeschaltet.
2. Quellen (aktiv oder `deleted`) mit `thumbnail = done` ohne `<id>.jpg` → Lücke `thumbnail_missing`, Reparatur `retry` der Stufe im Register (→ `pending`, Ereignis an der Quelle, AK-30). Gelöschte Quellen bekommen ihr Bild, sobald sie wieder auftauchen (die Stufe holt keine gelöschten Quellen).
3. Dateien, deren Name keiner Quelle im Register entspricht (oder kein `<id>.jpg` ist) → `thumbnail_orphan`, nur gemeldet, nicht gelöscht (AK-31). Bilder gelöschter Quellen sind nicht verwaist (AK-29).
4. `failed_permanent`, `skipped`, `pending`, `failed`, `running` werden nicht geprüft (AK-32).
5. Ergebnis wie die anderen Ebenen (`summary.levels["8"]`, Lückenliste mit `level = 8`), abrufbar über die PROJ-120-Schnittstelle und ohne Änderung in PROJ-122 sichtbar („Ebene 8“, AK-33). Reparaturen zählen zur Sicherung gegen Massenreparatur (5 %): Fehlt der ganze Ablageordner, wird nichts zurückgesetzt, sondern gemeldet; dann hilft ein Neuaufbau ab `thumbnail`.

### Ablösung (AK-34, AK-35)
`workflows/alice-dms-thumbnailer.json` und `…-backfill.json` bekommen `"active": false`. Deaktivierung in n8n macht der Mensch beim Deploy. Container, Compose, nginx-Route, `alice-dms-lifecycle`, `alice-mail-reconcile` bleiben unverändert.

## D) Technische Entscheidungen
- **Kindprozess je Quelle** statt Arbeits-Thread: Nur so lassen sich Zeitlimit (auch für PyMuPDF/Pillow, nicht nur LibreOffice), hängende LibreOffice-Prozesse und Speicherüberlauf sauber abfangen, ohne den Dienst zu gefährden. Kosten: ~0,3 s Python-Start je Quelle, unerheblich gegenüber LibreOffice.
- **PyMuPDF statt pdftoppm** (alter Thumbnailer): ein Paket für Rendern, Passwort- und Fehlererkennung, wie in PROJ-117.
- **LibreOffice direkt nach PDF** für alle Office-Varianten: ein Weg für Text, Tabelle und Präsentation; die erste PDF-Seite ist die erste Seite bzw. Folie. Profil und Makro-Einstellungen aus PROJ-117.
- **Vorrang über die Registrierzeit** wie PROJ-125 (Tabelle `thumbnail_state`), statt `pipeline_stage_served`: dieselbe Abwägung (erste Übernahme ≠ erster Start).
- **`reset_kinds` statt Sonderregel im Code:** Die Rücksetzung bleibt Register-Konfiguration (wie `resets_on_fields`), bestehende Stufen ändern sich nicht (leer = alle Arten).
- **Dateiliste über den Dienst** statt Mount in `alice-etl-rebuild`: der Abgleich bleibt ohne Dateisystemzugriff (wie bisher: Datei-Erkennung, Mail-Import liefern ihre Prüfungen selbst).
- **Ablage atomar per `os.replace`** im selben Ordner: nie eine halbe Datei unter `<id>.jpg`, auch nicht beim Ersetzen.
- **Kein Postgres-Zugriff außer der Bestandsgrenze**, kein Redis, kein MQTT, kein LLM/Gateway (AK-24).
- **Health:** „unhealthy“, wenn das Register länger als die Schonfrist nicht erreichbar ist, die Bestandsgrenze (PostgreSQL) nicht geladen werden kann (nach der Schonfrist) oder der Ablageordner fehlt/nicht beschreibbar ist (AK-36). Im Container-Test (ohne Bind-Mount) wird der leere Ablageordner aus dem Image verwendet.

## E) Abhängigkeiten
- Pakete: `fastapi`, `uvicorn`, `httpx`, `asyncpg`, `pymupdf`, `Pillow`, `pillow-heif`; im Image `libreoffice-writer-nogui`, `libreoffice-calc-nogui`, `libreoffice-impress-nogui`, `fonts-dejavu-core`, `fonts-liberation`, `tini`.
- Neue Umgebungsvariablen (Platzhalter in `.env.example` von `alice-thumbnails`): `REGISTRY_URL`, `POSTGRES_DSN`, `THUMBNAIL_DIR` (/srv/warm/thumbnails), `THUMBNAIL_CONCURRENCY` (2), `THUMBNAIL_TIMEOUT_SECONDS` (120), `THUMBNAIL_TEXT_CHARS` (2000), `THUMBNAIL_POLL_SECONDS` (10), `THUMBNAIL_HEARTBEAT_SECONDS` (60), `THUMBNAIL_NAS_ROOT` (/mnt/nas), `THUMBNAIL_MISSING_RETRY_SECONDS` (3600), `THUMBNAIL_NAS_RETRY_SECONDS` (60), `THUMBNAIL_REGISTRY_GRACE_SECONDS` (60).
- `alice-etl-rebuild`: `THUMBNAIL_URL` (http://alice-thumbnails:8021; leer = Ebene 8 aus).
- Compose: `alice-thumbnails` mit `nas-volumes.yml` (nur lesend), Bind-Mount `/srv/warm/thumbnails` (schreibend, Besitzer = NAS-Konto, UID:GID aus `user` in `nas-volumes.yml`; Beispielwert 1000:100), Netze `backend` (Register, Postgres, etl-rebuild).

## F) Test- und Deploy-Plan
| AK | Nachweis | Art |
|---|---|---|
| AK-1, AK-5, AK-13, AK-20, AK-25–29 | Dienst gegen echten Register-Code (Test-DB, Temp-Git-Repo), Temp-Ablageordner; Repo-Status/Commits vor und nach der Erzeugung; Hand-Korrektur Betreff/Inhalt/Kategorie; Fundort-Änderung; Neuaufbau-Rücksetzung; löschen/wieder auftauchen | E2E |
| AK-2, AK-3, AK-4 | Register-Test: claim mit `kinds` liefert kein Audio/Video und keine gelöschten Quellen; zwei Worker gleichzeitig → jede Quelle einmal | Integration |
| AK-6, AK-9, AK-10, AK-11, AK-12, EC-1–7 | Renderer mit erzeugten Testdateien (2-seitiges PDF rot/blau, Passwort-PDF, txt/md/csv in UTF-8 und ISO-8859-1, jpg/png/webp/heic/tif mit EXIF-Drehung, Alpha, CMYK, mehrseitiges TIFF, Mail-Karte) – Prüfung über Pixel-Farben bzw. Seitenverhältnis | Unit |
| AK-7, AK-8 | Container-Selbsttest mit echtem LibreOffice: alle Office-/OpenDocument-/Präsentations-Endungen aus erzeugten 2-seitigen Dokumenten (erste Seite rot, zweite blau), Makro-Dokument | Container |
| AK-14–19, AK-21, AK-22, EC-10 | Worker mit Register-Attrappe: unbekannte Endung, Fake-Renderer (langsam, Absturz), Zeitlimit, 5 Fehlversuche (echtes Register), NAS/Datei weg, Kindprozess mitten im Schreiben beendet, Parallelität 2 bei 10 Quellen, Reihenfolge neu/Bestand, Ablage nicht beschreibbar | Unit + E2E |
| AK-23 | Temp-Ordner mit alten Bildern: Inhalt, Zeitstempel unverändert | Unit |
| AK-24 | kein Gateway/LLM in Code und Konfiguration | Prüfung |
| AK-30–33 | Abgleich gegen Test-DB mit Attrappe von `/files`: fehlende Datei → Reparatur, verwaiste Datei → gemeldet, `failed_permanent`/`skipped` ohne Datei → nichts; Ergebnis über die Schnittstelle | Integration |
| AK-34, AK-35 | Workflow-Dateien `active: false`; git diff der übrigen Dateien leer | Prüfung |
| AK-36 | Health mit/ohne Register und Ablageordner | Unit + Container |
| AK-37, AK-38 | nur live nach dem Deploy | Mensch |

Deploy-Schritte (Mensch):
1. Migration `sql/migrations/2026-11-30_PROJ-126_thumbnails.sql` anwenden.
2. Ablageordner anlegen: `sudo mkdir -p /srv/warm/thumbnails && sudo chown <UID:GID> /srv/warm/thumbnails` mit `<UID:GID>` = `user` aus `docker/compose/automations/nas-volumes.yml` (nicht pauschal 1000:100).
3. `.env` für `alice-thumbnails` aus `.env.example` (lokal anlegen, wird mitsynchronisiert); in der `.env` von `alice-etl-rebuild` `THUMBNAIL_URL=http://alice-thumbnails:8021` ergänzen.
4. In n8n `alice-dms-thumbnailer` und `alice-dms-thumbnailer-backfill` deaktivieren.
5. Sync, `make rebuild s=automations/alice-source-registry`, `make rebuild s=automations/alice-etl-rebuild`, `make rebuild s=automations/alice-thumbnails`.

## Decision Log
| Entscheidung | Alternative | Abwägung |
|---|---|---|
| Neuer Dienst `alice-thumbnails` | Text-Extraktion oder Bildverarbeitung erweitern | braucht beide Bibliothekswelten, eigene Parallelität, einziger Dienst mit Schreibzugriff auf eine Ablage |
| Kindprozess je Quelle | Arbeits-Thread | Zeitlimit für alle Formate, keine hängenden Prozesse, Speicherüberlauf trifft nicht den Dienst |
| `reset_kinds` im Register | Rücksetzung im Dienst / bei Mails per `keep_stages` | Konfiguration statt Sonderfall, Dokumente behalten ihr Bild trotz Titel-/Inhaltsänderungen |
| Vorrang über Registrierzeit | eigene Prioritätsliste | gleiches Muster wie PROJ-125, eine Zahl statt einer ID-Liste |
| Dateiliste über `GET /files` | Mount der Ablage in `alice-etl-rebuild` | Abgleich ohne Dateisystem, Prüfung beim Eigentümer der Ablage |

## Umsetzung (Bau, 2026-11-30)
- Gebaut wie oben beschrieben: Dienst `docker/compose/automations/alice-thumbnails/` (Port 8021, nur Netz `backend`, keine nginx-Route, Eintrag im `Makefile`), Migration `sql/migrations/2026-11-30_PROJ-126_thumbnails.sql` (= Abschnitt 23 in `init-schema.sql`), Register-Erweiterung `reset_kinds` in `alice-source-registry`, Ebene 8 in `alice-etl-rebuild`, beide alten Thumbnailer-Workflows mit `"active": false`.
- **Register:** `_reset_dependents` wendet `resets_on_fields` nur noch auf die Arten in `reset_kinds` an (leer = alle, bestehende Stufen unverändert). `GET /stages` liefert `reset_kinds` mit.
- **Darstellung** (`app/render.py`, läuft je Quelle als `python -m app.render` in eigener Prozessgruppe):
  - PDF: PyMuPDF rendert nur das obere Quadrat der ersten Seite (bei Querformat das mittlere) mit 800 px Kantenlänge.
  - Office: Vorprüfung (Passwort, kaputter Container) aus PROJ-117, ergänzt um `dot`, `dotm`, `xlt`, `xltx`, `xltm`, `pot`, `potx`, `potm`, `ppsm`. Damit hat jede heute registrierte Endung einen Weg; diese Zusatzendungen sind nur für eine spätere Erweiterung der Endungsliste da.
  - Bilder: zusätzlich `gif`, `bmp`, `heif` (wie der alte Thumbnailer); 16-Bit-Graustufen werden auf 8 Bit gebracht.
  - Mail-Karte: Betreff fett (höchstens 3 Zeilen, sonst „…“), Trennlinie, Mailtext. Der Mailtext ist der Inhaltsteil ohne die führenden Kopfzeilen `**Von:**`/`**An:**`/`**Cc:**`/`**Bcc:**`/`**Datum:**` und ohne den Abschnitt `## Anhänge`.
  - Textvorschau: liest höchstens `max(4096, 4 × THUMBNAIL_TEXT_CHARS)` Bytes; ein durch diese Grenze abgeschnittenes UTF-8-Zeichen fällt weg und führt nicht zu Windows-1252.
- **Kindprozess** (`app/runner.py`): Exit-Code 3 = endgültig, 4 = vorübergehend, Signal = „Erstellung abgestürzt (z. B. Speichermangel)“, alles andere = „Unerwarteter Fehler“. Nach jedem Ende wird die Prozessgruppe zusätzlich beendet (keine LibreOffice-Reste).
- **Original verschwindet während der Darstellung:** Nach jedem Fehler einer Dokument-/Bildquelle prüft der Worker den Fundort erneut. Ist er weg (Freigabe fehlt bzw. Datei fehlt), geht die Arbeit ohne Fehlversuch zurück statt `failed_permanent`.
- **Mail-Markdown nicht lesbar** (Register weg, 409 gesperrt): Arbeit ohne Fehlversuch zurück, mit 60 s Wartezeit.
- **Ablage:** Der Dienst legt den Ablageordner nie selbst an; fehlt er oder ist er nicht beschreibbar, ist der Dienst „unhealthy“. Das Image enthält einen leeren `/srv/warm/thumbnails` (Besitzer 1000:100), den in Produktion der Bind-Mount aus `compose.yml` überdeckt. So läuft der Container-Test ohne eigene Testumgebung (eine Datei `tests/container.env` lehnt die Zugangsdaten-Prüfung beim Push ab). Beim Start werden eigene temporäre Dateien entfernt, die älter als 2 × Zeitlimit + 60 s sind (andere Instanzen bleiben unberührt).
- **Abgleich Ebene 8:** Lücke `thumbnail_missing` (Pfad `<id>.jpg`, bei gelöschter Quelle mit Zusatz „(Quelle gelöscht)“) → `retry` der Stufe im Register + Ereignis `reconcile_thumbnail_retry`; `thumbnail_orphan` für jede Datei, die nicht `<id>.jpg` einer registrierten Quelle ist. `THUMBNAIL_URL` ist im Code standardmäßig leer (Ebene aus), in `.env.example` mit dem Dienstnamen vorbelegt.
- **Bekannte Folge, keine Abweichung:** Hängt der Mail-Import nachträglich Anhang-Links an den Inhaltsteil einer Mail (PROJ-124), ändert sich der Inhaltsteil, und die Karte wird einmal neu erzeugt. Während der Bestand abgearbeitet wird, meldet Ebene 3 des Abgleichs `thumbnail`-Stufen, die länger als 24 h `pending` sind (wie bei PROJ-125).
- **Zeilenumbruch (Rückgabe aus der Abnahme, AK-12):** `wrap()` bestimmt den Umbruchpunkt überlanger Wörter per binärer Suche (gemessen werden nur Präfixe bis zur Zeilenbreite in Pixeln als Zeichenzahl) und hört nach `max_lines` Zeilen auf: Textvorschau und Mailtext so viele, wie auf das Bild passen, Betreff 4 (für das „…“ nach 3 Zeilen). Lange Zeichenfolgen ohne Leerzeichen brauchen damit Millisekunden statt mehr als 120 s.
- Abweichungen von der Spec: keine.

## Deployment (2026-11-30)

- Deploy-Schritte 1–5 durchgeführt (Migration, Ablageordner, `.env`, n8n-Workflows `alice-dms-thumbnailer` und `-backfill` deaktiviert, Sync und Rebuilds).
- **Problem beim Deploy:** Der Ablageordner war nach Schritt 2 im PR (`chown 1000:100`) nicht beschreibbar, denn der Container läuft als NAS-Konto aus `nas-volumes.yml`, und das hat auf dem Server eine andere UID. Der Dienst verhielt sich wie in EC-10 vorgesehen (Arbeit zurück, Pause, „unhealthy“, nichts `failed`). Behoben mit `chown` auf die UID:GID aus `nas-volumes.yml`; danach lief der Dienst ohne Neustart weiter. Deploy-Schritt 2 oben ist entsprechend korrigiert.
- **Live-Test AK-37 (bestanden, 2026-12-01):** Dienst seit 22 h `healthy`. Bestand fast komplett: 62.777 Vorschaubilder (Dokumente 2.801, Mails 7.625, Bilder 52.351), 17 Audio und 2.732 Video `skipped`, Rest (rund 190) noch `pending` bzw. in Arbeit. 164 `failed_permanent` mit verständlicher Ursache, keine `failed`: 102 PDFs und 1 Dokument passwortgeschützt, 60 Bilder beschädigt (OSError), 1 kaputte `.doc`. Stichprobe optisch geprüft: PDF (3×), ODT, PPTX, ODP, HEIC-Foto (aufrecht), Mail-Karten (2×), CSV.
- **Beobachtung PPTX/ODP:** Die Folie ist querformatig und wird wie jedes Dokument quadratisch zugeschnitten (spec-konform, AK-8). Dadurch fehlen bei breiten Titelfolien links und rechts die Ränder (Text halb abgeschnitten, z. B. „ie Stahlhut“). Wenn das stört, wäre eine Folie mit Rand (Letterbox statt Zuschnitt) eine eigene Änderung per `/refine`.
- **Beobachtung Mail-Karte:** Mails mit Markdown-Tabellen im Mailtext zeigen die Tabellenzeichen (`| --- |`) im Karten-Text. Spec-konform (Anfang des Inhaltsteils), nur optisch unruhig.
- **Live-Test AK-38 (bestanden, 2026-12-01):** Nächtlicher Abgleich Nr. 8 (02:00, `complete`, 6 min 47 s) enthält Ebene 8 „Quelle ↔ Vorschaubild“ mit 0 Lücken. Die 52.375 Lücken auf Ebene 3 (`stage_pending_too_long`) sind `extract` von Bildern (Bestandsbeschreibung PROJ-125, noch gesperrt), nicht `thumbnail`.
- Container `alice-dms-thumbnailer` bleibt für die Auslieferung des Altbestands in der WebApp und für `DELETE /thumbnail/{uuid}` aus `alice-dms-lifecycle`/`alice-mail-reconcile` in Betrieb, bis PROJ-128 umstellt.

## Fehlerbehebung: Office-Dateien mit Endung der anderen Formatfamilie (2026-12-30)

- **Befund:** Zwei intakte OpenDocument-Texte mit der Endung `.doc` (`6whzjydfdrtd`, `uxfnnjwup5xr`) bekamen kein Vorschaubild („beschädigt oder keine gültige .doc-Datei“). Gleiche Ursache wie in PROJ-117.
- **Korrektur:** `office_precheck()` in `app/render.py` nimmt ZIP-Office-Formate mit alter Endung und alte OLE-Formate mit neuer Endung an, wenn der Inhalt sie als Office-Dokument ausweist. Abgeschnittene, unbekannte und passwortgeschützte Dateien werden weiter abgelehnt. Tests `test_office_extension_of_other_family`, `test_office_other_family_still_rejects`.
- **Deploy 2026-12-30:** Container neu gebaut, `thumbnail` für beide Quellen neu angestoßen.
