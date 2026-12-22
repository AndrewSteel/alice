# PROJ-171: Design

Lokal gebaut (nicht über die Software Factory, siehe Product Decisions in `spec.md`).

## Schritt 1: Diagnose-Log (`a4a0636`)

In `on_mic_data_()` schreibt die Komponente beim ersten Frame einer Aufnahme, der als Sprache zählt, `First speech at +<ms> ms (rms <Pegel>, threshold <Schwelle>)`. Die Zeit zählt ab `utterance_start_ms_`. Ohne Sprache entsteht keine Zeile (AK-1, AK-2).

## Ergebnis AK-3 (Büro, 2026-12-22)

Sechsmal Wake-Word, fünfmal danach Stille, einmal eine Anweisung. Zeiten ab „Utterance start“; „Melodie zu Ende“ heißt `speaker_source_media_player: State changed to IDLE`.

| # | Schwelle (Lärmpegel) | First speech | Melodie zu Ende | Ende der Aufnahme |
|---|---|---|---|---|
| 1 | 3697 (~2054) | +144 ms, rms 6985 | +640 ms | Stille, +1235 ms |
| 2 | 2919 (~1622) | +25 ms, rms 3649 | +512 ms | Stille, +1123 ms |
| 3 | 3274 (~1819) | +10 ms, rms 3560 | +451 ms | Stille, +952 ms |
| 4 (Anweisung) | 4360 (~2423) | +631 ms, rms 8243 (Nutzer) | +461 ms | Stille nach dem Satz, Antwort |
| 5 | 5041 (~2801) | keine | +455 ms | Wartezeit 4 s |
| 6 | 4009 (~2227) | keine | +495 ms | Wartezeit 4 s |

**Ursache bestätigt.**
- In 1 bis 3 liegt die erste Sprache innerhalb der Melodie. Ihr Pegel (3560 bis 6985) liegt knapp bis deutlich über der Schwelle.
- Die Aufnahme endet `silence_ms` (900 ms) nach dem letzten lauten Frame der Melodie. Whisper findet nichts, und das Gateway schließt die Sitzung.
- In 5 und 6 lag die Schwelle höher, die Melodie blieb darunter, und die 4 s Wartezeit griffen wie vorgesehen. Daher wirkt die Wartezeit mal sehr kurz und mal normal. Dass das nach der Anweisung auftrat, liegt am Pegel, nicht an der Anweisung selbst.

**Nebenbefund (nicht Teil von PROJ-171):** Der Lärmpegel wird im Zustand IDLE mit einem gleitenden Mittel über etwa die letzte Sekunde geschätzt (`ALPHA` 0.02 pro 16-ms-Frame). In dieses Fenster fallen das gesprochene Wake-Word und die ersten 250 bis 300 ms der Melodie: Die Melodie startet etwa 240 ms vor `start()`. Die Schwelle hängt also auch davon ab, wie laut das Wake-Word gesagt wurde. Das ist eine Vermutung und betrifft die Stille-Erkennung aus PROJ-57, die laut Spec außerhalb des Umfangs liegt.

**Signal für das Melodie-Ende:** Das Paket spielt die Melodie über den Media Player `external_media_player` (Plattform `speaker_source`, Ansage-Pipeline). Dessen Zustand wechselt beim Start auf ANNOUNCING und am Ende auf IDLE, bei allen sechs Aktivierungen 451 bis 640 ms nach „Utterance start“. Danach spielen noch die Puffer von Mixer und Lautsprecher aus; dafür ist die Nachlaufzeit von 200 ms da.

## Schritt 2: Sperre während der Melodie

Nur die Firmware-Komponente `devices/ha-voice-pe/components/wyoming_satellite/` ändert sich. Gateway und Agent bleiben unverändert.

- **Neue Einstellungen** (`__init__.py`, Setter in `wyoming_satellite.h`):
  - `media_player` (optional, Verweis auf den Media Player des Pakets)
  - `wake_sound_tail_ms` (Vorgabe 200)
  - `wake_sound_max_ms` (Vorgabe 2000)

  Der Media-Player-Teil steht hinter `#ifdef USE_MEDIA_PLAYER`. `dump_config` zeigt die drei Werte (AK-10).
