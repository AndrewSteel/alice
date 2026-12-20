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

## Deployment (2026-12-20)
- PR #82 gemergt, `alice-speech-gateway` neu gebaut (Image 2026-12-20 16:06 UTC), healthy. `HALLUCINATION_PHRASES_PATH=/config/hallucination-phrases.yaml` in der `.env`.
- **Korrektur Deploy-Schritt 1 der PR:** Den Pfad `/srv/warm/alice/speech-gateway/config/` gibt es nicht (veralteter Kommentar seit PROJ-40). Das Config-Volume ist `/srv/compose/communication/alice-speech-gateway/config` → `/config` (ro) und kommt per `scripts/sync-compose.sh` auf den Server. `hallucination-phrases.yaml` (= Startliste) liegt im Repo und wird mitsynchronisiert. Kommentare in `interrupt-phrases*.yaml` und `hallucination-phrases*.yaml` korrigiert.
- Beim ersten Wyoming-Turn geladen: „Loaded 17 hallucination phrases“ (11 de, 6 en).

### Live-Tests
- **AK-1, AK-2, AK-13 bestanden (16:11 UTC):** Folgefrage „Vielen Dank.“ auf Voice PE (Büro), Turn 2, 2,9 s Audio, Sprecher-Ähnlichkeit 0,32 → verworfen, kein Agent-Aufruf, Sitzung still beendet, Logzeile vollständig.
- **AK-14 offen:** Fernsehton nach einer Antwort lässt sich nicht gezielt auslösen; im Alltag Log auf „follow-up discarded as hallucination“ beobachten.
- **AK-15 nicht prüfbar:** Kein Turn erreichte die Schwelle 0,75 (Werte 0,32 bis 0,53), jede Sitzung lief als Gast. Abhängig von PROJ-103 (hochgestuft). Folge bis dahin: Jedes „Danke“ in der Folgefrage wird verworfen (in der Spec so in Kauf genommen).

### Befunde aus dem Live-Test (nicht durch PROJ-157 verursacht)
- „Wie spät ist es?“ → Schnellweg-Antwort „Es läuft gerade kein Timer.“ → PROJ-164 (enthält PROJ-158).
- „z. B.“ in zwei Sätze getrennt; ein Satz nur „😊“ ließ alice-tts mit „nothing to synthesize“ scheitern, das Gateway beendete die Sitzung („TTS unavailable“) → in PROJ-159 aufgenommen.
- Laut PR schlagen 9 bestehende Tests in `test_wyoming_transport.py` und `test_config.py` schon auf `dev` fehl (veraltet), unabhängig von PROJ-157.
