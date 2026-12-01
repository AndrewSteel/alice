# QA-Bericht: PROJ-128 Such-Tools als Service (#29)

**Spec:** [spec.md](spec.md) · **Design:** [design.md](design.md)
**Getestet am:** 2026-12-01

## Ergebnis
**Produktionsreif:** Ja, mit den Live-Tests nach dem Deploy (AK-59–61, Mensch)
- Akzeptanzkriterien: 58 von 58 in der Factory prüfbaren bestanden; AK-59–61 sind Live-Tests nach dem Deploy
- Bugs: Critical 0 · High 0 · Medium 0 · Low 0 (zwei Hinweise unten)

## Testumgebung
- `scripts/test-services.sh alice-search-tools` (neuer Dienst): Zugriff, Parameter, Suche, Details, strukturierte Abfragen, HTTP (Vorschaubild). **Wegwerf-PostgreSQL mit dem Schema aus `sql/init-schema.sql`**, Weaviate und Register als Attrappen mit derselben Schnittstelle (Fehler einspielbar), Test-Markdowns im Test.
- **Gegen echtes Wegwerf-Weaviate 1.33** (`tests/test_weaviate_live.py`, Collections aus `schemas/*-chunk.json` mit `vectorizer: none`, Test-Vektoren): Filter, Hybridsuche, Sortierung (Undatierte zuletzt), Zählung, `NotEqual` bei fehlender Kategorie, Teilstring-Suche; **AK-58**: 500 Dokumente / 5.510 Chunks, 100 Suchen nacheinander, 95. Perzentil unter 1,5 s; Zeitgrenze 0,1 ms → `search_unavailable`. Läuft mit `TEST_WEAVIATE_URL`, im Pflicht-Check `service-tests` übersprungen (dort startet kein Weaviate); lokal bestanden (85 Tests insgesamt).
- `scripts/test-services.sh alice-chat-stream`: 429 Tests; neu `test_archive_tools.py` (gemocktes LLM, fünf Archiv-Tools in einer Runde, kein n8n-Webhook, `vision_results`, kompakte Historie, Dienstausfall, Gast), umgeschrieben `test_extract_vision_results.py` und `test_archive_access.py`, entfernt `test_mail_tools.py` (`get_email_body` gibt es nicht mehr).
- `scripts/test-containers.sh alice-search-tools alice-chat-stream`: Images gebaut, Healthchecks gesund; Rauchtest des neuen Dienstes: Rollenprüfung gegen die echte Datenbank, Fehlerpfad bei fehlenden Collections, strukturierte Abfrage, Parameterfehler, Vorschaubild 401/403/200/404.
- Migration `2026-12-01_PROJ-128_search_tools.sql` zweimal angewendet (idempotent), `tools_allowed` der Vorlage `haushalt` geprüft.
- Frontend: `npx tsc --noEmit`, `npm run build`.
- `workflows/` unverändert (AK-50).

