# PROJ-157: QA-Bericht

Getestet mit pytest (CPU, Fake-STT, gemockte Sprecher-Erkennung): `tests/test_hallucination_filter.py`, 19 Tests grün.

| AK | Ergebnis | Beleg |
|----|----------|-------|
| AK-1/2 | ✅ | `test_followup_phrase_without_speaker_is_dropped`: kein Agent-Aufruf, keine Ausgabe, Sitzung endet (3. Turn wird nicht verarbeitet) |
| AK-3 | ✅ | `test_followup_phrase_with_known_speaker_goes_on` |
| AK-4 | ✅ | `test_first_turn_never_dropped` |
| AK-5/6 | ✅ | `test_followup_unknown_or_partial_text_goes_on`, `test_partial_match_does_not_count` |
| AK-7/8 | ✅ | `test_normalized_match_variants`, `test_match_across_languages_and_eszett` |
| AK-9 | ✅ | `test_loader_valid`, `test_loader_example_file_has_start_list` |
| AK-10 | ✅ | `test_loader_fallback` (fehlt, leer, ungültig; Warnung im Log) |
| AK-11 | ✅ | Datei wird beim Start geladen, kein Image-Neubau nötig (Config-Volume) |
| AK-12 | ✅ | Beispieldatei enthält 11 DE + 6 EN Phrasen |
| AK-13 | ✅ | Logzeile mit Sitzung, Gerät, Turn, Audiolänge, Ähnlichkeit, Text geprüft |
| AK-14/15 | ⏳ | Live-Test nach Deploy (Voice PE), nicht geprüft |

EC-1 (Timeout/keine Erkennung = nicht erkannt), EC-3/EC-4 (Timer-Ansage und Enrollment laufen im Code vor dem Check), EC-6 (Entscheidung pro Sitzung) durch Codestruktur abgedeckt.

Hinweis: Die bestehenden Tests `test_wyoming_transport.py` (6) und `test_config.py` (3) schlagen schon vor dieser Änderung fehl (veraltet: `Device(user_id=…)`, `run_turn`). Nicht angefasst. Die Gateway-Tests laufen nicht in `factory-verify` (`SKIP=alice-speech-gateway`).

Sicherheit: keine neuen Endpunkte, keine Zugangsdaten. Verworfener Text stammt aus der festen Liste.
