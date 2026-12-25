# PROJ-139: QA-Bericht

**Stand:** Entwicklung (Factory). Automatische Tests grün. Die Live-Tests (AK-33, AK-34) macht der Mensch nach dem Deploy; das echte NAS wurde nicht geprüft.

## Automatisch geprüft
Dienst: `scripts/test-services.sh alice-dms-folder-api` (64 Tests, davon Integration gegen Wegwerf-Postgres mit dem Produktionsschema), Container: `scripts/test-containers.sh alice-dms-folder-api` (Image baut, Healthcheck, Rauchtest).

| AK | Ergebnis | Nachweis |
|---|---|---|
| AK-1, AK-3 | ✅ | `test_integration.py::test_create_list_sorted`, `test_empty_list` (genau die sechs Felder) |
| AK-2 | ✅ | `test_unit.py::test_sort_key_per_segment`, `test_create_list_sorted` (`a`, `a/x`, `a-b`) |
| AK-4, AK-5 | ✅ | `test_normalize_and_save_path`, `test_create_list_sorted` (`/mnt/nas//a/b/../` → `/mnt/nas/a`) |
| AK-6, AK-7 | ✅ | `test_rejected_paths`, `test_create_validation` (`outside_mount`, `path_required`, `path_too_long`, `path_is_mount`) |
| AK-8, AK-9 | ✅ | `test_duplicates_and_overlap` (409 auch für deaktivierte, Ober-/Unterordner erlaubt), `test_concurrent_create` (EC-2) |
| AK-10 | ✅ | `test_update_partial_keeps_legacy_columns` (`description: null` leert) |
| AK-11 | ✅ | `test_update_own_path_and_conflicts` |
| AK-12 | ✅ | `test_update_validation`, `test_update_own_path_and_conflicts` (`invalid_id`, `no_fields`, `folder_not_found`) |
| AK-13 | ✅ | Verwaltungsendpunkte lesen das NAS nie; nur `browse` ruft `os.scandir` auf (Code, `test_browse_timeout`) |
| AK-14, AK-15 | ✅ | `test_delete`, `test_delete_invalid_id` |
| AK-16 | ✅ | `test_browse_real_directory` (nur Verzeichnisse, keine Dateien/Links, sortiert, Nicht-UTF-8 ausgelassen), `test_browse_conflicts` |
| AK-17 | ✅ | `test_conflict_rank`, `test_browse_conflicts` (deaktiviert und `excludeFolderId` zählen nicht, `/mnt/nas` immer `null`) |
| AK-18 | ✅ | `test_browse_outside_mount_reads_nothing` |
| AK-19 | ✅ | `test_browse_errors` (404/503/503), `test_browse_timeout` |
| AK-20, AK-21 | ✅ | `test_401`, `test_403` für alle fünf Endpunkte (fehlend, Müll, falsch signiert, abgelaufen; `haushalt`, `guest`, fehlender Claim) |
| AK-22 | ✅ | alle Tests prüfen `{"error": "<code>"}`; `test_database_unavailable` (EC-1, kein Detail in der Antwort) |
| AK-23–27 | ✅ (Code) | `npx tsc --noEmit`, `npm run build` grün; Typ-Spalte, Griff, Typ-Auswahl, `@dnd-kit`, `dms-constants.ts` und alte Texte entfernt; `dms.ts`/`useDmsFolders.ts` ohne Anzeigetexte; de/en `settings.dms.errors.*` und neuer Löschen-Text |
| AK-28, AK-29 | ✅ (Konfiguration) | nginx-Location ersetzt, `grep webhook/dms frontend/src` leer; nginx nicht live gestartet |
| AK-30 | ✅ | Makefile-Eintrag, Container-Test ohne n8n |
| AK-31 | ✅ | `test_update_partial_keeps_legacy_columns` (`suggested_type='Invoice'`, `sort_order=7` bleiben nach Änderung) |
| AK-32 | ✅ | Deploy-Schritte im PR |
| EC-5–7 | ✅ | `test_browse_real_directory`, `test_sql_special_characters_literal`, `test_update_partial_keeps_legacy_columns` (`suggested_type` im Body ignoriert) |

## Offen (Live-Test nach Deploy)
- AK-33: Einstellungen zeigen die produktiven Ordner sortiert; die Auswahl zeigt alle NAS-Freigaben.
- AK-34: Leeren Testordner anlegen, bearbeiten, deaktivieren, löschen; Netzwerkansicht zeigt nur `/api/dms/folders`.

## Sicherheit
JWT-Signatur und Ablaufzeit geprüft, Rolle `admin` vor jeder Datenzugriffs-Logik; nur gebundene Parameter (Spaltennamen im UPDATE aus fester Liste); Pfade vor jedem Dateizugriff bereinigt und auf `/mnt/nas` begrenzt; NAS nur lesend; Fehlerantworten ohne Datenbankdetails oder Stacktrace; keine Zugangsdaten im Repo.

## Bugs
Keine kritischen oder hohen.
