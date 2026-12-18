# PROJ-154: Testbericht

Getestet mit Fake-LLM und Wegwerf-Datenbanken (Factory, keine Produktivsysteme).

| AK | Ergebnis | Nachweis |
|---|---|---|
| AK-1 | ✅ | `test_running_background_is_aborted_and_agent_starts_fast` (Start < 1 s) |
| AK-2 | ✅ | `test_background_waits_in_tool_gap_until_reservation_ends` |
| AK-3 | ✅ | gleiche Tests (DELETE); Agent: `finally` in `/stream/chat`, `test_llm_call_carries_reservation_and_release_deletes_it` |
| AK-4 | ✅ | `test_reservation_expires_by_itself_and_does_not_come_back` (inkl. EC-4) |
| AK-5 | ✅ | `test_two_reservations_in_arrival_order_background_after_both` |
| AK-6, AK-7 | ✅ | `test_call_without_reservation_header_reserves_nothing`, `test_no_llm_call_means_no_release`, `test_title_request_never_reserves` |
| AK-8, AK-9 | ✅ | `test_other_interactive_callers_wait_but_never_reserve`, `test_only_agent_key_may_reserve_or_end`, `test_clients_file_reserve_flag` |
| AK-10 | ✅ | Reservierung ist nur ein Header, kein Zusatzaufruf (Agent-Test prüft eine LLM-Runde = ein Aufruf) |
| AK-11, EC-7 | ✅ | `test_running_background_...` (503 `preempted`), `test_streamed_background_gets_error_frame_and_no_clean_end`, `test_finished_background_request_is_never_cut` |
| AK-12 bis AK-15 | ✅ | je ein Test „3-mal abgebrochen → 0 Fehlversuche, keine Pause, 4. Mal verarbeitet" (Bild, Wiki-Ingest + Lint, Mail-Import, Dokument-Klassifizierung) |
| AK-16 | ✅ | `test_background_sent_right_after_abort_waits_instead_of_looping` |
| AK-17, AK-18 | ✅ | `test_log_and_metrics` |
| AK-19 | ✅ | alle Suiten der sechs Dienste grün |
| AK-20 bis AK-24 | nicht live geprüft | Live-Tests nach Deploy |
| EC-8 | ✅ (Fake-LLM) | Upstream-Verbindung wird geschlossen (`llama.aborted`); echtes llama.cpp live (AK-21) |

Bekannte Grenze: Hat ein Hintergrundaufruf (nicht gestreamt) schon Antwortkopf und Teile des Körpers gesendet, sieht der Aufrufer einen Verbindungsfehler statt des Abbruch-Fehlers (sehr kleines Zeitfenster); er behandelt ihn wie bisher als Gateway-Fehler.

Sicherheit: Berechtigung nur am Schlüssel; Kennung wird auf `[A-Za-z0-9_-]{1,64}` geprüft; Reservierungen haben Zeitgrenze; keine Zugangsdaten im Repo.
