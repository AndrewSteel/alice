# PROJ-169: QA-Report

Lokal geprüft, 2026-12-22. Für die Firmware gibt es keine automatischen Tests; ESPHome ist auf dem Entwicklungsrechner nicht installiert, die Firmware ist noch nicht kompiliert.

| Kriterium | Ergebnis | Nachweis |
|---|---|---|
| AK-1 Höchstdauer ab erster Sprache, dann Verarbeitung | ✅ Code-Review | `loop()`, Zweig `max_utterance_ms_` ruft `end_utterance_()` (AudioStop wie bei Satzende) |
| AK-2 Überlegen kostet keine Sprechzeit | ✅ Code-Review | Uhr startet mit `speech_start_ms_` (erster Sprach-Frame), nicht mit `utterance_start_ms_` |
| AK-3, AK-4 4 s ohne Sprache, erster Turn und Folgefrage | ✅ Code-Review | unveränderter Zweig `!speech_seen_` mit `listen_timeout_ms_`; Folgefrage startet über `rearm_when_drained_()` → `begin_utterance_()` |
| AK-5 Dauerlärm endet spätestens nach 15 s | ✅ Code-Review | Lärm über der Schwelle setzt `speech_seen_` sofort; unter der Schwelle endet die Sitzung nach 4 s |
| AK-6 Vorgaben 4 s / 15 s | ✅ | `__init__.py` (Defaults 4000/15000) und Member-Defaults in `wyoming_satellite.h`; Python-Syntax geprüft |
| AK-7 Werte pro Gerät einstellbar | ✅ | zwei getrennte Schema-Optionen mit Settern |
| AK-8 Beispielkonfiguration und README | ✅ | `espHome.example.yaml`, `README.md`, `components/wyoming_satellite/README.md`; YAML geparst (4000/15000) |
| AK-9 Satzende unverändert | ✅ Code-Review | Zweig `silence_ms_` unverändert und vor der Höchstdauer geprüft |
| Kompilieren | ✅ | ESPHome 2026.12.2, Paket 26.9.0, `esphome compile` „Successfully compiled program.“ (2026-12-22) |
| AK-10 Satz über 6 s (Live) | ✅ | Büro 11,7 s, ganzer Satz bei Whisper |
| AK-11 still nach 4 s (Live) | ✅ | Büro und Küche, nach dem Wake-Word und vor der Folgefrage |
| AK-12 Nachlernen am Gerät (Live) | ✅ | Küche, Probesatz 0,760, gespeichert |
| Melodie nach Antwort gleich (Live) | ✅ | nach Fix `8f2a508`, Nutzer bestätigt |

## Fehler
- Behoben: Wake-Word-Melodie nach der ersten Antwort zu tief (ESPHome 2026.12, Bittiefe des Mixers), Fix `8f2a508`.
- Offen, außerhalb des Umfangs: Melodie wird als Sprache gewertet, Aufnahme endet zu früh → PROJ-171.
