# PROJ-166: QA-Bericht

**Ergebnis:** bestanden (automatisierte Tests). Live-Tests AK-25–AK-27 erfolgen nach dem Deploy auf Voice PE.

| Kriterium | Ergebnis | Nachweis |
|---|---|---|
| AK-1–AK-11 (Deutsch Euro/Dollar) | ✅ | `test_money_spoken_order` |
| AK-12–AK-14 (Englisch) | ✅ | `test_money_spoken_order` |
| AK-15–AK-18, AK-20 (Abgrenzung) | ✅ | `test_money_spoken_order` |
| AK-19 (Token-Grenzen) | ✅ | `test_money_token_boundaries_use_finished_sentence` |
| AK-21, AK-22 (nur Sprachausgabe, gleiche Pipeline) | ✅ | Code: Umstellung nur in `prepare_speech`, einzige Aufrufstelle `pipeline.py` |
| AK-23 (PROJ-159-Tests) | ✅ mit Anpassung | 3 Fälle mit Cent-Betrag angepasst (siehe design.md) |
| AK-24 (Debug-Log) | ✅ | bestehende Zeile „TTS sentence cleaned“ |
| AK-25–AK-27 | offen | Live-Test nach Deploy |

Testlauf: `pytest tests/test_speech_text.py tests/test_sentence_accumulator.py` → 168 bestanden.

**Sicherheit:** reine Textfunktion ohne I/O, Regex ohne verschachtelte Quantoren (kein ReDoS-Risiko bei Satzlängen). Keine neuen Eingänge, keine Zugangsdaten.

**Bugs:** keine kritischen/hohen.
