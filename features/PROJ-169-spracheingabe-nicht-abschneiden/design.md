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
