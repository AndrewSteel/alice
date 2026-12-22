# PROJ-168: Design

Nur der Wortlaut ändert sich: `SPEECH_GREETING_THINKING["guest"]` in `alice-speech-gateway/app/config.py` lautet jetzt „Hallo Gast, einen Moment…“. Die Logik in `pipeline.py` bleibt unverändert. Kein neuer Dienst, keine neue Konfiguration.

## Umsetzungsnotizen
- Tests in `tests/test_tts_language.py`: Gast-Begrüßung exakt, keine Fragezeichen in den Begrüßungstexten.
