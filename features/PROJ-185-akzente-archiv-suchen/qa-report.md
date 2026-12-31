# PROJ-185: Testbericht

Stand: Bau-Phase, automatisierte Tests (Wegwerf-Postgres, Fake-Weaviate/-Register, Test-Wiki, Fake-Weaviate für die Umstellung).

| AK | Ergebnis | Nachweis |
|----|----------|----------|
| AK-1, AK-2 | ✅ | `test_location_filter_finds_both_spellings_with_same_total` (Stadt, Stadtteil, Land, mehrere Akzente) |
| AK-3 | ✅ | `test_document_filters_with_and_without_query` (Müller/Mueller/Muller, Tags, mit und ohne Suchtext) |
| AK-4 | ✅ | `test_mail_sender_and_recipient_filters`, `test_forwarded_mail_found_by_original_sender_in_other_spelling` |
| AK-5 | ✅ | `test_mail_sender_and_recipient_filters` (`to_matched`) |
| AK-6, AK-7 | ✅ | `test_text_search_finds_both_spellings_and_typed_first`; Wortvergleich über `text_fold` (Fake) |
| AK-8, AK-9 | ✅ | `test_structured_text_filters`, `test_sum_over_all_spellings_counts_both_documents` (150 / Anzahl 2, Belege) |
| AK-10 bis AK-12 | ✅ | `test_wiki_accents.py` (Titel, Alias, Text, mehrere Wörter, Hervorhebung, Rang) |
| AK-13 | ✅ | Ausgaben der Tests oben: Originalschreibweise |
| AK-14 | ✅ | `test_gast_and_deleted_unchanged`; bestehende Rechte-/Spam-Tests grün |
| AK-15 bis AK-17 | ✅ | `scripts/tests/test_accent_fold_migration.py` (füllt Bestand, Abbruch und Fortsetzung, zweiter Lauf ändert nichts); Anzahl der Chunks unverändert |
| AK-16 | ✅ | `test_legacy_flag_keeps_unmigrated_chunks_findable` |
| AK-18 | ✅ | Skript ruft nur Weaviate-REST auf; kein LLM, keine Markdown-Zugriffe (Code) |
| AK-19 | ✅ | `test_write_adds_folded_twins` |
| EC-1 bis EC-6 | ✅ | `test_accent_fold.py` (zerlegter Akzent, nicht-lateinisch, `%`/`_`, mehrere Wörter, einmal gezählt) |
| AK-20 bis AK-22 | – | Live-Tests nach Deploy (Mensch) |

Nicht live geprüft: echtes Weaviate (BM25 über `text_fold`, Laufzeit, Wirkung von PATCH auf den Vektor), `unaccent` in der
Produktiv-Datenbank, Antwortzeit AK-21. Keine kritischen oder hohen Fehler gefunden.
