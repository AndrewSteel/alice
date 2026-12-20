# PROJ-165: QA-Bericht

**Ergebnis:** Automatische Tests bestanden (alice-agent: 754 Tests grün, davon neu `tests/test_fallback_round.py`). Keine kritischen oder hohen Fehler.

| AK | Ergebnis | Beleg |
|----|----------|-------|
| AK-1/2 | ✅ | `test_always_length_gives_two_calls_and_error`, `test_fallback_text_is_streamed_and_forced_text_dropped` (auto, alle Tools, ohne Thinking, gleiche Nachrichten) |
| AK-3 | ✅ | `test_fallback_text_is_streamed_and_forced_text_dropped` |
| AK-4 | ✅ | `test_no_duty_after_fallback_tool_call` |
| AK-5 | ✅ | Notversuch ist eine Runde der bestehenden Schleife; Obergrenze unverändert |
| AK-6/7 | ✅ | `test_always_length_gives_two_calls_and_error` (2 Aufrufe, `llm_no_answer`, `[DONE]`) |
| AK-8/9 | ✅ | `test_normal_forced_round_unchanged`, bestehende Kalender-/Listen-/Suchpflicht-Tests |
| AK-10–12 | ✅ | `test_pleasantries_need_no_search`, `test_pleasantry_plus_question_still_searches`, `test_thanks_runs_free_first_round` |
| AK-13 | ✅ | bestehende PROJ-151-Tests grün |
| AK-14–16 | ✅ (Code, Log/Metriken nicht live geprüft) | Logzeile `LLM round: …`, Zähler `chat_llm_fallback_total{reason}`, `chat_llm_fallback_aborted_total` |
| AK-17–19 | nicht geprüft | Live-Tests nach Deploy |

Ein bestehender Test (`test_forced_round_without_tool_call_falls_back_to_free_answer`) erwartet jetzt `tool_choice=auto` im Notversuch (gewollte Änderung).
