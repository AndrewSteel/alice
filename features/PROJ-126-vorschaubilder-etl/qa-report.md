# QA-Bericht: PROJ-126 Vorschaubilder aus dem neuen ETL (#25)

**Datum:** 2026-11-30 · **Ergebnis:** bestanden (keine kritischen/hohen Fehler)

## Testumgebung
- `scripts/test-services.sh alice-thumbnails`: 111 pytest-Tests. Darstellung mit echten, erzeugten Testdateien (PDF, Text, Bilder inkl. HEIC, Mail-Karte), Kindprozess mit Attrappen (Hängen, Absturz), Arbeitsschleife mit Register-Attrappe, End-to-End mit dem echten Register-Code gegen Wegwerf-PostgreSQL (inkl. Migration, zweimal angewendet) und temporärem Git-Repo.
- `scripts/test-services.sh alice-source-registry`: 125 Tests, davon 5 neue für die Rücksetzung der Stufe `thumbnail`.
- `scripts/test-services.sh alice-etl-rebuild`: 54 Tests, davon 5 neue für Ebene 8.
- `scripts/test-containers.sh alice-thumbnails`: Image gebaut, Healthcheck `healthy` (leerer Ablageordner aus dem Image), Rauchtest. Selbsttest mit echtem LibreOffice als NAS-Konto: 19 Office-/OpenDocument-/Präsentationsendungen aus zweiseitigen Dokumenten (Seite 1 rot, Seite 2 blau), Makro-Dokument, kaputtes DOCX, Zeitlimit mit LibreOffice, keine Zombies, keine LibreOffice-Reste.
- `scripts/check-workflows.sh`: 24 Workflows OK.
- Migration `2026-11-30_PROJ-126_thumbnails.sql` gegen das Schema von `dev` zweimal angewendet: beide Läufe fehlerfrei.
- **Manueller Test im Docker:** gebautes Image `alice-thumbnails` + gebautes Image `alice-source-registry` + Wegwerf-Postgres/Redis. 13 Quellen über die HTTP-Schnittstelle des Registers registriert (PDF, PPTX, DOCX, HEIC- und JPG-Hochformat mit EXIF-Drehung, PNG mit Transparenz, ISO-8859-1-Text, CSV, `.xyz`, kaputtes JPG, PDF-Inhalt mit Endung `.txt`, MP3, Mail mit Kopfzeilen und Anhang-Abschnitt). Ergebnis: 9 × `done`, 3 × `failed_permanent` mit verständlicher Ursache, MP3 `skipped`. Alle Vorschaubilder optisch geprüft (Kontaktbogen). Danach Hand-Korrektur der Mail (Kategorie, dann Betreff) im Repo und Ausfall von Register bzw. Ablageordner.

