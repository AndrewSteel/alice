# PROJ-151: QA-Bericht

**Stand:** 2026-12-08 · **Ergebnis:** AK-1 bis AK-18 per automatischem Test bestanden; AK-19 bis AK-21 sind Live-Tests des Menschen (offen). Keine kritischen oder hohen Fehler gefunden.

Getestet mit Fake-LLM, gemockten Tool-Diensten, Fake-Weaviate und Wegwerf-PostgreSQL. Nicht live geprüft: echtes LLM, echter Hybrid-Index (Verhalten der Akzent-Suche gegen echte BM25/Vektoren), echte Mails.

| AK | Ergebnis | Test |
| --- | --- | --- |
| AK-1 | ✅ | `alice-chat-stream/tests/test_answer_quality.py::test_first_round_has_tool_duty_for_own_data` |
| AK-2 | ✅ | `test_no_duty_without_own_data`, `test_other_requests_do_not_force_a_search`, bestehende Kalender-/Listen-/HA-Tests |
| AK-3 | ✅ | `test_own_data_questions_search` (21 Sätze), `test_other_requests_do_not_force_a_search` (22 Sätze), `test_unsure_cases_search_and_decision_is_fast` |
| AK-4 | ✅ | `test_unsure_cases_search_and_decision_is_fast` (Mittel pro Entscheidung ≪ 300 ms, kein LLM-Aufruf) |
| AK-5 | ✅ | `test_no_duty_without_archive_access`, `test_archive_access.py` |
| AK-6 / AK-7 | ✅ | `test_nothing_found_only_after_all_stores_were_searched`, `test_search_error_stops_the_duty_and_gives_no_sources` (EC-1) |
| AK-8 | ✅ | `test_every_hit_carries_a_reference_for_the_llm` |
| AK-9 | ✅ | `alice-search-tools/tests/test_structured.py::test_summary_carries_evidence_documents`, `test_evidence_of_a_sum_gets_references` |
| AK-10 | ✅ | `test_sources_line_from_markers_unknown_removed_streaming_split`, `test_english_label_wiki_link_and_dedupe` |
| AK-11 | ✅ | `test_fallback_to_three_strongest_hits` |
| AK-12 | ✅ | Tests ohne Treffer/mit Fehler: keine Zeile |
| AK-13 | ✅ | `test_voice_has_no_markers_and_no_sources` |
| AK-14 | ✅ | gleicher Test wie AK-10 (nur bekannte Ereignistypen, `final_text` = gestreamter Text) |
| AK-15 | ✅ | `alice-search-tools/tests/test_search.py::test_accent_and_umlaut_insensitive_search` |
| AK-16 | ✅ | `test_sender_filter_finds_forwarded_mail` (mit und ohne Suchtext; direkte Mail weiter gefunden) |
| AK-17 | ✅ | `test_user_terms_are_searched_additionally`, `test_no_additional_search_when_the_llm_kept_the_terms` |
| AK-18 | ✅ | alle Tests grün: `alice-chat-stream` 552, `alice-search-tools` 86 (3 übersprungen: Live-Weaviate); eine Erwartung in `test_archive_tools.py` angepasst (Quellenzeile, siehe `design.md` §2); Tool-Schemas unverändert (`golden_tool_schema.json`) |
| AK-19 bis AK-21 | ⏳ | Live-Test des Menschen nach dem Deploy |

EC-1 bis EC-7: EC-1, EC-4, EC-5, EC-6 (10 Belege + Gesamtzahl, Kürzung unverändert), EC-7 durch Tests oben abgedeckt; EC-2 über die unveränderte PROJ-134-Logik (Quellenzeile wird danach angehängt); EC-3 über `needs_search` (Mischfall in `OWN_DATA`).

**Offene Punkte:** Die Akzent-Suche nutzt Hybrid-Suche mit zwei Varianten (ein zusätzlicher Weaviate-Aufruf nur bei Suchtexten mit Akzent/Umlaut) — die Wirkung auf den echten Index zeigt erst der Live-Test (AK-19, Mail-Quote).
