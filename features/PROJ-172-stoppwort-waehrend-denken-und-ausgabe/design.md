# PROJ-172: Design

Lokal gebaut (nicht über die Software Factory, siehe Product Decisions in `spec.md`). Gateway, Agent und WebApp bleiben unverändert.

## Befunde vor der Umsetzung

- **Mikrofon:** `end_utterance_()` stoppte das Mikrofon, erst `rearm_when_drained_()` bzw. `finish_session_()` starteten es wieder. `micro_wake_word` hängt am selben Mikrofon und hörte deshalb beim Denken und bei der Ausgabe nichts.
- **Echo-Unterdrückung:** Das Voice PE hat einen XMOS-Chip mit Echo-Unterdrückung; das Standard-Paket lässt das Mikrofon beim Abspielen laufen. Ob das auch für Alices TTS gilt (sie geht direkt an `i2s_audio_speaker`, nicht über den Mixer), zeigt erst der Live-Test (AK-16).
- **Stop-Modell:** Das Paket (`home-assistant-voice-pe@26.9.0`) enthält das Modell `stop` (`wake_word` „Stop“, `internal: true`, beim Start aus). Es schaltet es bei Timer-Klingeln und längerer HA-Assist-Ausgabe ein.
- **Wake-Word-Handler:** ESPHome hängt die Aktionsliste von `on_wake_word_detected` aus unserer YAML an die des Pakets an (`merge_config`: Liste + Liste). Die Paket-Logik läuft zuerst. Für „Stop“ während Alices Antwort hätte sie die Wake-Melodie gespielt und HA Assist gestartet. Eine Dict-Form (`then:`) ersetzt dagegen die Liste des Pakets (`merge_config` gibt bei Dict gegen Liste den neuen Wert zurück). Geprüft mit `esphome config`: im Ergebnis ein Handler mit genau einem `voice_assistant.start`.

## Umsetzung

**Firmware-Komponente** (`devices/ha-voice-pe/components/wyoming_satellite/`):
- Neue Einstellungen: `mic_during_output` (Vorgabe `true`) und `stop_word_model` (optional, Verweis auf ein `micro_wake_word`-Modell). `dump_config` zeigt beide.
- `end_utterance_()`: Mit `mic_during_output` bleibt das Mikrofon an. `on_mic_data_()` ignoriert Frames in `AWAIT_RESPONSE` wie bisher, das Mikrofon speist also nur `micro_wake_word`. Danach `enable_stop_word_()`.
- `enable_stop_word_()` schaltet das Modell nur ein, wenn es aus ist, und merkt sich das. Ist es schon an (Timer klingelt), bleibt es unberührt. `disable_stop_word_()` schaltet nur ab, was die Komponente selbst eingeschaltet hat. Aufruf in `rearm_when_drained_()` (Folgefrage, AK-7) und `finish_session_()` (AK-8).
- `rearm_when_drained_()` startet das Mikrofon nur noch, wenn es aus ist (ein zweites `start()` initialisiert den I2S-Bus neu, Bug 2 aus PROJ-49).
- `stop()` stoppt den Lautsprecher auch zwischen `audio-stop` und Folgefrage (`pending_rearm_`, Nachlauf des Puffers), damit eine gleich danach gestartete Wake-Melodie nicht mit dem Rest der Antwort kollidiert. `finish_session_()` selbst bleibt unverändert, damit andere Sitzungsenden sich nicht ändern.
- Neu `is_responding()`: wahr in `AWAIT_RESPONSE` (Denken, Ausgabe, Nachlauf bis zur Folgefrage).
- Mit `mic_during_output: false` ist der Ablauf wie vorher (AK-10).

**YAML** (`espHome.example.yaml`, lokal auch `espHome-buero.yaml`, `espHome-kueche.yaml`):
- `wyoming_satellite`: `mic_during_output: true`, `stop_word_model: stop`.
- `micro_wake_word.on_wake_word_detected` in Dict-Form:
  1. Mikrofon nicht stumm, kein Timer klingelt, `is_responding()` → `wyoming_satellite.stop` (Ausgabe aus, Verbindung zu, Ring aus, Modell aus). Bei „Hey Jarvis“ zusätzlich Wake-Melodie (falls `wake_sound` an), 300 ms, `wyoming_satellite.start`, wie der Ablauf aus dem Ruhezustand (AK-3, AK-4, AK-5).
  2. Sonst wörtliche Kopie des Paket-Handlers, danach der bisherige Alice-Abfang für „Hey Jarvis“. Im Ruhezustand, bei Timer-Klingeln und in der Folgefrage ändert sich also nichts (AK-9).
- Nach einem neuen Paket-Pin muss der kopierte Handler mit dem des Pakets verglichen werden (Hinweis in der YAML und im README).

## Abweichungen und Grenzen

- „Okay Nabu“ und „Hey Mycroft“ während Denken oder Ausgabe stoppen Alice ebenfalls nur, sie starten kein HA Assist (Spec regelt das nicht).
- Fängt ein Timer erst während Alices Antwort an zu klingeln, schaltet die Folgefrage oder das Sitzungsende das Stop-Modell ab, obwohl der Timer es braucht. Der Timer stoppt dann nur per Taste oder nach 15 min. Seltener Fall, hingenommen.
- Late Audio nach dem Abbruch (EC-4): Die Verbindung ist zu, es wird nichts mehr gelesen.
- Gateway-Seite (EC-8): Der Abbruch ist für das Gateway ein Verbindungsabbruch wie heute beim Wake-Word in der Folgefrage; ob dabei unerwartete Fehler im Log stehen, prüft der Live-Test.

## Live-Test (2026-12-23/24)

Beide Geräte per OTA geflasht, Startlog `Mic during thinking/reply: on, stop word model: set`. Ergebnisse in `qa-report.md`, alle Kriterien erfüllt. Befunde:
- Die Echo-Unterdrückung reicht: In 17 vollständigen Antworten im Büro und den Tests in der Küche brach Alice nie ungewollt ab. Einmal sagte das Stop-Modell während einer Antwort „Stop“ voraus, der VAD blockte. Bei mehr Fehlauslösungen im Alltag: `mic_during_output: false`.
- „Stop“ und „Stopp“ klingen fürs Modell ähnlich und greifen beide, nicht immer beim ersten Versuch.
- Wake-Melodie nach Abbruch per „Stop“ und „Hey Jarvis“ normal (kein Bug 2).
- Nach einer Zwischenansage gilt die Sitzung bis zum `audio-stop` als Ausgabe (Ring „Replying“), auch wenn Alice noch rechnet. Für den Abbruch ist das egal, beides ist `AWAIT_RESPONSE`.
- Alice-Timer (PROJ-85) bleiben ohne Stoppwort; wird nicht weiter verfolgt (2026-12-24).
