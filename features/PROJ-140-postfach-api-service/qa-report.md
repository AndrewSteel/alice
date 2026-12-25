# PROJ-140: QA-Bericht

**Stand:** Entwicklung (Factory), automatische Tests grün. Die Live-Tests (AK-39 bis AK-41) macht der Mensch nach dem Deploy.

## Automatisch geprüft
| AK | Ergebnis | Nachweis |
|---|---|---|
| AK-1–5 | ✅ | `test_integration.py::test_list_admin_and_household`, `test_old_last_error_sentence_hidden_from_household`, `test_no_password_in_any_response` |
| AK-6, 11 | ✅ | `test_create_success_defaults_and_format`, `test_create_defaults` |
| AK-7, 8 | ✅ | `test_create_with_failed_test_saves_nothing`, `test_create_timeout_is_422_within_15s`, `test_imapcheck.py` (Frist 13 s) |
| AK-9, 10 | ✅ | `test_api.py::test_required_fields`, `test_invalid_values`, `test_validation_does_not_contact_server` |
| AK-12 | ✅ | `test_duplicate_409_without_contact` |
| AK-13–19 | ✅ | `test_update_*` (Teiländerung, Test nur bei Zugangsdaten, gescheiterter Test lässt alles unverändert, fällig bei Zugangsdaten/Startdatum, Duplikatregeln, 404/400) |
| AK-20, 21 | ✅ | `test_delete_only_mailbox_row`, `test_api.py::test_put_and_delete_id_checks` |
| AK-22, 23 | ✅ | `test_api.py::test_missing_forged_expired_token_401`, `test_haushalt_cannot_write_guest_nothing_403`, `test_household_cannot_write` |
| AK-24 | ✅ | alle Fehlertests prüfen `{"error": code}` |
| AK-25 | ✅ | `test_password_roundtrip_with_special_chars` (unabhängige Entschlüsselung wie im Import) |
| AK-26 | ✅ | `test_logs_contain_no_password_or_key` |
| AK-27 | ✅ | `alice-mail-import`: `test_error_codes.py`, `test_status_fields`, `test_server_unreachable` |
| AK-28–34 | ✅ (Code) | `npx tsc --noEmit`, `npm run build`; Dialoge, Spalten, `settings.mail.errors.*` in de/en; nicht im Browser mit echtem Backend geprüft (Abnahme) |
| AK-35 | ✅ (Konfiguration) | nginx-Location; nginx selbst nicht gestartet |
| AK-36 | ✅ | keine Fundstelle `webhook/alice` in `frontend/src` |
| AK-37 | ✅ | Makefile (`etl/alice-mailbox-api`, `alice-mail-reader` entfernt); Container-Rauchtest ohne n8n/`alice-mail-reader` |
| AK-38 | ✅ | Deploy-Schritte im PR |
| EC-1–7 | ✅ | `test_key_missing_503`, `test_update_unreadable_stored_password`, `test_concurrent_creates_yield_one`, `test_deleted_during_test_is_404`, `test_hanging_test_does_not_block_other_requests`; EC-1 durch den 503-Handler (wie bei PROJ-138) |

## Live-Test nach Deploy
AK-39 bis AK-41: am 2026-12-25 geprüft, Ergebnisse in `design.md`, Abschnitt „Deployment“.

## Sicherheit
JWT-Signatur und Ablaufzeit, Rollenprüfung vor jeder Aktion, nur gebundene Parameter, Passwort nie in Antwort oder Log, Fehlerantworten ohne Mailserver- oder Datenbanktexte.

## Bugs
Keine kritischen oder hohen. Hinweis: Passwörter mit Nicht-ASCII-Zeichen scheitern beim Anmelden (`imaplib`, auch im Import), siehe `design.md`.
