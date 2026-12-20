# PROJ-157: Design

## Ansatz
Änderung nur im Speech-Gateway (`alice-speech-gateway`), Wyoming-Weg. Kein neuer Container.

- **Phrasendatei:** `config/hallucination-phrases.yaml` im Config-Volume (Beispiel: `config/hallucination-phrases.example.yaml`), gegliedert nach Sprache (`phrases: {de: [...], en: [...]}`). Pfad per `HALLUCINATION_PHRASES_PATH` (Standard `/config/hallucination-phrases.yaml`, in `.env.example`). Geladen von `config.load_hallucination_phrases()`; bei fehlender, leerer oder ungültiger Datei greift eine eingebaute Rückfallliste (Startliste aus der Spec) mit Warnung im Log.
- **Vergleich:** `app/hallucination.py`. Text und Phrasen werden normalisiert (Kleinschreibung, ä/ö/ü/ß → ae/oe/ue/ss, Satzzeichen weg, Leerzeichen zusammengefasst) und als **ganzer Text** gegen die Phrasen aller Sprachen verglichen (kein Teiltreffer). Der Filter wird einmal pro Prozess geladen, Änderungen gelten nach Neustart.
- **Entscheidung:** in `wyoming_transport._conversation_loop`, nach Timer-Ansage und Enrollment-Prüfung, direkt vor dem normalen Pipeline-Turn. Verworfen wird nur, wenn `turn_count >= 1` (mindestens ein Agent-Turn beantwortet), kein Sprecher erkannt (`spk_user_id is None`, das gilt auch bei Timeout oder abgeschalteter Erkennung) und der Text zur Liste passt. Dann Info-Logzeile und `break`: Die Sitzung endet still wie nach dem Stille-Timeout, ohne Agent-Aufruf und ohne Ausgabe.

## Annahmen
- „Erster Turn“ = erster Turn, der an den Agenten geht; Enrollment-Turns zählen nicht und werden nie verworfen (laufen vorher).
- Sprecher „erkannt“ = die Erkennung liefert eine `user_id` (Ähnlichkeit ≥ `SPEAKER_THRESHOLD`).

## Abweichungen von der Spec
Keine.
