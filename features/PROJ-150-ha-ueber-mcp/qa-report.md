# PROJ-150: QA-Bericht

**Ergebnis:** AK-1 bis AK-29 per automatischem Test bzw. Prompt-Prüfung bestanden; AK-30 bis AK-33 sind Live-Tests des Menschen (offen). 609 Tests des Chat-Dienstes grün (davon neu: `tests/test_ha_mcp.py`). Keine kritischen oder hohen Fehler gefunden.

Getestet mit Fake-MCP-Server (freigegebene und nicht freigegebene Tools, steuerbare Fehler, Zustand der Automationen) und Fake-LLM. **Nicht live geprüft:** echtes Home Assistant, echter `ha-mcp`-Server (Tool-Namen siehe `design.md`), echtes LLM. Was von der Formulierung des LLM abhängt (AK-9 bis AK-11, AK-13, AK-15, AK-16, AK-28), ist nur über die Prompt-Regeln geprüft (sie stehen im System-Prompt, in der Sprache des Nutzers), nicht über echte Antworten.

| AK | Ergebnis | Test |
|---|---|---|
| AK-1 | ✅ | `test_only_allowed_tools_visible_and_forbidden_not_callable` |
| AK-2 | ✅ | dieselbe, `test_unlisted_tool_call_gets_error_result_and_chat_answers` |
| AK-3 | ✅ | `test_only_allowed_…` (kein Tool zum Schalten); bestehende Tests und Golden-Tool-Schema unverändert grün |
| AK-4 | ✅ | `test_two_message_flow_through_the_chat` (Token nicht im Stream/LLM), `test_env_example_documents_ha_mcp`, Log-Prüfung in `test_first_call_is_a_preview…` |
| AK-5 | ✅ | `test_only_allowed_tools_…`, `test_haushalt_reads_but_never_writes…` |
| AK-6 | ✅ | `test_haushalt_reads_but_never_writes_and_server_not_reached`, `test_prompt_rules_per_role_and_voice` (Hinweis „nur der Admin“) |
| AK-7 | ✅ | `test_guest_and_unknown_get_nothing`, `test_prompt_rules_per_role_and_voice` (Gast ohne Regeln/Tools) |
| AK-8 | ✅ | `test_voice_reads_only_even_for_admin`, `test_prompt_rules_per_role_and_voice` (WebApp-Hinweis, ohne Markdown) |
| AK-9–AK-11 | ⚠️ nur Prompt | `test_prompt_rules_per_role_and_voice`; Antwort des echten LLM Live-Test |
| AK-12 | ✅ | `test_prompt_rules_per_role_and_voice` (de/en; Gast bekommt keine Regeln) |
| AK-13 | ✅ Prompt | Regel „nie aus Rohdaten“ geprüft; Zahlen liefert HA (Live-Test AK-31) |
| AK-14 | ✅ | bestehende Kürzung aus PROJ-134 (`test_mcp.py::test_mcp_result_is_truncated_like_own_results`) |
| AK-15 | ⚠️ nur Prompt | Regel „keine Daten, keine Zahl“ |
| AK-16 | ✅ | Lese-Tools für `haushalt`/`admin` sichtbar; Formulierung Live-Test |
| AK-17 | ✅ | `test_first_call_is_a_preview_nothing_sent_then_confirmed_call_runs` |
| AK-18 | ✅ | dieselbe, `test_two_message_flow_through_the_chat` |
| AK-19 | ✅ | `test_changed_arguments_give_new_preview` |
| AK-20 | ✅ | `test_no_confirmation_drops_the_proposal`, `test_expiry_after_ten_minutes`, `test_other_session_or_user_cannot_confirm`, `test_proposal_is_used_up_after_one_execution`, `test_confirmation_detection` |
| AK-21 | ✅ | `test_same_turn_call_never_executes`, `test_confirmation_message_with_same_turn_repeat_still_needs_own_message` |
| AK-22 | ✅ | `test_update_preview_shows_old_and_new_…`, `test_delete_preview_full_old_state_then_runs`, `test_toggle_preview_names_automation_and_new_state` |
| AK-23 | ✅ | `test_unknown_automation_sends_nothing_and_makes_no_proposal` |
| AK-24 | ✅ | `test_first_call_is_a_preview…` (Log ohne Token und Inhalt) |
| AK-25 | ✅ | `test_prompt_rules_per_role_and_voice` (Regel nur für Admin; Erzwingung durch AK-17–21) |
| AK-26 | ✅ | `test_server_down_gives_error_result_and_recovers`, bestehende PROJ-134-Tests (Chat läuft weiter, ohne Neustart zurück) |
| AK-27 | ✅ | `test_ha_error_on_confirmed_write_is_reported_not_success` |
| AK-28 | ⚠️ Prompt | Regel „kurz, ohne Markdown“ bei Sprache; gesprochene Antwort Live-Test |
| AK-29 | ✅ | alle 609 Tests des Chat-Dienstes grün; ohne `MCP_SERVERS` ändert sich nichts (Pfad `mcp.enabled` unverändert) |
| AK-30–AK-33 | offen | Live-Tests nach Deploy (Mensch) |
| EC-1 | ✅ | `test_update_preview_…_checks_state_before_running` |
| EC-2/3 | ✅ | `test_only_latest_proposal_counts`, `test_other_session_or_user_cannot_confirm` |
| EC-4 | ✅ | Auslösen nicht freigegeben (`ha_trigger_automation` nicht aufrufbar) |
| EC-5 | ✅ | `test_sensitive_automation_gets_warning` |

## Sicherheit
- Schreiben nur für `admin`, nie per Sprache, Ablehnung ohne Serverkontakt (auch bei gefälschter Tool-Zuordnung getestet).
- Keine Zugangsdaten im Repo: nur Platzhalter in `.env.example`; Token weder in Stream, LLM-Nachrichten noch Log (Test).
- Restrisiko: Das HA-Token von `ha-mcp` hat vollen HA-Zugriff (HA kennt kein Scoping); Schutz liegt allein in der Freigabeliste von `alice-agent`. Das Netz `automation` ist nicht öffentlich.
- Restrisiko: Die Zustimmungserkennung ist wortbasiert; ein unklares „ja“ wird eher abgelehnt als angenommen.
