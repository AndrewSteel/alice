# QA-Bericht: PROJ-144 Sprachausgabe auf Phonon 40m Multilingual (#22)

**Spec:** [spec.md](spec.md) · **Design:** [design.md](design.md)
**Getestet am:** 2026-11-29 · **Branch:** `factory/22`

## Ergebnis
**Produktionsreif:** Ja (vorbehaltlich der Live-Tests AK-14 bis AK-17)
- Akzeptanzkriterien: 13 von 13 prüfbaren bestanden; AK-14 bis AK-17 sind Live-Tests nach dem Deploy
- Bugs: Critical 0 · High 0 · Medium 0 · Low 0 (aus diesem Feature). Vorbestehend, nicht Teil dieses Features: siehe „Hinweise“

## Akzeptanzkriterien
| AK | Ergebnis | Nachweis |
|---|---|---|
| AK-1 WebApp `en` → englische Stimme | ✅ | automatisiert (`alice-speech-gateway/tests/test_tts_language.py::test_answer_language_follows_user[u-en-en]`, `alice-tts/tests/test_server.py::test_language_selects_engine_and_voice`); End-to-End Gateway-Client → echter alice-tts (Testmodell): Sprache `en` → Stimme `Zoey` |
| AK-2 `de`/keine Sprache → deutsche Stimme | ✅ | automatisiert (`test_answer_language_follows_user` für `de`, ohne Wert, ohne Profil, ohne DB); DB-Abfrage gegen Wegwerf-Postgres (`test_user_language_db.py`) |
| AK-3 Voice PE: Sprecher `en` → Englisch | ✅ | automatisiert (`test_voice_pe_speaker_switch`) |
| AK-4 Voice PE: kein Sprecher → Deutsch | ✅ | automatisiert (`test_answer_language_follows_user[guest-de]`, `test_voice_pe_speaker_switch`) |
| AK-5 nicht unterstützt / keine Stimme → Deutsch + Log | ✅ | automatisiert (`alice-tts/tests/test_voices.py::test_unconfigured_language_falls_back_to_german_and_logs`, `test_language_not_spoken_by_model_is_not_loaded`, `test_unknown_voice_for_other_language_falls_back`); echte Synthese im gebauten Image (Phonon 31m): Sprache `fr` → deutsche Stimme, Logeintrag geprüft |
| AK-6 Systemtexte immer deutsch | ✅ | automatisiert (`test_waiting_message_is_german_in_english_session`, `test_greeting_waiting_message_is_german`, `test_spoken_error_is_german_in_english_session`, `test_empty_transcript_error_is_german`, `test_client_default_language_is_german`); Registrierungs-Dialog und Timer-Ansagen nutzen den Standard `de` (Code geprüft: `wyoming_transport._speak_text` übergibt keine Sprache) |
| AK-7 Stimme per Konfiguration tauschbar | ✅ | automatisiert (`test_voice_is_configuration_only`, `test_config.py`); Image-Test setzt die Stimme nur über die Umgebung (`-e TTS_VOICE_EN=Zoey`) |
| AK-8 Streaming, echte Rate gemeldet, WebApp spielt korrekt | ✅ | automatisiert (`test_streams_chunks_with_actual_rate`, `test_client_sends_language_and_streams_chunks`, `test_rate_announced_when_first_audio_is_an_error`); im Image: 5–6 Stücke je Satz, 24 kHz; Frontend nutzt die gemeldete Rate (Fallback jetzt 24 kHz), Typecheck/Build grün |
| AK-9 Voice PE 48 kHz | ✅ | automatisiert (`test_client_resamples_to_48k_for_voice_pe`); End-to-End: gemeldet 48000, Länge passt |
| AK-10 Barge-In | ✅ | bestehende Barge-In-Tests grün (`test_ws_transport.py`, `test_pipeline.py`); alice-tts beendet die Erzeugung bei Verbindungsabbruch (`test_client_disconnect_stops_generation`) |
| AK-11 TTS-Ausfall wie bei Piper | ✅ | automatisiert (`test_client_unreachable_raises`, `test_client_error_event_raises`, `test_client_cut_off_stream_raises`, `test_synthesis_failure_reports_error`, bestehend `test_ttserror_aborts_session_cleanly`) |
| AK-12 Piper entfernt | ✅ | `docker/compose/ai/piper/` gelöscht, Makefile-Eintrag entfernt, `PIPER_URI` → `TTS_URI`; Repo-Suche nach „piper“: nur noch Spec, `features/old/`, archivierte PRD/Zusammenfassungen/Planung (Historie, bewusst unverändert) und ein Historien-Hinweis in der Phasentabelle des README |
| AK-13 HF-Token nur in `.env` | ✅ | `alice-tts/.env.example` mit Platzhalter und Erklärung; kein Token im Repo (Secret-Scan beim Push) |
| AK-14–AK-17 | ⏳ | Live-Tests nach Deploy (siehe unten) |

