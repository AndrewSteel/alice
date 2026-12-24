# PROJ-138: QA-Bericht

**Stand:** Entwicklung (Factory), Automatische Tests grün. Die Live-Tests (AK-31, AK-32) macht der Mensch nach dem Deploy.

## Automatisch geprüft
| AK | Ergebnis | Nachweis |
|---|---|---|
| AK-1–3 | ✅ | `test_integration.py::test_list_filters_and_sorts` (eigene Sessions, `ha_only`/fremde ausgeschlossen, Sortierung, Felder, leere Liste) |
| AK-4–8 | ✅ | `test_messages_steps_and_ownership` (`steps` nur `v=2` ohne `result_preview`, `null` bei Nicht-Array, 403 fremd/nicht vorhanden, `ha_only` lesbar) |
| AK-9–12, 19, 20 | ✅ | `test_rename_keeps_last_activity`, `test_api.py::test_rename_truncates_and_defaults_empty` (255 Zeichen, `last_activity` unverändert, leerer Titel, SQL-Sonderzeichen wörtlich) |
| AK-13–14 | ✅ | `test_delete_cascades` |
| AK-15–17 | ✅ | `test_api.py::test_missing_bad_expired_token_401` für alle vier Endpunkte |
| AK-18 | ✅ | `test_invalid_session_id_400` |
| AK-21–23 | ✅ (Konfiguration/Code) | nginx-Location, `SESSIONS_ENDPOINT` im Frontend, `npm run build`, `tsc` grün; nginx selbst nicht live gestartet |
| AK-24–28 | ✅ | `test_cleanup_only_expired_ha_only`, `test_cleanup.py` (Log der Anzahl, Zeitplan, kein Nachholen: Zeitplan startet beim nächsten Termin, Fehlerbehandlung) |
| AK-29 | ✅ | Makefile-Eintrag, Container-Test mit Rauchtest ohne n8n |
| AK-30 | ✅ | Deploy-Schritte im PR |
| EC-1 | ✅ | `test_db_down_503` |

## Offen (Live-Test nach Deploy)
- AK-31: WebApp-Sidebar öffnen, Session laden/umbenennen/löschen, Netzwerkansicht zeigt nur `/api/sessions…`.
- AK-32: Nach dem ersten nächtlichen Lauf steht die Anzahl im Log von `alice-session-api`.

## Sicherheit
JWT-Signatur und Ablaufzeit werden geprüft; Eigentümer-Prüfung in jeder Abfrage (403 auch für nicht vorhandene Sessions); nur gebundene Parameter; Fehlerantworten ohne Datenbankdetails; keine Zugangsdaten im Repo.

## Bugs
Keine kritischen oder hohen.
