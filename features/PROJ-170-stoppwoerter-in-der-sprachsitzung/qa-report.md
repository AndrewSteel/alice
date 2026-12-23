# PROJ-170: QA-Bericht

Getestet mit `tests/test_stop_phrases.py` (Wyoming-Handler mit Attrappen für STT, Pipeline, Sprechererkennung); Gesamtlauf Gateway: 364 bestanden, 1 übersprungen.

| AK | Ergebnis | Beleg |
|----|----------|-------|
| AK-1 | ✅ | `test_followup_stop_word_ends_session`: kein Agent-Aufruf, keine Ausgabe, Sitzung endet |
| AK-2 | ✅ | `test_first_turn_stop_word` |
| AK-3 | ✅ | `test_sentences_remain_requests` („Halt die Heizung…", „Stopp den Timer…") |
| AK-4 | ✅ | `test_normalisation` |
| AK-5 | ✅ | Timer-Bestätigung wird im Code vor der Stoppwort-Prüfung behandelt und beendet die Sitzung; bestehende PROJ-85-Tests grün |
| AK-6 | ✅ | Einlernen wird vor der Prüfung behandelt (`continue`); bestehende PROJ-103-Tests grün |
| AK-7 | ✅ | genau eine Log-Zeile (Test prüft Anzahl, Turn, Text, Gerät) |
| AK-8 | ✅ | Liste per Konfigurationsdatei, einmal beim Start geladen (`test_get_stop_filter_uses_loader`) |
| AK-9 | ✅ | `test_example_list_content` |
| AK-10 | ✅ | `test_missing_or_empty_list_warns_and_matches_nothing` |
| AK-11 | ✅ | `test_unknown_speaker_also_ends`, `test_known_speaker_also_ends` |
| AK-12 | ✅ | WebApp-Code nicht berührt |
| AK-13/14 | ⏳ | Live-Test am Gerät nach Deploy (Mensch) |

Sicherheit: keine neuen Endpunkte, keine Zugangsdaten. Offene Bugs: keine.
