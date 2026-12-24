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
| AK-13 Stop bei langer Antwort (Live) | ✅ | Büro (Log 2026-12-23/24): 3× `Detected 'Stop'` während der Ausgabe (nach 11 s, 85 s und 4,5 min), jeweils sofort `stop()` → `Session ended`, danach „Hey Jarvis“ normal. Küche OK (Nutzer). „Stop“ und „Stopp“ greifen beide, aber nicht immer beim ersten Versuch (10:02:53: erster Versuch vom VAD geblockt, 2,7 s später erkannt) |
| AK-14 Stop beim Denken (Live) | ✅ Nutzer | Am Gerät funktioniert (Nutzer). Im Log nicht als eigene Phase sichtbar: die Denkphasen bis zur ersten Ausgabe dauerten nur 1,1–1,5 s. Vermutlich lag der Test nach einer Zwischenansage („Moment …“): ab deren `audio-start` gilt die Sitzung bis zum `audio-stop` als Ausgabe, obwohl Alice noch rechnet (z. B. 4,5 min ab 09:58:24). Beide Phasen sind derselbe Zustand `AWAIT_RESPONSE` |
| AK-15 Hey Jarvis während der Ausgabe (Live) | ✅ | Büro 09:54:40: Abbruch nach 7 s Ausgabe, neue Sitzung 0,3 s später, Frage beantwortet; Wake-Melodie danach normal (Nutzer) |
| AK-16 Fehlauslösungen ≤ 1/10 pro Gerät (Live) | ✅ | Büro: 17 Antworten ohne Zutun vollständig, 4 davon ≥ 10 s (eine 85 s), 0 ungewollte Abbrüche. Küche: keine (Nutzer). Knapp: 09:57:30 sagte das Stop-Modell während einer 19-s-Antwort 7× „Stop“ voraus, der VAD des Modells blockte |
| AK-17 Timer-Stop (Live) | ✅ keine Verschlechterung | Paket-Timer nicht getestet (Zweig läuft über die unveränderte Paket-Logik). Alice-Timer (PROJ-85, klingeln über den Media Player) lassen sich per „Stop“ nicht beenden, wie vorher; Bestätigung weiter per Wake-Word. Wird nicht weiter verfolgt (Nutzer, 2026-12-24) |