## Akzeptanzkriterien
| AK | Ergebnis | Nachweis |
|---|---|---|
| AK-1 | ✅ | Chat `test_guest_gets_no_tools_and_denied_call_makes_no_request`, `test_archive_access` |
| AK-2 | ✅ | Dienst `test_guest_gets_access_denied_without_content` (alle 10 Tools, keine Weaviate-Abfrage) |
| AK-3 | ✅ | `test_role_is_read_from_database_not_from_token` (Rolle nur aus `alice.users`; Vorschaubild: JWT-Claim `haushalt` bei DB-Rolle `guest` → 403) |
| AK-4 | ✅ | `test_database_failure_denies_access`, `test_thumbnail_database_failure_is_forbidden` |
| AK-5 | ✅ | `test_thumbnail_requires_login_and_role` (401 / 403 / JPEG), Container-Rauchtest |
| AK-6 | ✅ | `test_document_hit_with_page_and_fields`; live `test_document_search_and_filters_live` |
| AK-7 | ✅ | `test_one_hit_per_source_with_at_most_three_passages` |
| AK-8 | ✅ | `test_limit_counts_sources_and_more_available` |
| AK-9 | ✅ | `test_filter_only_list_is_sorted_with_exact_total` |
| AK-10 | ✅ | `test_document_filters` (mit und ohne Suchbegriff) |
| AK-11 | ✅ | `test_sort_by_date_undated_last` |
| AK-12 | ✅ | `test_attachment_carries_mail_id_and_spam_attachments_are_hidden` |
| AK-13 | ✅ | `test_deleted_source_never_in_hits` |
| AK-14 | ✅ | `test_mail_hit_fields` |
| AK-15 | ✅ | `test_spam_excluded_unless_asked`; live `test_mail_and_image_live` |
| AK-16 | ✅ | `test_attachment_carries_mail_id_…` (Suche), `test_spam_attachments_not_counted_unless_included` (strukturiert) |
| AK-17 | ✅ | `test_mail_filters`, `test_mail_list_sorted_by_date` |
| AK-18 | ✅ | `test_spam_excluded_unless_asked`; live (Weaviate `NotEqual` schließt Mails ohne Kategorie ein) |
| AK-19 | ✅ | `test_image_location_substring`; live |
| AK-20 | ✅ | `test_image_content_search_without_place_or_time` |
| AK-21 | ✅ | `test_image_place_and_time_sorted_descending_with_exact_total` |
| AK-22 | ✅ | `test_image_default_limit_from_user_settings` (8 / 5 / explizit 3) |
| AK-23 | ✅ | `test_image_content_search_without_place_or_time` (Abschnitt „Text im Bild“) |
| AK-24 | ✅ | `test_invoice_details_with_items_pages_and_text` |
| AK-25 | ✅ | `test_long_document_is_cut_at_a_boundary_and_reports_pages` (40 Seiten, Kürzung, nicht gelieferte Seiten) |
| AK-26 | ✅ | `test_page_range` (7–9), `test_page_selection_is_also_limited` |
| AK-27 | ✅ | `test_mail_details_without_imap` (kein Mailserver-Client im Dienst) |
| AK-28 | ✅ | `test_attachment_details_name_parent_mail` |
| AK-29 | ✅ | `test_image_details` |
| AK-30 | ✅ | `test_hand_correction_is_delivered_as_is` |
| AK-31 | ✅ | `test_unknown_and_deleted_sources` (alte UUID → `not_found`, gelöscht → `deleted`) |
| AK-32 | ✅ | `test_sum_counts_every_booking_once_and_is_exact` (−150.30 bzw. −200.40 mit Dubletten, Dezimal) |
| AK-33 | ✅ | `test_group_by_month_with_sum_count_average` |
| AK-34 | ✅ | `test_currencies_are_never_added` |
| AK-35 | ✅ | `test_booking_filters_and_source_id` |
| AK-36 | ✅ | `test_statements_per_account` |
| AK-37 | ✅ | `test_invoices_with_item_text` |
| AK-38 | ✅ | `test_contract_monthly_costs_of_running_contracts` |
| AK-39 | ✅ | `test_securities` |
| AK-40 | ✅ | `test_document_counts` |
| AK-41 | ✅ | `test_list_limit_and_summary_covers_everything` |
| AK-42 | ✅ | `test_backlog_note_per_kind` (Dokumente, Mails, Bilder) |
| AK-43 | ✅ | `test_database_backlog_note` |
| AK-44 | ✅ | `test_weaviate_down_is_an_error_not_an_empty_list`; live Zeitgrenze |
| AK-45 | ✅ | `test_database_down_still_gives_head_and_text`, `test_database_down_is_an_error` |
| AK-46 | ✅ | `test_invalid_parameters_name_parameter_and_value` (10 Fälle) |
| AK-47 | ✅ | `test_locked_markdown_gives_register_and_index_state` |
| AK-48 | ✅ | `test_tools_do_not_write` (Zeilen- und Objektzahlen unverändert), `test_store_connection_is_read_only` (Verbindung `default_transaction_read_only`) |
| AK-49 | ✅ | Chat `test_every_archive_tool_goes_to_the_new_service` |
| AK-50 | ✅ | Chat `test_no_leftovers_of_the_n8n_search_tools`; `git diff` auf `workflows/` leer |
| AK-51 | ✅ | bestehende Chat-Tests (429) grün |
| AK-52 | ✅ | Chat `test_vision_results_event_has_source_id_and_page`, `test_extract_vision_results` |
| AK-53 | ✅ | Chat `test_result_is_stored_compactly` |
| AK-54 | ✅ | `ThumbnailImage` lädt neue Treffer über `/api/search/thumbnail/<id>` (Build + Typprüfung; Sichtprüfung siehe Abnahme) |
| AK-55 | ✅ | Karte zeigt „S. 7“ bzw. „p. 7“ (`vision.card.pageType.*` in `de.ts` und `en.ts`) |
| AK-56 | ✅ | Fehler/404 → neutraler Platzhalter (bestehender Zweig der Komponente) |
| AK-57 | ✅ | Alte Treffer mit `uuid` laden weiter über `/api/dms/thumbnail/<uuid>` |
| AK-58 | ✅ | live `test_performance_and_timeout_live` |
| AK-59–61 | ⏳ | Live-Tests nach dem Deploy (Mensch) |

## Hinweise
- **Vektor-Hälfte der Hybridsuche** ist nur mit Test-Vektoren geprüft (kein Textvektorisierer in der Factory); Gewichtung `SEARCH_HYBRID_ALPHA` (Standard 0,5) im Live-Test am Index feinjustieren.
- **Zählung ohne Suchbegriff bei Mails/Bildern** kommt aus Weaviate; Chunks einer eben gelöschten Quelle können sie bis zur Löschung im Index um wenige Einheiten erhöhen (Treffer selbst werden gegen das Register gefiltert). Dokumente zählt PostgreSQL exakt.
- Strukturierte Abfragen brauchen zur Spam-Anhang-Regel Weaviate (Spam-Mail-ids). Ist Weaviate aus, antworten sie mit `search_unavailable` statt mit stillschweigend falschen Summen; mit `include_spam_attachments=true` laufen sie rein auf PostgreSQL.
