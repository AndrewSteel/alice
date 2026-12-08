# PROJ-134: QA-Bericht

**Stand:** 2026-12-07 · **Ergebnis:** AK-1 bis AK-31 per automatischem Test bestanden; AK-32 bis AK-34 sind Live-Tests des Menschen (offen). Keine kritischen oder hohen Fehler gefunden.

Getestet mit Fake-LLM (inkl. steuerbarem Kontext-Überlauf), gemockten Tool-Diensten, gemocktem Home Assistant und einem Fake-MCP-Server (JSON-RPC über POST, Sitzungs-Header, JSON und Event-Stream). Nicht live geprüft: echtes LLM, echter MCP-Server, echtes Home Assistant, echte Rechte-Tabelle (die Funktion `alice.check_ha_permission` wurde nur gegen die Test-Datenbank auf Aufrufbarkeit geprüft).

| AK | Ergebnis | Test |
| --- | --- | --- |
| AK-1 | ✅ | `test_agent_core.py::test_new_tool_with_one_entry` |
| AK-2 | ✅ | `test_tool_lists_identical_to_the_recorded_ones` (Vergleich mit `golden_tool_schema.json`, vor der Änderung aufgenommen), alle bisherigen Tests unverändert grün* |
| AK-3 | ✅ | `test_wiki_and_archive_denied_without_access`, `test_archive_access.py` |
| AK-4 | ✅ | `test_unknown_tool_gives_error_result_and_loop_continues` |
| AK-5 | ✅ | `test_mcp.py::test_tools_listed_as_reported_and_call_reaches_server` (JSON + SSE), `test_second_server_needs_only_configuration` |
| AK-6 | ✅ | `test_role_not_allowed_sees_nothing_and_server_is_not_reached`, `test_no_roles_means_admin_only` |
| AK-7 | ✅ | `test_tool_restriction` |
| AK-8 | ✅ | `test_name_collisions_are_made_unique` |
| AK-9 | ✅ | `test_server_down_then_back_without_restart`, `test_mcp_outage_does_not_break_the_chat` |
| AK-10 | ✅ | `test_chat_offers_and_runs_mcp_tools_with_status_and_no_secrets`, `test_status_text_follows_language`, `test_mcp_result_is_truncated_like_own_results`; Zeitlimit: `TOOL_TIMEOUT_SECONDS` wird als `timeout` an den Aufruf übergeben |
| AK-11 | ✅ | gleicher Test prüft Token in Stream, Log und LLM-Nachrichten; `test_env_example_has_placeholders_only` |
| AK-12 | ✅ | `test_round_limit_is_configurable`, `test_round_limit_default_is_four` |
| AK-13 | ✅ | `test_large_result_is_truncated_marked_and_notice_appended`, `test_result_exactly_at_the_limit_is_not_truncated` |
| AK-14 | ✅ | `test_context_overflow_mid_loop_ends_with_incomplete_answer`, `test_other_llm_errors_stay_errors`, `test_overflow_detection` |
| AK-15 | ✅ | `test_notice_voice_is_short_without_markdown_and_follows_language`, `test_context_overflow_voice_is_short` |
| AK-16 | ✅ | `test_chat_uses_chat_model`, `test_title_uses_title_model` |
| AK-17 | ✅ | `test_models_default_to_the_existing_one` |
| AK-18 | ✅ | `test_ha_tool.py::test_tool_is_listed_with_the_same_definition_without_n8n` |
| AK-19 | ✅ | `test_allowed_command_calls_ha_and_names_device_and_action` |
| AK-20 | ✅ | `test_no_permission_means_no_ha_call`, `test_permission_lookup_failure_denies` (prüft SQL `alice.check_ha_permission`) |
| AK-21 | ✅ | `test_partly_allowed_command_runs_only_the_allowed_part` |
| AK-22 | ✅ | `test_unrecognised_command_does_nothing` |
| AK-23 | ✅ | `test_confirmation_domain_is_not_executed` |
| AK-24 | ✅ | `test_ha_failure_is_an_error_result_not_a_crash` (HTTP 500 und Verbindungsfehler) |
| AK-25 | ✅ | `test_no_n8n_ha_setting_left`, `test_no_n8n_call_in_tool_dispatch`; Schnellpfad-Tests (`test_ha_path_*`) unverändert grün |
| AK-26 / AK-27 | ✅ | `test_answer_rules_only_with_archive_access` (de/en) |
| AK-28 | ✅ | Verzeichnis, Makefile-Zeile und README-Zeile entfernt; keine Verweise mehr außerhalb von `features/` |
| AK-29 | ✅ | `alice-agent-eval`: Ziel `prototype` entfernt, 32 Tests grün (Katalogprüfung, Quoten, Mittel, Ergebnisdatei) |
| AK-30 | ✅ | `design.md`, Abschnitt 7 |
| AK-31 | ✅ | alle 442 bisherigen Chat-Tests grün (eine Zeile in `test_archive_access.py` angepasst, siehe `design.md` Abschnitt 6*), SSE-Ereignisse unverändert |
| AK-32 bis AK-34 | ⏳ | Live-Test des Menschen nach dem Deploy |

\* Eine Ausnahme: `test_archive_access.py` setzte `N8N_TOOL_HA_URL` bzw. `_call_n8n_ha`; beides entfällt nach AK-25, die beiden Stellen testen jetzt dasselbe über die HA-Konfiguration (`HA_TOKEN`) bzw. `ha_tool.execute`.

## Sicherheitsprüfung

- **Rechte**: MCP-Tools nur für erlaubte Rollen (Liste und Aufruf, Rolle wird beim Aufruf erneut geprüft); ohne Rollenangabe nur `admin`. HA-Tool prüft jedes Zielgerät über `alice.check_ha_permission`, bei Ausfall der Prüfung wird verweigert. Archiv- und Wiki-Tools unverändert nur für `admin`/`haushalt`.
- **Zugangsdaten**: MCP-Token nur per Umgebungsvariable; weder in Log, Stream, LLM-Nachrichten noch Fehlerergebnissen (getestet). `.env.example` mit Platzhaltern.
- **Hinweis (kein Fehler)**: Der Schnellpfad prüft HA-Rechte weiterhin nicht (laut Spec bewusst außerhalb des Umfangs, offene Frage der Spec).
- **Hinweis**: Ein MCP-Server mit Rolle `haushalt` gibt dessen Tools allen Haushaltsmitgliedern frei; das ist Konfigurationssache des Admins.
