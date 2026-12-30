# PROJ-182: QA-Report

Geprüft in der Factory gegen Wegwerf-PostgreSQL 16, Redis 7 und Weaviate 1.33 (ohne Vektorisierer) und temporäre Ordner; Docker durch ein Fake-Programm ersetzt. Alle Daten synthetisch.

| Kriterium | Ergebnis | Nachweis |
|---|---|---|
| AK-1 Ort direkt von Geoapify | ✅ | `alice-image-processing/tests/test_e2e.py::test_place_directly_from_geoapify` |
| AK-2 Ortsübernahme ausgebaut, Limit/Rate/Wiederholungen wie vorher | ✅ | Code und `.env.example` ohne Weaviate; `test_daily_limit_*`, `test_geo.py` unverändert grün (97 Tests) |
| AK-3 fünf Collections, Schemadateien entfernt | ✅ (statisch) | `init-weaviate-schema.sh` listet fünf Dateien, acht Dateien gelöscht; Anlegen mit Vektorisierer nicht live geprüft |
| AK-4 Spalten fehlen im Schema | ✅ | frische Test-Datenbank startet ohne Fehler; `test_update_partial_ignores_legacy_fields` prüft die Spalten |
| AK-5 DMS-Ordner-API, `suggested_type` ignoriert | ✅ | `alice-dms-folder-api` 64 Tests |
| AK-6 keine Stelle liest/schreibt Altbestände | ✅ | Suche über Dienste, Skripte, Frontend, SQL |
| AK-7, AK-10, AK-11 Sicherung, Rechte, n8n-Ausschlüsse | ✅ | `test_backup_contents` |
| AK-8 Prüfsummen, lesbar, Probe-Einspielen | ✅ | `test_backup_contents` (`verify --restore-test`), `test_corrupt_backup_blocks_delete` |
| AK-9 Ziel in überwachtem Ordner | ✅ | `test_backup_target_in_watched_folder_writes_nothing`, `…_inside_folder_to_delete` |
| AK-12 Probelauf ändert nichts | ✅ | `test_dry_run_changes_nothing` |
| AK-13 Unbekanntes genannt, nie gelöscht | ✅ | `test_dry_run_changes_nothing`, `test_unknown_database_listed_never_deleted` |
| AK-14, AK-19 unbekannte Eingangsdatei sperrt Ordner | ✅ | `test_unknown_inbox_file_blocks_folders` |
| AK-15 ohne Schalter nichts gelöscht | ✅ | `test_without_delete_switch_nothing_deleted`, `test_delete_needs_area` |
| AK-16 nur der Bereich, „Bleibt" unverändert | ✅ | `test_weaviate_only_selected_area_and_keeps`, `test_columns_and_dms_data_kept`, `test_databases_deleted_with_backup`, `test_folders_deleted_rest_of_warm_kept` |
| AK-17 ohne gültige Sicherung Abbruch | ✅ | `test_corrupt_backup_blocks_delete` |
| AK-18 Verbindung / Container | ✅ | `test_open_connection_aborts_database_delete`, `test_mounting_container_aborts_folder_delete`, `test_image_in_use_aborts` |
| AK-20, AK-21 wiederholbar, Abschlussprüfung | ✅ | „nichts zu tun" in den Bereichstests |
| AK-22 über 50.000 Redis-Schlüssel | ✅ | `test_redis_over_50000_keys_keeps_others` (SCAN/UNLINK) |
| AK-23 Doku | ✅ | `CLAUDE.md`, `README.md`, `docs/stack.md` |
| AK-24 Deploy-Schritte | ✅ | im PR-Text |
| EC-2 System nicht erreichbar | ✅ | `test_unreachable_system_is_error_not_empty` |
| EC-3 Sicherung scheitert | ✅ | `test_backup_failure_leaves_nothing` |
| EC-4 Rechte vor dem ersten Löschen | ✅ | `test_missing_rights_reported_before_first_delete` |
| EC-5 Nutzer `n8n` bleibt | ✅ | Hinweis im Probelauf, Rolle wird nie gelöscht |
| AK-25–AK-28 Live-Tests nach Deploy | ⏳ offen | erst mit echten Daten möglich |

Ergebnisse: `scripts/tests` 22 bestanden; `alice-image-processing` 97, `alice-dms-folder-api` 64 bestanden. Migration zweimal gegen ein Schema im alten Stand ohne Fehler.

Nicht live geprüft: echtes Weaviate mit Vektorisierern, echte Datenbanken, echter Docker (Fake), echte Ordnerrechte der NAS-/Server-Nutzer.

Sicherheit: keine neuen Endpunkte; Skript gibt keine Zugangsdaten oder Dokumentinhalte aus; gelöscht werden nur fest eingetragene Namen; SQL-Namen stammen aus festen Listen.
