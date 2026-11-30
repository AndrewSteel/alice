# QA-Bericht: PROJ-127 RAG-Index aus der Quell-Markdown (#27)

**Spec:** [spec.md](spec.md) · **Design:** [design.md](design.md)
**Getestet am:** 2026-11-30

## Ergebnis
**Produktionsreif:** Ja
- Akzeptanzkriterien: 52 von 52 in der Factory prüfbaren bestanden; AK-53–55 sind Live-Tests nach dem Deploy (Mensch)
- Bugs: Critical 0 · High 0 · Medium 0 · Low 0

## Testumgebung
- `scripts/test-services.sh alice-rag-index`: Unit-Tests (Chunking, Aufbereitung je Art, Fehlerklassifizierung des Weaviate-Clients, HTTP-Schnittstelle) und End-to-End mit dem **echten Register-Code** (im Prozess) gegen Wegwerf-PostgreSQL und temporäres Git-Repo, Weaviate nachgebildet (Fehler einspielbar).
- **Gegen echtes Wegwerf-Weaviate 1.33** (`test-weaviate`, Collections aus `schemas/*-chunk.json` mit `vectorizer: none`, Test-Vektorisierer aus Wortzählung): `tests/test_weaviate_live.py` (8 Tests) und `tests/test_e2e_live.py` (echtes Register + echtes Weaviate zusammen). Laufen mit `TEST_WEAVIATE_URL`; im Pflicht-Check `service-tests` werden sie übersprungen (dort startet kein Weaviate), deshalb zusätzlich im Container-Test (unten). Lokal: 66 Tests bestanden.
- `scripts/test-services.sh alice-source-registry`: alle Tests, 5 neue für `settled`/`changed_since`/Rücksetzregeln; 2 bestehende angepasst (Löschung bzw. neue Eltern-Mail setzen jetzt auch `rag` zurück).
- `scripts/test-services.sh alice-etl-rebuild`: alle Tests, 6 neue für Ebene 9.
- `scripts/test-containers.sh alice-rag-index`: Image gebaut, Healthcheck gesund; Rauchtest prüft Health/Status/`/index/sources` und indexiert im Image ein Dokument gegen das Wegwerf-Weaviate des Container-Tests (gefunden per Stichwortsuche auf Seite 4, durch kürzere Fassung ersetzt, als gelöscht entfernt).
- Migration `2026-11-30_PROJ-127_rag_index.sql` gegen das Schema von `dev` zweimal angewendet: beide Läufe fehlerfrei.
- `scripts/init-weaviate-schema.sh` gegen Wegwerf-Weaviate zweimal ausgeführt (Schemas ohne Vektorisierer-Modul): zweiter Lauf „already exists“, Schema und Daten unverändert.

