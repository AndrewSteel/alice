# PROJ-162: QA-Bericht

Stand: automatische Tests (`scripts/test-services.sh alice-agent`, 678 grün, davon neu `tests/test_status_question.py`).

| AK | Ergebnis | Beleg |
|---|---|---|
| AK-1–6 | ✅ | Parametrisierte Tests DE/EN, Füllwörter, „Alice,“, Groß-/Kleinschreibung, Fragezeichen allein |
| AK-7 | ✅ | `decide_path` liefert `LLM_ONLY`, kein HA-Aufruf (nur Entscheidung, `execute_ha_intents` wird nicht erreicht) |
| AK-8, AK-9 | ✅ | `status_only` steuert `exclude_tools`; gemischt behält das Tool (Entscheidungstest) |
| AK-10 | ✅ | Regel DE/EN im Prompt (`status_question_rule`) |
| AK-11 | ⚠️ nicht live | Verhalten des LLM wird durch Prompt-Regel und fehlendes Tool bestimmt; kein echtes LLM getestet |
| AK-12, AK-13 | ✅ | Code-Pfad ohne Statusfrage unverändert |
| AK-14–16 | ✅ | Bestehende Tests grün, Test „Kannst du das Licht anmachen?“ bleibt `HA_FAST`, Timer-Frage ausgenommen |
| AK-17 | ✅ | 678 Tests grün |
| AK-18, AK-19 | ✅ | Keine Abhängigkeit von Quelle oder Rolle |
| AK-20 | ✅ | Log-Test mit/ohne Statusfrage |
| AK-21 | ✅ | Zeittest über 3000 Aufrufe < 1 ms |
| AK-22 | ⚠️ nicht gemessen | Zusätzliche Arbeit pro Befehl: eine Regex-Prüfung pro Teil (Mikrosekunden) |
| AK-23–25 | offen | Live-Tests nach Deploy |
