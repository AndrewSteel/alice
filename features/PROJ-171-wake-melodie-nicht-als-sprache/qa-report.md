# PROJ-171: QA-Report

Lokal geprüft, 2026-12-22. Für die Firmware gibt es keine automatischen Tests.

| Kriterium | Ergebnis | Nachweis |
|---|---|---|
| AK-1 Log bei erster Sprache | ✅ | `a4a0636`, live im Büro: `First speech at +144 ms (rms 6985, threshold 3697)` |
| AK-2 kein Log ohne Sprache | ✅ | live: Aktivierungen 5 und 6 ohne Zeile, nur `Listen timeout` |
| AK-3 Ursache am Gerät bestätigt | ✅ | Büro, sechs Aktivierungen, siehe `design.md` |
| AK-4 keine Sprache während der Melodie, Audio geht weiter | ✅ Code-Review | `on_mic_data_()`: `send_event_` vor der Sprachprüfung, Prüfung nur bei `!wake_sound_gate_` |
| AK-5 Ende Melodie + 200 ms | ✅ Code-Review | `update_wake_sound_gate_()`, `last_announcing_ms_` + `wake_sound_tail_ms_` |
| AK-6 Obergrenze 2 s | ✅ Code-Review | gleiche Funktion, `wake_sound_max_ms_` ab `utterance_start_ms_` |
| AK-7 4 s ab Ende der Sperre | ✅ Code-Review | Zweig `Listen timeout` nutzt `listen_start_ms_`, nur ohne Sperre |
| AK-8 Sprechen in die Melodie | ✅ Code-Review | Audio läuft durch; Sprache zählt ab dem ersten Frame nach der Sperre |
| AK-9 Folgefrage ohne Sperre | ✅ Code-Review, live | `rearm_when_drained_()` setzt `wake_sound_gate_ = false` |
| AK-10 Vorgaben, Startlog | ✅ live (Küche) | Defaults 200/2000 in `__init__.py` und `.h`; generierter Code `set_wake_sound_tail_ms(200)`, `set_wake_sound_max_ms(2000)`, `set_media_player(external_media_player)` |
| AK-11 Beispielkonfiguration, README | ✅ | `espHome.example.yaml`, `README.md`, `components/wyoming_satellite/README.md` |
| AK-12 Log beim Ende der Sperre | ✅ Code-Review | `Wake sound gate off at +<ms> ms (<Grund>)` |
| Kompilieren | ✅ | ESPHome 2026.12.2, Büro und Küche ohne Fehler; nur bekannte Warnungen (`%u`, Mikrofon-Callback) |
| AK-13 keine 1-s-Aufnahmen, 4 s nach der Melodie (Live) | ✅ | Büro: Sperre endet bei +860 ms, `Listen timeout` 4,01 s später. Küche: Sperre endet bei +847 ms, `Listen timeout` 4,01 s später. Keine Aufnahme von etwa 1 s mehr |
| AK-14 kurzer Satz und Nachlernen (Live) | ✅ | Büro: Sperre endet bei +651 bzw. +697 ms, erste Sprache bei +747 bzw. +705 ms, beide Male Antwort. Küche: Sperre endet bei +664 ms, erste Sprache bei +762 ms, Antwort. Nachlernen in der Küche: Sperre endet bei +678 ms, danach sechs Folgeaufnahmen ohne Sperre, Abschluss normal (Nutzer) |