## Akzeptanzkriterien
| AK | Ergebnis | Nachweis |
|---|---|---|
| AK-1 | ✅ | E2E `test_document_image_mail_attachment`; manuell (9 Quellen `done`, 400×400 JPEG unter `<id>.jpg`) |
| AK-2 | ✅ | E2E `test_audio_video_skipped`; manuell (MP3 `skipped`, kein Bild) |
| AK-3 | ✅ | E2E `test_deleted_source_not_claimed` |
| AK-4 | ✅ | E2E `test_two_instances` (zwei Worker, 8 Quellen, jede genau einmal) |
| AK-5 | ✅ | E2E `test_repo_unchanged` (HEAD und `git status` unverändert, keine `.jpg` im Repo) |
| AK-6 | ✅ | `test_pdf_first_page_top_crop`, Runner-Test, E2E (rot/blau); manuell `rechnung.pdf` |
| AK-7 | ✅ | Container-Selbsttest: docx, doc, xlsx, xls, odt, ods, rtf, docm, dotx, ott, xlsm, ots → erste Seite; Makro nicht ausgeführt |
| AK-8 | ✅ | Container-Selbsttest: pptx, pptm, ppt, ppsx, pps, odp, otp → erste Folie; manuell `folien.pptx` |
| AK-9 | ✅ | `test_text_decoding` (UTF-8, mit BOM, ISO-8859-1, Windows-1252), `test_text_preview`, `test_text_long_line_without_spaces` (Zeilen mit 100.000 bzw. 2.000 Zeichen ohne Leerzeichen: < 2 s); manuell `notiz.txt` (ISO-8859-1, Umlaute korrekt) |
| AK-10 | ✅ | `test_image_centre_crop` (9 Endungen), `test_image_exif_rotation`, `test_heic_rotation`; manuell HEIC/JPG aufrecht |
| AK-11 | ✅ | `test_mail_card`, `test_mail_text_without_header_and_attachments`, Worker-Test (Auftrag enthält nur Betreff + Inhaltsteil aus dem Register); kein Weaviate-/IMAP-Code im Dienst |
| AK-12 | ✅ | `test_mail_very_long_text` (100.000 Zeichen Fließtext), `test_mail_long_token_without_spaces` (100.000 Zeichen ohne Leerzeichen, auch im Betreff, und langer Link: < 2 s), `test_wrap_breaks_long_words_and_stops_at_max_lines` |
| AK-13 | ✅ | E2E: Anhang mit `parents` bekommt sein Bild auf demselben Weg |
| AK-14 | ✅ | Worker- und E2E-Test `.xyz` → sofort `failed_permanent` „Format nicht unterstützt (.xyz)“, kein Bild; manuell bestätigt |
| AK-15 | ✅ | E2E Passwort-PDF und kaputtes JPG → `failed_permanent` nach 1 Versuch; manuell bestätigt |
| AK-16 | ✅ | Runner: Zeitlimit beendet die ganze Prozessgruppe; Worker: andere Quellen laufen weiter; E2E: `failed` mit `next_retry_at`; Container: echtes LibreOffice mit 0,5 s Limit |
| AK-17 | ✅ | E2E `test_timeout_then_permanent_after_five` (5. Versuch → `failed_permanent` mit letzter Meldung) |
| AK-18 | ✅ | Worker: Freigabe fehlt / Datei fehlt / Datei verschwindet während der Darstellung → zurück ohne Fehlversuch; E2E: `attempts = 0` |
| AK-19 | ✅ | `test_atomic_write_crash` (Abbruch beim Schreiben: weder `<id>.jpg` noch temporäre Datei), `test_cleanup_of_old_temporary_files`; Neustart: Register setzt `running` zurück (PROJ-115) |
| AK-20 | ✅ | E2E `test_retry_after_permanent` |
| AK-21 | ✅ | `test_parallelism` (N = 2, 10 Quellen, nie mehr als 2 gleichzeitig) |
| AK-22 | ✅ | Worker `test_new_before_backlog` (100 Bestand + 1 neu), E2E `test_new_before_backlog` |
| AK-23 | ✅ | `test_old_thumbnails_untouched` (Inhalt und Zeitstempel unverändert); manuell: alte Ablage nur lesend eingebunden, unverändert |
| AK-24 | ✅ | `test_no_llm_or_gateway`; keine Gateway-/LLM-Variablen in `.env.example` |
| AK-25 | ✅ | Register-Tests (Betreff, Inhalt per Hand → `pending`), E2E (Karte danach anders); manuell: neuer Betreff auf der Karte |
| AK-26 | ✅ | Register-Test, E2E und manuell: Kategorie geändert → `done` bleibt |
| AK-27 | ✅ | E2E `test_document_location_change_keeps_thumbnail` (weiterer Fundort, Verschieben, Titel/Inhalt durch Klassifizierung: Bild unverändert) |
| AK-28 | ✅ | E2E `test_rebuild_replaces` (Neuaufbau-Freigabe über das Register, genau eine Datei, neuer Inhalt) |
| AK-29 | ✅ | E2E `test_deleted_keeps_thumbnail_and_reappears`; Abgleich: Bild gelöschter Quelle nicht verwaist |
| AK-30 | ✅ | `test_missing_file_repaired_orphan_reported` (Lücke gemeldet, Stufe `pending`, Ereignis an der Quelle); Neuerzeugung danach: E2E-Tests der Stufe |
| AK-31 | ✅ | dto.: unbekannte `<id>.jpg` und fremde Datei → `thumbnail_orphan`, nur gemeldet |
| AK-32 | ✅ | `test_only_done_is_checked` (`failed_permanent`, `skipped` ohne Datei → keine Lücke) |
| AK-33 | ✅ | Ebene 8 in `summary.levels` und in der Lückenliste der PROJ-120-Schnittstelle; PROJ-122 zeigt Ebenen generisch („Ebene 8“), keine Änderung am Frontend |
| AK-34 | ✅ | statisch: beide Workflow-Dateien `"active": false`; Deaktivierung in n8n steht in den Deploy-Schritten |
| AK-35 | ✅ | statisch: `git diff` zeigt keine Änderung an `alice-dms-thumbnailer/`, nginx, `alice-dms-lifecycle.json`, `alice-mail-reconcile.json` |
| AK-36 | ✅ | Unit + manuell: Ablageordner nicht beschreibbar → sofort `unhealthy` (503); Register weg → `warning`, nach 60 s `unhealthy`; danach wieder `healthy` |
| AK-37 | ⏳ | Live-Test nach Deploy (Mensch) |
| AK-38 | ⏳ | Live-Test nach Deploy (Mensch) |