- **Sperre:** `start()` setzt `wake_sound_gate_` vor `begin_utterance_()`; das gilt nur nach dem Wake-Word. `rearm_when_drained_()` (Folgefrage) und `finish_session_()` setzen die Sperre zurück (AK-9). Solange sie gilt, zählt in `on_mic_data_()` kein Frame als Sprache. Das Audio geht trotzdem weiter an das Gateway (AK-4, AK-8).
- **Ende der Sperre** (`update_wake_sound_gate_()`, in `loop()` im Zustand CAPTURE):
  - Solange der Media Player `MEDIA_PLAYER_STATE_ANNOUNCING` meldet, wird `last_announcing_ms_` nachgeführt.
  - Die Sperre endet `wake_sound_tail_ms` nach dem letzten ANNOUNCING (AK-5), spätestens aber `wake_sound_max_ms` nach Aufnahmebeginn (AK-6).
  - `last_announcing_ms_` startet mit dem Aufnahmebeginn. Eine stumme Melodie beendet die Sperre deshalb nach 200 ms (EC-2), und ein Media Player, der erst kurz nach `start()` auf ANNOUNCING wechselt, verlängert sie noch.
  - Ohne `media_player` gilt immer die volle Obergrenze.
  - Log beim Ende der Sperre: `Wake sound gate off at +<ms> ms (wake sound ended | max gate time)` (AK-12).
- **Wartezeit:** Sie zählt jetzt ab `listen_start_ms_` und nur, solange keine Sperre gilt. `begin_utterance_()` setzt diesen Wert auf den Aufnahmebeginn, das Ende der Sperre auf den Zeitpunkt, an dem sie endet (AK-7). Bei der Folgefrage ändert sich nichts.
- **Nur ANNOUNCING zählt, nicht PLAYING:** Läuft Musik über den Media Player, würde die Sperre sonst bei jedem Wake-Word die vollen 2 s dauern.
- **Konfiguration:**
  - `espHome.example.yaml`, `README.md` (Gerät) und `components/wyoming_satellite/README.md` beschreiben die drei Werte (AK-11).
  - Die lokalen Gerätedateien `espHome-buero.yaml` und `espHome-kueche.yaml` haben neu `media_player: external_media_player`; für die Zeiten gelten die Vorgaben.
- Der Rückfall auf eine feste Sperrzeit (EC-4) ist nicht nötig: Der Zustand des Media Players war in AK-3 bei allen sechs Aktivierungen verlässlich.

## Deploy-Schritte
1. Beide Geräte per OTA flashen (`esphome run espHome-buero.yaml` bzw. `espHome-kueche.yaml` in `devices/ha-voice-pe/`).
2. Startlog prüfen: `Wake sound gate: media player set, wake_sound_tail_ms: 200, wake_sound_max_ms: 2000`.
3. Live-Tests AK-13 und AK-14 (siehe `qa-report.md`). Pro Wake-Word sollte `Wake sound gate off at +650…850 ms (wake sound ended)` erscheinen.

## Deployment

**Datum:** 2026-12-22. Büro und Küche mit ESPHome 2026.12.2 kompiliert und per OTA geflasht. Das Startlog zeigt `Wake sound gate: media player set, wake_sound_tail_ms: 200, wake_sound_max_ms: 2000`.

**Live-Tests:**
- AK-13: ✅ Büro und Küche. Ohne Sprache endet die Sperre bei +860 bzw. +847 ms (wake sound ended), die Sitzung jeweils 4,01 s später still. Es gibt keine Aufnahme von etwa 1 s mehr.
- AK-14: ✅ Kurze Sätze wurden nach dem Ende der Sperre (+651 bis +697 ms) erkannt und beantwortet. Das Nachlernen in der Küche lief mit sechs Folgeaufnahmen ohne Sperre durch.

In allen Fällen endete die Sperre über das Ende der Melodie, kein einziges Mal über die Obergrenze, und zwar 651 bis 860 ms nach Aufnahmebeginn.
