# PROJ-169: Design

Lokal gebaut (nicht über die Software Factory, siehe Product Decisions in `spec.md`).

## Ansatz

Nur die Firmware-Komponente `devices/ha-voice-pe/components/wyoming_satellite/` ändert sich. Gateway und Agent bleiben unverändert.

- **Zwei getrennte Uhren statt einer:**
  - `listen_timeout_ms` (Vorgabe jetzt 4000, vorher 8000 in der Komponente, 6000 in den Geräten): Zählt ab Aufnahmebeginn, solange noch keine Sprache erkannt ist. Ohne Sprache endet die Sitzung still (`finish_session_()`), wie bisher. Gilt für den ersten Turn und die Folgefrage, weil `rearm_when_drained_()` jede Folgefrage über `begin_utterance_()` neu startet.
  - `max_utterance_ms` (neu, Vorgabe 15000): Zählt ab der ersten erkannten Sprache (`speech_start_ms_`, gesetzt in `on_mic_data_()` beim ersten nicht stillen Frame). Ist sie erreicht, endet die Aufnahme mit `end_utterance_()` (AudioStop, Verarbeitung wie bei Satzende).
- **Sicherheitsnetz aus PROJ-57:** Die alte absolute Grenze ab `utterance_start_ms_` (nutzte `listen_timeout_ms`) entfällt. Dauerlärm über der Schwelle setzt `speech_seen_` sofort, die neue Grenze beendet die Aufnahme dann 15 s nach dem ersten Lärm-Frame. Lärm unter der Schwelle zählt als Stille und beendet die Sitzung nach 4 s. Eine Aufnahme kann also weiterhin nicht endlos laufen.
- **Einstellungen:** `max_utterance_ms` neu im Schema (`__init__.py`, `cv.positive_int`) mit Setter in `wyoming_satellite.h`; `ESP_LOGCONFIG` zeigt beide Werte.
- **Konfiguration:** `espHome.example.yaml`, `README.md` (Gerät) und `components/wyoming_satellite/README.md` beschreiben beide Werte. Die lokalen, gitignorierten Gerätedateien `espHome-buero.yaml` und `espHome-kueche.yaml` stehen auf `listen_timeout_ms: 4000` und `max_utterance_ms: 15000`.

## Umsetzungsnotizen
- `speech_start_ms_` wird beim Neustart einer Aufnahme nicht eigens zurückgesetzt: Er wird nur gelesen, wenn `speech_seen_` wahr ist, und beim ersten Sprach-Frame jeder Aufnahme neu gesetzt (`speech_seen_` wird in `start()` und `rearm_when_drained_()` auf `false` gesetzt).
- EC-1 (Husten vor dem Satz startet die 15 s) ist so hingenommen, wie in der Spec beschrieben.

## Deploy-Schritte
1. Beide Geräte mit der neuen Firmware kompilieren und per OTA flashen (`esphome run devices/ha-voice-pe/espHome-buero.yaml` bzw. `espHome-kueche.yaml`, siehe `devices/ha-voice-pe/README.md`).
2. Im ESPHome-Log beim Start prüfen: `listen_timeout_ms: 4000, max_utterance_ms: 15000`.
3. Live-Tests AK-10 bis AK-12 (siehe `qa-report.md`).

## Änderungen beim Deploy

- **ESPHome-Version (`cc04d0e`):** Der Nutzer baut mit ESPHome 2026.12.2. Das Paket `home-assistant-voice-pe@26.4.0` ersetzt ESPHome-Komponenten durch Forks (`const`, `http_request`) und scheitert damit an `esphome config` („Platform missing … stm32“). Paket auf `@26.9.0` gehoben (stabil, braucht ESPHome ≥ 2026.6.0, keine Forks mehr). Beispielkonfiguration, Geräte-README und beide lokalen Gerätedateien angepasst.
- **Melodie nach der ersten Antwort zu tief (`8f2a508`):** Seit ESPHome 2026.12 übernimmt der Mixer des Pakets die Bittiefe des I2S-Lautsprechers (32 bit stereo) und stellt sein Format nur bei einer neuen Abtastrate neu ein. Die Komponente setzte für die Antwort fest 16 bit stereo (Fix aus PROJ-49 Bug 2 für ESPHome 2026.4); danach lief die Wake-Word-Melodie mit falscher Bittiefe, also zu langsam und zu tief. Jetzt übernimmt die Komponente die Bittiefe, die auf dem Lautsprecher eingestellt ist (16 oder 32 bit), und wandelt das 16-bit-Mono-Audio des Gateways entsprechend um.
- **Compiler-Hinweise:** `%u` mit `uint32_t` in zwei Logzeilen (schon vorher so, ohne Wirkung auf dem ESP32). Das Mikrofon-Callback mit `std::vector` ist veraltet und entfällt in ESPHome 2027.5.0; das ist eine der `[VERSION]`-Stellen und muss vor diesem Upgrade umgestellt werden.

## Deployment

**Datum:** 2026-12-22. Beide Geräte mit ESPHome 2026.12.2 kompiliert und per OTA geflasht (Büro zweimal, zweiter Stand mit dem Melodie-Fix). Startlog zeigt `listen_timeout_ms: 4000` und `max_utterance_ms: 15000`; Melodie nach dem Fix bei jedem Wake-Word gleich (Nutzer).

**Live-Tests:**
- AK-10: ✅ Büro, Aufnahme 11,7 s („Ich suche den Fahrzeugschein für das Kennzeichen …, könnte in den Dokumenten oder den Bildern sein.“), ganzer Satz bei Whisper, Sprecher erkannt (0,77). In der Küche kein Satz über 6 s gesprochen; gleiche Firmware.
- AK-11: ✅ Büro und Küche: nach dem Wake-Word ohne Sprache „Listen timeout (4 s) without speech — ending session silently“; ebenso vor der Folgefrage nach einer Antwort.
- AK-12: ✅ Küche: Nachlernen am Gerät mit 6 Aufnahmen (3,4–4,3 s), Probesatz 0,760, erkannt und gespeichert (neue Proben für die Küche).

**Befund:** Zwei Aufnahmen endeten nach 1,0 bzw. 1,3 s ohne Sprache (Whisper fand nichts), für den Nutzer wirkt die Wartezeit dann sehr kurz. Vermutete Ursache: Die Aufnahme startet, während die Wake-Word-Melodie noch läuft; das Mikrofon wertet die Melodie als Sprache, und nach ihrem Ende beendet die Stille-Regel (900 ms) die Aufnahme. Schon vor PROJ-169 so, Stille-Erkennung laut Spec außerhalb des Umfangs → PROJ-171.
