# PROJ-103: QA-Bericht

**Stand:** 2026-12-21, Factory-Lauf (Bau)

## Umfang der Prüfung
Automatische Tests im Gateway (ohne GPU, Audio-Hardware und Produktivsysteme; Fake-STT, Fake-TTS, gemockte Embeddings und Datenbank) und Typprüfung/Build der WebApp. Die Gateway-Tests laufen in der Factory-Prüfkette wegen eines bestehenden Installationskonflikts (speechbrain) nicht mit; sie wurden hier in einer eigenen Umgebung ohne speechbrain/torch ausgeführt (`pytest`, 178 Tests, davon 44 neu).

## Ergebnis nach Akzeptanzkriterium
| AK | Ergebnis | Nachweis |
|----|----------|----------|
| AK-1 Altbestand = WebApp-Proben | ✅ | `test_legacy_vectors_count_as_webapp` |
| AK-2 Nachlernen ersetzt nur Proben des Geräts | ✅ | `test_replace_only_own_source`, `test_happy_path_saves_device_samples` |
| AK-3 WebApp-Erneuerung ersetzt nur WebApp-Proben | ✅ | `test_replace_only_own_source` (Router ruft mit Quelle `webapp`) |
| AK-4 Fenster 2 min, Geräteliste | ✅ | `test_api_devices_and_start` |
| AK-5 403 ohne Berechtigung | ✅ | `test_api_forbidden_without_permission` (WebApp blendet Knopf aus) |
| AK-6 Ablauf am Gerät, 5 Sätze, Fortschritt | ✅ | `test_happy_path_saves_device_samples` |
| AK-7 Probesatz mit Werten, nicht gespeichert | ✅ | `test_happy_path…`, `test_result_shows_second_best_user` |
| AK-8 Abbruch speichert nichts | ✅ | `test_window_expiry_while_running`, `test_cancel_…`, `test_disconnect_aborts`, `test_api_cancel` (Gateway-Neustart: Speicher im Prozess) |
| AK-9 keine Anfrage an alice-agent | ✅ | Pipeline im Test löst bei Aufruf einen Fehler aus; anderes Gerät unberührt (`test_other_device_not_claimed`) |
| AK-10 Gerät belegt | ✅ | `test_second_user_gets_busy`, `test_api_busy` |
| AK-11 zu kurz / keine Sprache / 3 Fehlversuche | ✅ | `test_too_short_recording_is_repeated`, `test_three_failures…`, `test_no_speech_counts_as_failure` |
| AK-12 bis AK-16 Entscheidungsregel | ✅ | `test_speaker_decision.py` mit festen Vektoren |
| AK-14, AK-18 Schwelle pro Gerät, ungültige Werte | ✅ | `test_device_overrides_loaded`, `test_invalid_device_values_ignored_with_warning` |
| AK-17 PROJ-157 nutzt neue Entscheidung | ✅ | `test_hallucination_filter.py` (angepasst auf `Decision`) |
| AK-19 neue Proben ab nächster Sitzung | ✅ | Profile werden pro Sitzung neu geladen (Code, kein Neustart nötig) |
| AK-20 Logzeile pro Turn | ✅ | `test_decision_log_line` |
| AK-21 bis AK-24 Übersicht, Löschen pro Quelle, Admin, unbekanntes Gerät | ✅ | `test_summarize_with_unknown_device`, `test_api_samples_list_and_delete_one_source`, `test_remove_source_and_empty` |
| AK-25 Sprache / i18n | ✅ | `test_english_user_hears_english`, `test_enroll_texts_language_fallback`, `de.ts`/`en.ts` |
| AK-26 bis AK-28 Live-Tests | ⏳ nicht live geprüft | nach dem Deploy durch den Menschen (AK-28: Messwert in `design.md` eintragen) |
| AK-26 bis AK-28 Live-Tests (nach Deploy, 2026-12-22) | ✅ mit Einschränkung | AK-26: Sätze ab ca. 2,5 s 11/11, kurze Befehle unter 2 s nicht zuverlässig. AK-27: 0 von 5 fremden Stimmen/Radio/TV erkannt, dazu 5 Turns Fernsehton als Gast (0,10–0,14). AK-28: Küche **mit** eigenen Proben statt ohne, Schwelle 0,58: 8 von 10 (bei 0,75: 4 von 10), Details in `design.md` „Messwert AK-28“ |

## Nicht geprüft
- Echte Aufnahmen, Voice PE, Speaker-Modell (ECAPA) und TTS-Ausgabe am Gerät.
- Alle Tests der WebApp-Oberfläche sind Typprüfung und Build; Bedienung im Browser siehe PR (Screenshots mit gemockter API).

## Bekannte Altlast
9 Tests in `test_config.py` und `test_wyoming_transport.py` scheitern schon auf `dev` (veraltetes `Device(user_id=…)`), unabhängig von diesem Feature.

## Fehler
Keine kritischen oder hohen Fehler offen.
