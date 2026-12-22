# PROJ-168: Design

Nur der Wortlaut ändert sich: `SPEECH_GREETING_THINKING["guest"]` in `alice-speech-gateway/app/config.py` lautet jetzt „Hallo Gast, einen Moment…“. Die Logik in `pipeline.py` bleibt unverändert. Kein neuer Dienst, keine neue Konfiguration.

## Umsetzungsnotizen
- Tests in `tests/test_tts_language.py`: Gast-Begrüßung exakt, keine Fragezeichen in den Begrüßungstexten.

## Deployment

**Datum:** 2026-12-22 (PR #98, gemergt 16:14 UTC). Sync durch den Nutzer, `alice-speech-gateway` neu gebaut (läuft seit 16:16 UTC, healthy, Log ohne Fehler). Keine Migration, keine n8n-Workflows, kein Frontend, kein nginx-Reload nötig. Im laufenden Container gelten `SPEECH_GREETING_THINKING` = „Hallo {name}, einen Moment…“ (erkannt) und „Hallo Gast, einen Moment…“ (Gast).

**Live-Test:**
- AK-11: ✅ Nutzer am Voice PE als Gast (16:18:11 UTC, „Welche Termine habe ich morgen?“, Wert 0,55): erst „Hallo Gast, einen Moment…“ (25 Zeichen), dann die Antwort, ohne Gegenfrage. Davor als erkannter Sprecher (16:17:44 UTC, 0,67) die Begrüßung mit Namen.

**Nebenbefund:** In der Folgefrage derselben Sitzung (16:18:32 UTC) ging die Whisper-Halluzination „Untertitelung. BR 2018“ (Wert 0,01, 1,06 s Sprache in 4,88 s Aufnahme) an den Agenten. Der Filter aus PROJ-157 vergleicht nur den ganzen Text mit `hallucination-phrases.yaml`, und diese Phrase steht nicht in der Liste. Betrifft PROJ-157, nicht dieses Feature.
