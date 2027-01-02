# PROJ-188: QA-Bericht

**Stand:** Bau, automatische Tests (Live-Tests AK-19 bis AK-21 erst nach Deploy)

| AK | Ergebnis | Beleg |
|---|---|---|
| AK-1, AK-4 | ✅ | `tests/test_list_intent.py::test_archive`, `test_archive_question_forces_search_and_image_request` |
| AK-2, AK-9, AK-10, AK-11 | ✅ | `test_lists` (Aufträge und Fragen gehen an die Listen) |
| AK-3 | ✅ | `image_request("Liste alle Bilder aus Shanghai auf") == "image"` |
| AK-5, AK-6 | ✅ | `test_own_list_wins_over_archive_word_but_place_wins_over_own_list` |
| AK-7 | ✅ | `alice-lists` `test_turn_start_list_names_hide_private_lists_of_others` |
| AK-8 | ✅ | 28 Listen-, 26 Archiv-, 11 andere Sätze, de/en, ohne LLM |
| AK-12 bis AK-15 | ✅ | `tests/test_streaming_task_fallback.py` (eine erzwungene Abfrage, Hinweise, kein Zwang bei Treffer) |
| AK-16, AK-17 | ✅ | `test_no_archive_access_keeps_old_behaviour`; gleicher Code für Sprache |
| AK-18 | ✅ | alice-agent 1037 Tests, alice-lists 103 Tests grün |
| AK-19 bis AK-21 | ⏳ | Live-Test nach Deploy |

Bugs: keine kritischen oder hohen bekannten.
