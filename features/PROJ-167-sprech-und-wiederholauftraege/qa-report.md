# PROJ-167: QA-Report

**Stand:** 2026-12-21 · automatisierte Tests (ohne Produktivsysteme)

| AK | Ergebnis | Nachweis |
|---|---|---|
| AK-1–3 Wörtlich fest, Trennzeichen/Anführungszeichen, Vorrang vor Datenwörtern | ✅ | `tests/test_fixed_reply.py::test_verbatim` |
| AK-4 Wörtlich ohne Text frei, ohne Suchpflicht | ✅ | `test_verbatim_without_text_is_free` |
| AK-5, AK-6 Wiederholformen / eigener Inhalt läuft normal | ✅ | `test_repeat`, `test_not_repeat` |
| AK-7, AK-9 letzte Assistenten-Nachricht der Sitzung | ✅ (Code-Review) | Auswahl aus dem Sitzungsverlauf in `main.py` (`load_working_memory` je `session_id`) |
| AK-8 leere Sitzung | ✅ | `test_repeat_empty_session` |
| AK-10, AK-11 SSE-Format, Speicherung | ✅ (Code-Review) | `main.py`, Pfad `FIXED` über `insert_llm_response` |
| AK-13 Sprachdialog ohne Quellen | ✅ | `test_repeat_voice_drops_sources_and_links` |
| AK-14 keine Begrüßung | ✅ | `alice-speech-gateway/tests/test_pipeline.py::test_fixed_output_drops_first_turn_greeting` |
| AK-15, AK-16 Sprechaufträge / Fragen in Auftragsform | ✅ | `test_speech_order_no_search`, `test_question_in_order_form_keeps_search_duty` |
| AK-17 bestehende Tests | ✅ | alice-agent: 848 Tests grün |
| AK-18, AK-19 alle Rollen, Logzeile ohne Texte | ✅ (Code-Review) | keine Rollenprüfung im Pfad; Log nur `kind`, `length` |
| AK-12, AK-20–22 | nicht live geprüft | Live-Tests nach Deploy |

Keine kritischen oder hohen Fehler gefunden.