## Akzeptanzkriterien
| AK | Ergebnis | Nachweis |
|---|---|---|
| AK-1 | ✅ | E2E `test_document_flow_without_repo_change`; live `test_document_mail_image_live` |
| AK-2 | ✅ | E2E `test_mail_and_image`, `test_undescribed_image_waits`; live `test_document_mail_image_live` |
| AK-3 | ✅ | E2E `test_waits_for_classification` (pending, running, failed); Register `test_claim_settled_classify` |
| AK-4 | ✅ | E2E `test_failed_permanent_classification_indexed`; Unit `test_document_failed_classification_and_empty` |
| AK-5 | ✅ | E2E `test_image_place_later` (Ort kommt nach, Kopf-Chunk mit Ort, ein Kopf-Chunk) |
| AK-6 | ✅ | E2E `test_audio_video_skipped` |
| AK-7 | ✅ | E2E `test_backlog_without_trigger`; Abfragefrist `RAG_POLL_SECONDS` (Standard 10 s) |
| AK-8 | ✅ | E2E `test_backlog_without_trigger` (alle fälligen Quellen ohne Anstoß) |
| AK-9 | ✅ | E2E `test_document_flow_without_repo_change` (Markdown, HEAD, `git status` unverändert); Dienst kennt nur die drei neuen Collections |
| AK-10 | ✅ | Unit `test_twelve_pages_size_page_and_boundaries` |
| AK-11 | ✅ | Unit `test_lossless_and_overlap`, `test_original_links_removed` |
| AK-12 | ✅ | Unit `test_hard_split_no_endless_loop` (1.200 Zeichen → 500/500/300; 100.000 Zeichen terminiert) |
| AK-13 | ✅ | Unit `test_lossless_and_overlap`, `test_pages_do_not_overlap` |
| AK-14 | ✅ | Unit `test_without_page_markers` |
| AK-15 | ✅ | E2E `test_document_without_text` |
| AK-16 | ✅ | Unit `test_document_head_and_metadata`; E2E `test_backlog_without_trigger` (Quellen = Kopf-Chunks) |
| AK-17 | ✅ | Unit `test_mail_quotes_without_attachment_list`; E2E `test_mail_and_image` |
| AK-18 | ✅ | Unit `test_image_sections_and_place`; E2E `test_mail_and_image` |
| AK-19 | ✅ | E2E Metadaten an allen Chunks; live `test_document_and_mail_filters` (Typ + Datumsbereich, Sortierung `document_date`) |
| AK-20 | ✅ | E2E `test_mail_and_image`; live `test_document_and_mail_filters` (Kategorie + Datum) |
| AK-21 | ✅ | live `test_image_search` (Like `*rimi*` über Stadt, Ortsteil, Land) |
| AK-22 | ✅ | Unit `test_image_sections_and_place`; live `test_image_search` (Bild ohne EXIF per Inhalt gefunden) |
| AK-23 | ✅ | E2E `test_attachment_parents` |
| AK-24 | ✅ | E2E `test_invalid_date_logged` (Feld leer, Text indexiert, `done`, Log mit Feld und Wert) |
| AK-25 | ✅ | Unit/E2E: keine Rollen-/Zugriffsfelder in Metadaten und Schema |
| AK-26 | ✅ | live `test_hybrid_finds_page_seven` und `test_document_mail_image_live` (Hybrid- und Stichwortsuche → Seite 7). Vektor-Hälfte mit Test-Vektorisierer, nicht mit text2vec-transformers |
| AK-27 | ✅ | live `test_image_search` (Begriff, Ort, Aufnahmezeit absteigend, exakte Zählung über Kopf-Chunks) |
| AK-28 | ✅ | E2E `test_hand_correction_replaces_word` (nach erneuter Klassifizierung, die PROJ-118 bei Inhaltsänderung auslöst) |
| AK-29 | ✅ | E2E `test_shorter_version_no_leftovers` (20 → 14 Seiten); live `test_replace_delete_and_listing` |
| AK-30 | ✅ | E2E `test_reindex_unchanged_and_direct_edit`; live `test_replace_delete_and_listing` |
| AK-31 | ✅ | E2E `test_type_change` |
| AK-32 | ✅ | E2E `test_manual_title_survives` |
| AK-33 | ✅ | E2E `test_reindex_unchanged_and_direct_edit` (direkt geändertes Objekt zurückgesetzt) |
| AK-34 | ✅ | E2E `test_stopped_mid_replacement` (Abbruch mitten im Schreiben, alter Stand mit Kopf-Chunk vollständig, nach Zeitüberschreitung neu übernommen) |
| AK-35 | ✅ | E2E `test_deleted_and_back`; live `test_document_mail_image_live` |
| AK-36 | ✅ | E2E `test_deleted_and_back` |
| AK-37 | ✅ | E2E `test_one_of_two_locations_gone` |
| AK-38 | ✅ | E2E `test_new_before_backlog`; Register `test_claim_changed_since` |
| AK-39 | ✅ | E2E `test_concurrency_limit` (Spitze genau 2 bei Parallelität 2); kein LLM-Client im Dienst |
| AK-40 | ✅ | E2E `test_rebuild_from_extract_runs_rag` (Neuaufbau-Markierung wie PROJ-120, keine Änderung an PROJ-120 nötig) |
| AK-41 | ✅ | E2E `test_rebuild_rag_images_only` |
| AK-42 | ✅ | E2E `test_weaviate_down_gives_back`, `test_weaviate_down_during_write`; Unit `test_connection_and_timeouts`, `test_vectorizer_down_is_unavailable` |
| AK-43 | ✅ | E2E `test_rejected_keeps_old_state` (5 Fehlversuche → `failed_permanent`, alter Stand unverändert); live `test_rejected_and_unavailable` |
| AK-44 | ✅ | E2E `test_locked_markdown_leaves_index` |
| AK-45 | ✅ | `test_api.py::test_health`; Container-Test |
| AK-46 | ✅ | etl-rebuild `test_missing_and_orphans_repaired` |
| AK-47 | ✅ | etl-rebuild `test_missing_and_orphans_repaired` (gelöschte und unbekannte Quelle) |
| AK-48 | ✅ | etl-rebuild `test_mass_repair_guard` |
| AK-49 | ✅ | etl-rebuild `test_rag_unreachable` (Ebene 9, siehe Hinweis unten) |
| AK-50 | ✅ | etl-rebuild `test_consistent_index_no_gaps` |
| AK-51 | ✅ | live `test_old_collections_untouched_and_names`; Dienst ohne Redis/MQTT, nur eigene Collections |
| AK-52 | ✅ | live `test_setup_script_idempotent` |
| AK-53 | ⏳ | Live-Test nach Deploy (Mensch) |
| AK-54 | ⏳ | Live-Test nach Deploy (Mensch) |
| AK-55 | ⏳ | Live-Test nach Deploy (Mensch) |

