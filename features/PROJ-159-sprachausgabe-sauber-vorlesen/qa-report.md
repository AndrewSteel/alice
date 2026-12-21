# PROJ-159: Sprachausgabe sauber vorlesen — Testbericht

**Ergebnis:** bestanden (keine kritischen oder hohen Fehler). Getestet mit pytest im Speech-Gateway, ohne `alice-tts` und ohne
Netzwerk (reine Textfunktionen, Pipeline mit Attrappe für die Sprachausgabe).

| AK | Ergebnis | Test |
|---|---|---|
| AK-1 – AK-5, EC-9 | ✅ | `test_split` (je mit Token-Größe 1, 2, 3, 5 und ganz) |
| AK-6, AK-7 | ✅ | `test_split` (Abkürzungen, `usw.` vor Großbuchstabe) |
| AK-8, EC-8 | ✅ | `test_length_limit_splits_at_word_end` |
| AK-9, AK-10 | ✅ | `test_split`, `test_final_period_is_returned_by_flush` |
| AK-11 – AK-16, EC-3 | ✅ | `test_cleanup`, `test_code_fence_*` |
| AK-17 – AK-19, EC-4 | ✅ | `test_cleanup`, `test_unspeakable_sentence_is_skipped…`, `test_emoji_only_answer_is_silent…` |
| AK-20 | ✅ | bestehende Tests `test_client_error_event_raises` u. a. unverändert grün |
| AK-21 – AK-25 | ✅ | `test_german_table`, `test_english_table`, `test_other_language_…` |
| AK-26 | ✅ | feste Ansagen laufen nicht durch die Aufbereitung (bestehende Tests grün) |
| AK-27 | ✅ (Teil Phonon nur dokumentiert) | `test_replacement_is_idempotent`; Phonon siehe `design.md` |
| AK-28, AK-29 | ✅ | Aufbereitung nur in der gemeinsamen Pipeline vor `alice-tts` |
| AK-30 | ✅ | Logs: Debug mit Text, Info nur „skipped“ ohne Inhalt |
| AK-31 – AK-34 | ⏳ | Live-Test nach Deploy (Voice PE / WebApp), nicht in der Factory prüfbar |

**Hinweis:** 9 Tests (`test_config` Geräte-Zuordnung, `test_wyoming_transport`) schlugen in dieser Testumgebung schon vor der
Änderung fehl (Versionsunterschied der Bibliotheken); unverändert, nicht durch PROJ-159.

**Sicherheit:** Kein neuer Netzwerkzugang, keine neue Eingabe von außen außer dem LLM-Text. Reguläre Ausdrücke ohne
verschachtelte Wiederholung; Aufbereitung pro Satz im Mikrosekundenbereich. Keine Zugangsdaten.
