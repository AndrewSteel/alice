# PROJ-172: QA-Report

Lokal geprüft, 2026-12-23. Für die Firmware gibt es keine automatischen Tests.

| Kriterium | Ergebnis | Nachweis |
|---|---|---|
| AK-1 Mikrofon an beim Denken | ✅ Code-Review | `end_utterance_()` stoppt das Mikrofon nur ohne `mic_during_output`; Stop-Modell an per `enable_stop_word_()` |
| AK-2 Mikrofon an bei der Ausgabe | ✅ Code-Review | gleicher Zustand `AWAIT_RESPONSE` bis zur Folgefrage |
| AK-3 Stop während Ausgabe | ✅ Code-Review | Handler-Zweig `is_responding()` → `wyoming_satellite.stop` → `stop()`/`finish_session_()` (Lautsprecher, Verbindung, Ring, Modell) |
| AK-4 Stop beim Denken | ✅ Code-Review | gleicher Zweig; Verbindung zu, keine spätere Ausgabe |
| AK-5 Hey Jarvis startet neue Sitzung | ✅ Code-Review | gleicher Zweig, dann Wake-Melodie, 300 ms, `wyoming_satellite.start` |
| AK-6 danach Wake-Word bereit, keine Folgefrage | ✅ Code-Review | `finish_session_()` → IDLE, Mikrofon läuft |
| AK-7 Stop-Modell nicht in der Folgefrage | ✅ Code-Review | `rearm_when_drained_()` → `disable_stop_word_()` |
| AK-8 Modell danach wie im Ruhezustand | ✅ Code-Review | nur selbst eingeschaltetes Modell wird abgeschaltet; siehe Grenze in `design.md` |
| AK-9 Timer-Klingeln wie heute | ✅ Code-Review | Zweig nur bei `timer_ringing` aus; sonst Paket-Kopie |
| AK-10 Abschalten per Einstellung | ✅ Code-Review | `mic_during_output: false` → alter Ablauf |
| AK-11 Beispielkonfiguration, README | ✅ | `espHome.example.yaml`, `README.md`, `components/wyoming_satellite/README.md` |
| AK-12 Build | ✅ | `esphome config` Büro ohne Fehler, Handler ersetzt (ein `voice_assistant.start`); `esphome compile` Büro und Küche ohne Fehler (ESPHome 2026.12.2), nur bekannte Warnung (Mikrofon-Callback) |
| AK-13 Stop bei langer Antwort (Live) | offen | nach dem Flashen |
| AK-14 Stop beim Denken (Live) | offen | |
| AK-15 Hey Jarvis während der Ausgabe (Live) | offen | |
| AK-16 Fehlauslösungen ≤ 1/10 pro Gerät (Live) | offen | |
| AK-17 Timer-Stop (Live) | offen | |