## Edge Cases
- ✅ EC-1: E2E `test_large_document_in_portions` (höchstens 10 Chunks je Aufruf); live `test_many_chunks_deleted_completely` (> 5.000 Chunks, Löschen in Runden)
- ✅ EC-2: wie EC-1, Buchungen nur im Volltext (keine eigenen Objekte)
- ✅ EC-3: Unit `test_control_characters_and_empty`
- ✅ EC-4: E2E `test_same_content_one_chunk_set`
- ✅ EC-5: Unit `test_marker_only_at_line_start`
- ✅ EC-6: wie EC-1 (langer Verlauf ganz in Chunks)
- ✅ EC-7: Unit `test_long_text_in_image`
- ✅ EC-8: Unit `test_invalid_metadata_left_empty` (Metadaten auf 2.000 Zeichen gekürzt, Kopf-Chunk nicht)
- ✅ EC-9: Register verwirft das Ergebnis bei zurückgenommener Übernahme; nächster Lauf holt den neuen Stand (Worker `_finish`)
- ✅ EC-10: E2E `test_stopped_mid_replacement`
- ✅ EC-11: Unit `test_head_without_title`

## Bugs
Keine offenen. Während der Umsetzung gefunden und behoben: Kopf-Chunk wurde mit der gekürzten Titel-Länge gebaut (EC-8) → Kopf-Chunk nutzt jetzt die ungekürzten Werte; fehlende Collections führten zu wiederholtem Übernehmen/Zurückgeben → der Dienst nimmt ohne seine Collections keine Arbeit an.

## Sicherheit
- Interne Schnittstelle ohne nginx-Route, nur im Docker-Netz (wie alle ETL-Stufen). `/index/remove` prüft das Format der Quell-ids (12 Zeichen `[a-z0-9]`).
- GraphQL-Werte werden als JSON-Strings eingesetzt (keine Injektion über Quell-ids).
- Keine Zugriffsinformation im Index (Rollenprüfung in PROJ-128). Keine Zugangsdaten in Code, Logs oder Antworten.

## Nicht live geprüft
- Echter Textvektorisierer (text2vec-transformers, GPU): Vektor-Hälfte der Hybridsuche nur mit Test-Vektoren; Erkennung „Vektorisierer nicht erreichbar“ nur über nachgebildete Fehlermeldungen. Nach dem Deploy: AK-53 (Stichprobe direkt gegen Weaviate).
- Laufzeit und Last mit dem echten Bestand (AK-54, AK-55).

## Hinweise
- Die Abgleich-Ebene heißt **Ebene 9** (5–8 sind belegt), wie bei der Prüfung angekündigt.
- Eine Inhalts-Hand-Korrektur setzt nach PROJ-118 auch `classify` zurück; der Index wird nach der erneuten Klassifizierung aktualisiert.
