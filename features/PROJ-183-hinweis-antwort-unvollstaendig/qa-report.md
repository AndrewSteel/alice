# PROJ-183: Testbericht

Stand: Bau-Phase, automatisierte Tests (Wegwerf-Postgres, Fake-Weaviate/-Register, Test-Wiki, gemocktes Modell).

| AK | Ergebnis | Nachweis |
|----|----------|----------|
| AK-1 | ✅ | `test_fit_unchanged_when_it_fits`, `test_limit_search_documents` (kleines Ergebnis ohne `texts_shortened`/`_meta`) |
| AK-2, AK-3 | ✅ | `test_limit_search_documents`, `test_limit_search_emails` (20 Treffer, im Limit, kein `incomplete`) |
| AK-4, AK-5 | ✅ | `test_fit_shortens_texts_equally_then_drops_weakest`, `test_limit_search_documents_drops_whole_hits_last` |
| AK-6 | ✅ | `test_limit_wiki_search` |
| AK-7 | ✅ | `test_limit_wiki_read_page` |
| AK-8, AK-9 | ✅ | `test_limit_get_source_details`, `..._long_text_only_text_is_cut` |
| AK-10 bis AK-12 | ✅ | `test_limit_query_*` (Buchungen, Rechnungen mit `item`, Gruppen: älteste Monate zuerst, Summen bleiben) |
| AK-13 bis AK-21 | ✅ | `test_incomplete_notice.py` (Zahlen, Sprache/Web, `mehr als`, Wegfall bei späterem vollständigem Ergebnis, ein Hinweis ohne Zahlen bei mehreren) |
| AK-22 bis AK-24 | ✅ | `test_images_web_all_cards_no_notice_and_voice_notice`, `test_documents_keep_all_cards_and_still_get_the_notice` |
| AK-25, AK-26 | ✅ | `test_tool_limits.py` (Registry gegen `LIMIT_PROOFS`/`EXEMPT`) |
| AK-27 | ✅ | `.claude/rules/backend.md`, Abschnitt „Agent tools" |
| AK-28 | ✅ | `test_fallback_cut_in_the_agent_logs_tool_and_size` |
| AK-29 | ✅ | alle Suites von alice-agent, alice-search-tools, alice-wiki-view grün |
| AK-30 bis AK-33 | – | Live-Tests nach Deploy (Mensch) |

Nicht live geprüft: echtes Weaviate/Postgres-Datenvolumen, echtes Modell. Keine kritischen oder hohen Fehler gefunden.
