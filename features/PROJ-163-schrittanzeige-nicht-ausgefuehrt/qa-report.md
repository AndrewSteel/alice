# PROJ-163: Testbericht

**Stand:** Factory-Bau, 2026-12-20. Home Assistant und LLM sind gemockt; AK-23/AK-24 sind Live-Tests nach dem Deploy.

| AK | Ergebnis | Beleg |
|---|---|---|
| AK-1–4 | ✅ | `tests/test_step_outcome.py::test_single_rejections_have_reason` (Entscheidung), Stream-Test mit `denied` |
| AK-5 | ✅ | `test_all_executed_has_no_outcome`, `test_fast_all_ok_unchanged` |
| AK-6 | ✅ | `ok` bleibt `true`, `summary_key` leer, kein Fehlertext (Stream-Test) |
| AK-7 | ✅ | `test_technical_error_stays_error`, `test_fast_all_failed_stays_error` |
| AK-8–11 | ✅ | `test_mixed_is_partial_with_parts`, `test_executed_with_denied_devices_is_partial`, `test_different_reasons_no_single_reason` |
| AK-12–14 | ✅ | `test_fast_question_is_not_executed`, `test_fast_empty_results_not_executed`, `test_fast_mixed_is_partial` |
| AK-15 | ✅ | Zusatzaufwand ist eine Schleife über wenige Einträge; bestehender Laufzeittest (`test_ha_fast_events_are_cheap`) grün |
| AK-16–19 | ✅ (Build/Typen) | `tsc --noEmit` und `next build` grün; Texte de/en in der i18n-Schicht; gespeicherte Schritte tragen die Felder, alte Sitzungen ohne Felder unverändert. Nicht im Browser geprüft |
| AK-20/21 | ✅ | Felder nur additiv; `test_stream_carries_outcome_and_llm_message_is_unchanged` prüft die LLM-Tool-Nachricht |
| AK-22 | ✅ | 768 Tests `alice-agent` grün, Frontend-Build grün |
| AK-23/24 | offen | Live-Test nach Deploy |

Sicherheit: keine neuen Eingaben, Befehlstexte laufen durch `sanitize_text`, Anzeige als reiner Text (React).