## Edge Cases
- ✅ EC-1: Modell nicht ladbar → klare Meldung, Wiederholung im Hintergrund, Anfragen bekommen ein Fehler-Event → Gateway wie AK-11 (`test_model_not_loadable_stops_startup`, `test_main.py`, `test_not_ready_answers_error_and_describe_not_installed`; Container-Rauchtest ohne Token: Meldung im Log, Fehler-Event); Start aus dem Cache ohne Hugging Face mit festgelegtem Commit lokal geprüft (ohne Netz geladen). Mit unfixiertem `main` startet ptts ohne Netz nicht – deshalb ist das Modell in `.env.example` auf einen Commit festgelegt.
- ✅ EC-2: Sprachwechsel gilt ab der nächsten Anfrage (`test_language_change_applies_from_next_turn`)
- ✅ EC-3: eine Sprache je Antwort, kein Wechsel im Satz (Sprache wird je Anfrage einmal bestimmt)
- ✅ EC-4: leerer Satz → keine Synthese (`test_client_blank_text_does_not_call_tts`, `test_blank_text_is_not_synthesised`)
- ✅ EC-5: sehr langer Satz vollständig (`test_long_sentence_is_streamed_completely`)
- ✅ EC-6: Sprecherwechsel (`test_voice_pe_speaker_switch`)
- ✅ EC-7: parallele Sitzungen (`test_parallel_sessions_keep_their_language`, `test_parallel_requests_keep_their_voice`); parallele Streams auf einer echten Phonon-Instanz lokal ohne Fehler
- ✅ EC-8: Mode 1 unverändert (kein Code in `/ws/stt` geändert, bestehende Tests grün)

## Bugs
- Keine aus diesem Feature.

## Sicherheit
- alice-tts hat keinen veröffentlichten Port, nur das interne Netz `automation` (wie zuvor wyoming-piper ohne Auth, das sogar Port 10200 veröffentlicht hatte).
- HF-Token nur als Umgebungsvariable, wird nicht geloggt. Keine Secrets im Code.
- Profilsprache wird parametrisiert abgefragt; der Wert geht nur als Sprachcode an alice-tts (unbekannte Werte → deutscher Fallback).

## Nicht live geprüft
- Echtes Modell Phonon 40m Multilingual (gated, braucht HF-Token): stattdessen öffentliches Phonon 31m im Container- und End-to-End-Test. Live: Dienst startet mit `HF_TOKEN`, Log „alice-tts ready … voices: {…}“.
- Klang, Stimmenauswahl (AK-14/15), Latenz auf dem Server (AK-16; im gebauten Image erster Chunk ca. 26 ms, End-to-End über Gateway-Client ca. 40 ms, jeweils mit Phonon 31m auf der Factory-CPU), GPU-Freiheit (AK-17: Container hat keine GPU-Reservierung, ptts läuft mit `device="cpu"`; live mit `nvidia-smi` prüfen).
- Voice-PE-Hardware und WebApp-Wiedergabe im Browser mit echtem Audio.

## Hinweise
- Testwerte für den Container-Test (`tests/container.env`, wie im Stack-Pack vorgesehen) lassen sich nicht committen: der Secret-Scan der Factory lehnt jede `*.env`-Datei ab. Der Pflicht-Container-Test läuft daher ohne Testmodell; echte Synthese wurde separat im gebauten Image geprüft.
- `scripts/test-services.sh alice-speech-gateway` scheitert schon vor diesem Feature beim Auflösen der Abhängigkeiten (torch-cu121-Pin); deshalb überspringt `.factory/setup.json` das Gateway. Die Gateway-Tests liefen in einer eigenen venv (torch CPU, uv-Python): 102 bestanden, 9 fehlgeschlagen. Die 9 Fehler sind vorbestehend (identisch auf `dev` ohne diese Änderung: `test_config.py`/`test_wyoming_transport.py` bauen `Device(user_id=…)`, das Feld wurde in PROJ-43 entfernt).

## Automatisierte Tests
- `scripts/test-services.sh alice-tts`: 30 bestanden
- `scripts/test-containers.sh alice-tts`: gesund, Rauchtest (ohne HF-Token: Phonon-Laufzeit im Image, EC-1-Meldung, Fehler-Event) bestanden
- Gebautes Image mit Phonon 31m (`docker run -e TTS_MODEL=hf://gradium/phonon-31m-en@… -e TTS_VOICE_EN=Zoey`): bereit nach wenigen Sekunden, echte Synthese en/de/fr über Wyoming, 24 kHz, Fallback `fr` geloggt
- Gateway (eigene venv): neue Tests `test_tts_language.py` (31) + `test_user_language_db.py` (1, gegen Wegwerf-Postgres) bestanden; bestehende Pipeline-/WS-Tests grün
- Frontend: `npx tsc --noEmit` und `npm run build` grün