## Edge Cases
| EC | Ergebnis | Nachweis |
|---|---|---|
| EC-1 | ✅ | `test_pdf_empty_first_page` |
| EC-2 | ✅ | `test_large_image` (12.000 × 3.000 JPEG, Draft-Dekodierung); Absturz des Kindprozesses → vorübergehend (`test_crash_is_transient`), Dienst läuft weiter |
| EC-3 | ✅ | `test_transparent_png_on_white`, `test_palette_with_transparency`, `test_cmyk_tiff`; manuell `logo.png` |
| EC-4 | ✅ | `test_multipage_tiff_first_page` |
| EC-5 | ✅ | `test_mail_without_subject_or_text` |
| EC-6 | ✅ | `test_empty_text_file` |
| EC-7 | ✅ | `test_text_binary_is_permanent`; manuell `versteckt.txt` → „Datei ist keine Textdatei“ |
| EC-8 | ✅ | `test_first_readable_location` |
| EC-9 | ✅ | `test_claim_taken_back_meanwhile`; Register setzt die laufende Stufe zurück, `done` wird abgelehnt |
| EC-10 | ✅ | `test_storage_not_writable`, `test_atomic_write_crash` (Platte voll → zurück ohne Fehlversuch) |
| EC-11 | ✅ | Register-Mechanismus (PROJ-115) + Lebenszeichen; Bestandsgrenze bleibt in `thumbnail_state` |
| EC-12 | ✅ | `test_timeout_kills_the_whole_group`; Container: keine `soffice`-Prozesse nach dem Zeitlimit, keine Zombies |

## Sicherheit
- Keine nginx-Route, Port 8021 nur im Docker-Netz `backend`. `/files` gibt nur Dateinamen (Quell-IDs) aus, wie die anderen internen ETL-Schnittstellen ohne JWT.
- Dateinamen der Ablage nur aus geprüften Quell-IDs (`^[a-z0-9]{12}$`), kein Pfad aus Eingaben. Originale werden nur gelesen (NAS-Mounts `ro`), LibreOffice bekommt einen neutralen Symlink-Namen, frisches Profil, Makros deaktiviert (Container-Test mit Makro-Dokument).
- Präparierte Dateien (Dekompressionsbombe, hängende Konvertierung) treffen nur den Kindprozess: Zeitlimit bzw. Absturz → vorübergehender Fehler, nach 5 Versuchen `failed_permanent`.
- Fehlermeldungen im Register ohne NAS-Pfade. Keine Zugangsdaten im Code; neue Variablen nur als Platzhalter in `.env.example`.
- Kein LLM, kein Gateway, kein Redis, kein MQTT.

## Gefundene Fehler
Keine offenen. Während des Baus behoben: kaputtes JPEG löste beim Öffnen einen unbehandelten `OSError` aus (jetzt `failed_permanent`).

**Aus der Abnahme (Runde 1) behoben:** Mail-Karte und Textvorschau liefen bei langen Zeichenfolgen ohne Leerzeichen (Base64, Links, Trennlinien) in die Zeitgrenze von 120 s (AK-12). Ursache: Der Zeilenumbruch kürzte überlange Wörter zeichenweise und maß dabei jedes Mal das ganze Restwort neu. Jetzt wird der Umbruchpunkt per binärer Suche über höchstens so viele Zeichen bestimmt, wie die Zeile breit ist, und der Umbruch endet nach den Zeilen, die auf das Bild passen. Die neuen Tests laufen mit dem alten Code in die Zeitgrenze (> 60 s abgebrochen), mit dem neuen in Sekundenbruchteilen.

## Nicht live geprüft
- Echtes NAS (Ausfall einer Freigabe): nachgebildet mit leerem Mount-Punkt bzw. gelöschter Datei.
- Echte Bestandsmenge und Laufzeit neben den anderen Diensten, echte HEIC-Fotos vom Telefon, echte Präsentationen: AK-37 nach dem Deploy. Prüfung: Stichprobe je einer PDF, Präsentation, HEIC-Datei und Mail unter `/srv/warm/thumbnails/<id>.jpg`, `docker exec alice-thumbnails python -c "import urllib.request;print(urllib.request.urlopen('http://localhost:8021/status').read().decode())"`, Fortschritt in der ETL-Status-Ansicht.
- Nächtlicher Abgleich mit Ebene 8 (AK-38): am Tag nach dem Deploy in der ETL-Status-Ansicht „Ebene 8“ prüfen.

## Entscheidung
**READY:** keine kritischen oder hohen Fehler.
