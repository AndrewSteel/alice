# PROJ-173: QA-Report

Geprüft in der Factory (Wegwerf-PostgreSQL, temporäres Git-Repo, gemocktes LLM). Alle Daten synthetisch.

| Kriterium | Ergebnis | Nachweis |
|---|---|---|
| AK-1 Felder und Aktionen | ✅ | `alice-document-classify/tests/test_settlement.py::test_actions_and_new_fields` |
| AK-2 Ausschüttung = `dividend` | ✅ | `test_distribution_is_dividend` |
| AK-3 Fremdwährung | ✅ | `test_foreign_currency` |
| AK-4 Gebühren | ✅ | `test_fees` |
| AK-5, AK-6 fehlende Werte, ungültige ISIN | ✅ | `test_missing_values_stay_null` |
| AK-7 andere Typen ohne neue Felder | ✅ | `test_other_types_without_security_fields` |
| AK-8–AK-13 Rechenprobe, Toleranz | ✅ | `test_check_ok_and_mismatch`, `test_dividend_check`, `test_check_not_possible_without_value`, `test_tolerance`, `test_tolerance_setting` |
| AK-14, AK-24 Zeilen, Typen, Merker | ✅ | `alice-document-database/tests/test_finance.py::test_buy_rows` |
| AK-15, AK-16 Depot, Wertpapier, Stammdaten | ✅ | `test_depots_instruments_and_master_data` |
| AK-17 Pflichtfelder | ✅ | `test_required_fields_missing` |
| AK-18, AK-19 Dividende, Wiederanlage, `distribution` | ✅ | `test_dividend_reinvest_distribution` |
| AK-20–AK-22 Hand-Korrektur, Löschen, Typwechsel | ✅ | `test_hand_correction_delete_and_type_change` |
| AK-23 Atomarität | ✅ | `test_atomic_on_error` |
| AK-25–AK-29 Dubletten | ✅ | `test_duplicates`, `test_no_duplicate_without_order_or_different_keys`, `test_resolve_duplicates` |
| AK-30–AK-33, AK-35–AK-37 Storno | ✅ | `test_cancellation_any_order`, `test_unmatched_correction_and_two_stornos`, `test_cancel_hand_correction`, `test_resolve_*` |
| AK-34 Korrekturabrechnung | ✅ | `test_unmatched_correction_and_two_stornos` |
| AK-38, AK-39, AK-41 Neuaufbau | ✅ | `test_targeted_rebuild`; das Erhalten von `manual`-Feldern leistet die Registry (PROJ-118, dort getestet) |
| AK-40 alte Abrechnung ohne neue Felder | ✅ | `test_required_fields_missing`, `test_convert_finance` |
| EC-3, EC-4, EC-5, EC-10 | ✅ | `test_buy_rows`, `test_cancel_dividend`, `test_depots_instruments_and_master_data`, `test_same_source_twice_is_identical` |
| AK-47, AK-48 Steuern getrennt, Vorzeichen | ✅ | `test_taxes_apart_from_fees` |
| AK-49–AK-51 Fremdwährung älteres Layout, Vorabpauschale, Storno-Zeile | ✅ | `test_old_layout_dividend_and_advance_lump_sum` (Mock-LLM; Prompt-Verhalten nicht live geprüft) |
| AK-52–AK-55 Brutto-Währung, Endbetrag-Probe | ✅ | `test_gross_currency_mismatch`, `test_final_amount_check` |
| AK-56, AK-57 Steuer-Zeilen, Vorabpauschale in den Finanzdaten | ✅ | `test_taxes_and_advance_lump_sum` |
| AK-30–AK-37 Storno über stornierte Auftragsnummer (angepasst) | ✅ | `test_cancellation_any_order`, `test_unmatched_correction_and_two_stornos`, `test_cancel_hand_correction`, `test_cancel_dividend`, `test_resolve_*` |
| AK-42–AK-46, AK-58 Live-Tests nach Deploy | ⏳ offen | erst nach Deploy mit echten Daten möglich |

Nicht live geprüft: echtes LLM (Prompt-Zuordnung der Bezeichnungen), echte Abrechnungen, Vergleich mit der alten Finanz-Datenbank.

Sicherheit: keine neuen Endpunkte, keine Zugangsdaten, Tabellen mit RLS wie die übrigen `doc_*`-Tabellen; SQL nur mit Parametern.

## Überarbeitung 2026-12-28 (Betrag der Vorabpauschale, einbehaltene Steuern)
Service-Tests `alice-document-classify`: 152 bestanden.

| Kriterium | Ergebnis | Test |
|---|---|---|
| AK-59, AK-60 Betrag aus dem Text statt LLM | ✅ | `test_advance_lump_sum_llm_wrong` |
| AK-61 Schreibweisen, Tausenderpunkt, Betrag in Folgezeile, 0,00 | ✅ | `test_advance_lump_sum_from_text` |
| AK-62 Zeile fehlt | ✅ | `test_advance_lump_sum_line_missing` |
| AK-63 ungedruckte Steuern verworfen, Steuerangaben hinter dem Endbetrag | ✅ | `test_unprinted_taxes_dropped` |
| AK-64, AK-65 gedruckte Steuern bleiben, je Art | ✅ | `test_printed_taxes_always_kept` |
| AK-66, AK-67 Obergrenze | ✅ | `test_advance_lump_sum_upper_limit` |
| EC-13 Hand-Korrektur | ✅ | `test_advance_lump_sum_manual_kept`, `test_taxes_manual_kept` |
| EC-14, EC-15 erste Seite, Steuer 0,00 | ✅ | `test_unprinted_taxes_dropped` |
| AK-68, AK-69 Live-Tests nach Deploy | ⏳ offen | erst nach Deploy und Neuaufbau mit echten Daten möglich |

Nicht live geprüft: echte Abrechnungstexte (Zeilenlayout wird mit synthetischen Texten nachgestellt).
