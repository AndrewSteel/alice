# QA-Bericht: PROJ-176 Prüfbedarf in der ETL-Status-Ansicht

**Stand:** 2026-12-29 · **Ergebnis:** bestanden, keine kritischen oder hohen Fehler

## Automatische Tests
- `scripts/test-services.sh alice-etl-status`: 65 Tests grün, davon 20 neue in `tests/test_review.py` (Wegwerf-PostgreSQL mit `sql/init-schema.sql`).
- `npx tsc --noEmit` und `npm run build`: grün.

## Akzeptanzkriterien
| AK | Ergebnis | Nachweis |
|---|---|---|
| AK-1, 2 | ✅ | `test_counts_per_flag_including_zero`; Reiter mit Anzahl im Browser (Attrappe) |
| AK-3, 4 | ✅ | `test_list_sort_search_filter_and_two_flags` (Kurzangabe im Browser geprüft) |
| AK-5 | ✅ | `test_paging_120` |
| AK-6 | ✅ | Suche nach Titelteil und `id` im selben Test |
| AK-7 | ✅ | zwei Merker → zwei Zeilen, Gesamtzahl 4 |
| AK-8 | ✅ | `test_deleted_source_not_counted` |
| AK-9 | ✅ | `test_settlement_without_transaction_only_with_database_done` (done / pending / running / failed) |
| AK-10, 11, 12, 13 | ✅ | `test_detail_values` (850 / 900 / 50), `test_detail_amount_mismatch_and_missing`, Browser: „nicht erkannt“ |
| AK-14 | ✅ | Browser (Attrappe): Quellenpanel öffnet über dem Detail, nach Schließen sind Detail und Liste unverändert |
| AK-15–18 | ✅ | `test_check_uncheck_event_and_untouched_data` |
| AK-19–21 | ✅ | `test_check_survives_rewrite_and_expires_on_change`, `test_classification_check_ignores_confidence_but_not_type`, `test_summary_changes_reopen` |
| AK-22 | ✅ | Merker entfällt → in keinem Filter (`status=all`) |
| AK-23 | ✅ | Dokumentdaten und Stufen nach Abhaken/Zurücknehmen unverändert |
| AK-24 | ✅ | Kachel zeigt `review.open`, Klick öffnet `/etl#review` (Browser, Attrappe) |
| AK-25 | ✅ | Ampel liest `review` nicht (`traffic_light` unverändert); State-Test mit offenen Merkern |
| AK-26 | ✅ | `test_access`: haushalt/guest 403, ohne Token 401, nichts geschrieben |
| AK-27 | ✅ | Deutsch und Englisch im Browser, Beträge und Datum nach Sprache formatiert, keine Merkernamen sichtbar |
| AK-28 | ✅ | 375 px: kein horizontales Scrollen in Liste und Detail |
| AK-29 | ✅ | `test_load_60000_sources_5000_flags`: Zahlen, Seite, Filter, Suche je < 1 s |
| AK-30 | ⏳ | Live-Test nach Deploy (Deploy-Schritte im PR) |

## Edge Cases
EC-1 (Leerzustand „Kein Prüfbedarf“) ✅ Browser · EC-2 (Wert geändert → 409, Ansicht lädt neu) ✅ Test · EC-3 (zweiter Aufruf ohne Fehler, ohne zweites Ereignis) ✅ Test · EC-4 („Differenz nicht bestimmbar“) ✅ Test + Anzeige · EC-5/6 (Merker/Quelle kehrt zurück, Häkchen gilt) ✅ Test (Quelle: Häkchen hängt nicht an `deleted`) · EC-7/8/9 durch bestehende Mechanik (Banner, Fehlerzustand im Panel, Auto-Refresh mit gleichem Schlüssel) ✅ Codeprüfung.

## Nicht live geprüft
Echte Daten, nginx-Route, echtes JWT: Browser-Prüfung lief gegen eine Attrappe des Status-Dienstes (`page.route`). Screenshots wurden nicht hochgeladen, weil `factory-screenshot` nur echte URLs ohne Anmeldung aufruft.

## Sicherheit
Alle Routen hinter `admin` (Rolle aus der DB je Anfrage); Parameter über Muster/Literal validiert; SQL nur mit Platzhaltern, Suchtext maskiert; Titel und Zusammenfassung werden als Text gerendert.

## Befunde
Keine offenen.
