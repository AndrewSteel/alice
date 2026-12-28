# QA-Bericht: PROJ-181 Notenblätter erkennen

**Stand:** 2026-12-28 · **Testart:** pytest gegen echten Register-Code mit Wegwerf-PostgreSQL und temporärem Git-Repo (`scripts/test-services.sh`), Vision-Modell als OpenAI-kompatibler Mock, Originale als erzeugte PDFs; dazu Container-Test beider Dienste (`scripts/test-containers.sh`). Dateien: `alice-text-extraction/tests/test_sheet.py`, `test_sheet_e2e.py`, `alice-document-classify/tests/test_sheet_music.py`.

## Ergebnis
Text-Extraktion 145 Tests, Klassifizierung 145 Tests: alle bestanden. Container-Tests beider Dienste bestanden.

| AK | Ergebnis | Nachweis |
|---|---|---|
| AK-1 | ✅ | `test_ocr_and_mixed_send_one_image`: genau ein JPEG-Bild je Dokument (ocr, mixed) |
| AK-2 | ✅ | `test_notation_font_pdf_is_shown` (Notenschrift im Text-PDF) |
| AK-3 | ✅ | `test_text_documents_not_shown`: Text-PDF, Wingdings-PDF, txt: kein Aufruf. Office-Datei mit Text läuft denselben Pfad (kein OCR, keine Notenschrift) |
| AK-4 | ✅ | `test_scan_without_ocr_text_is_shown` |
| AK-5 | ✅ | `test_no_sheet_runs_as_before` (false, unklar, Schlüssel fehlt): Schreibaufruf identisch; Klassifizierung `test_other_documents_unchanged` |
| AK-6–8 | ✅ | Titel-Tests in `test_sheet_music.py`, Frontmatter in `test_details_and_content` |
| AK-9, AK-26 | ✅ | Prompt (Dateiname, kein Modellwissen, leere Werte, Schmuck) und `enable_thinking=false`, Hintergrund-Schlüssel am Mock |
| AK-10 | ✅ (Register) | Schutz von `title`/`fields.tags` durch `manual` im Register (PROJ-115); Typ-Schutz getestet |
| AK-11 | ✅ | `test_chinese_title_with_transcription` |
| AK-12–15 | ✅ | `test_details_and_content`, `test_pages_readable_per_page`, `test_letter_keeps_text` (deutsch, chinesisch), `test_text_layer_stays_under_details` |
| AK-16, AK-17 | ✅ | `test_manual_content_kept`, `test_new_sheet_written_once` (zweiter Lauf: kein Commit) |
| AK-18 | ✅ (indirekt) | Der Inhaltsteil enthält Angaben, aber keinen Salat; Titel/Schlagwort kommen aus der Klassifizierung. Der RAG-Index selbst wurde nicht gestartet |
| AK-19–22 | ✅ | `test_trial_run_list_release_exclude`: kein Commit im Probelauf, Liste und Zähler, Ausnehmen, Freigabe ohne Modellaufruf, Ausnahme bleibt bei Neuextraktion |
| AK-23 | ✅ | Ausnehmen eines umgeschriebenen Blatts: normale Neuextraktion, OCR-Text zurück |
| AK-24 | ✅ | Probelauf wiederholt sich nach Abschluss nicht; Freigabe vor Abschluss → 409 (`test_release_needs_finished_trial_run`) |
| AK-25 | ✅ (Code) | Die Probelauf-Schleife läuft nur bei Leerlauf der Hauptschleife (`Worker.idle`); nicht als eigener Test |
| AK-27, AK-28 | ✅ | `test_gateway_down_waits_without_attempt`, `test_unusable_until_last_attempt` |
| AK-29 | ✅ | bestehender Test `test_no_nginx_route` |
| AK-30–32 | offen | Live-Test nach Deploy durch den Menschen |
| EC-8, EC-9 | ✅ | `test_changed_original_voids_result_and_deleted_skipped` |

## Nicht geprüft
- Echtes Vision-Modell, echtes Gateway, NAS, Tesseract-Qualität (Attrappen).
- Office-Dokumente mit eingebetteten Bildern (erstes Bild) nur durch Code-Durchsicht.
- Fehlalarm-Quote bei Briefen/Formularen: erst der Probelauf am echten Bestand zeigt sie.
- Der Test `test_no_old_system_channels` (PROJ-117) erlaubt jetzt das Gateway in `app/sheet/` und `config.py`.
