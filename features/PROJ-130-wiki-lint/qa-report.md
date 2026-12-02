# QA-Bericht: PROJ-130 Wiki-Lint nächtlich

**Stand:** 2026-12-02 · **Ergebnis:** bestanden, keine kritischen oder hohen Fehler

Getestet gegen das echte Register (Wegwerf-PostgreSQL, temporäres Git-Repo) und einen Fake-Gateway-Server (`docker/compose/automations/alice-wiki-ingest/tests/test_lint.py`, 35 neue Tests; gesamt 99 grün).

| AK | Ergebnis | Test |
|---|---|---|
| AK-1, 2, 3 | ✅ | `test_scheduler_starts_at_the_planned_time`, `test_no_second_run_and_single_trigger` |
| AK-4, 5, 6, 7 | ✅ | `test_groups_contain_changed_pages_only_and_first_run`, `test_budget_and_continuation`, `test_rebuild_from_wiki_only_mechanical` |
| AK-8 – 12 | ✅ | `test_broken_links_sources_and_sources_field`, `test_index_and_empty_pages` |
| AK-13 – 18 | ✅ | `test_merge_by_ident`, `test_merge_equal_sources_keeps_older_and_three_pages`, `test_ingest_after_merge_extends_remaining_page` |
| AK-19 | ✅ | `test_broken_pages_are_not_touched` |
| AK-20 | ✅ | 20.000 generierte Seiten: Einlesen + mechanischer Teil ≈ 13 s (Grenze 10 min); Commit über das Register nicht mitgemessen (Fake) |
| AK-21 – 29 | ✅ | `test_contradiction_*`, `test_outdated_marked`, `test_crossref_*`, `test_rule_breaking_answers_are_discarded` (8 Varianten), `test_already_marked_*`, `test_gateway_call_properties_and_language` |
| AK-30 – 35 | ✅ | `test_commits_and_files`, `test_duplicate_suspicion_and_cleanup_after_source_fix`, `test_report_without_work_and_not_a_page`, `test_status_survives_restart` |
| AK-36, 38, 39, 40 | ✅ | `test_commits_and_files`, `test_ingest_removed_statement_meanwhile`, `test_crash_while_writing_a_group_leaves_no_partial_commit` |
| AK-37 | ✅ (Konstruktion) | Beide Schreiber nutzen denselben Lock und wenden auf den aktuellen Stand an; durch AK-38-Test und die Ingest-Tests abgedeckt, kein eigener Test mit echter Parallelität |
| AK-41, 42, 43 | ✅ | `test_gateway_down_*`, `test_schema_empty_*`, `test_register_unavailable_*` |
| AK-44 | ✅ | `test_no_nginx_route_to_the_wiki_service` |
| AK-45 – 47 | offen | Live-Tests nach dem Deploy (Mensch) |

## Sicherheit
- Keine nginx-Route, Schnittstelle nur im Docker-Netz; keine Zugangsdaten im Code (neue Variablen nur als Platzhalter in `.env.example`).
- Neue Tabellen mit Row Level Security und Policies (wie `alice.wiki_state`); der Lint liest `alice.sources` nur.
- Schreibt nur unter `wiki/` (Register prüft den Pfad); `SCHEMA.md` und Quell-Markdowns werden nie angefasst.

## Bekannte Grenzen
- Dubletten-Verdacht ist heuristisch (Wortmengen, Kürzel); bei sehr großen Wikis auf 200 Einträge begrenzt (`WIKI_LINT_MAX_SUSPECTS`).
- „Ältere Seite“ = Seite mit der ältesten Quelle (siehe design.md).
