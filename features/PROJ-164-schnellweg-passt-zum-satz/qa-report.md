# PROJ-164: QA-Bericht

Getestet mit `scripts/test-services.sh alice-agent` (NO_DB=1): 790 Tests grün (inkl. PROJ-84/85/162-Tests).

| AK | Ergebnis | Beleg |
|----|----------|-------|
| AK-1–3 | ✅ | `test_one_rejected_part_sends_whole_request_to_llm`, Prüfung nur bei vollständigem Treffer; `home_assistant`-Tool-Liste unverändert (`status_only` falsch) |
| AK-4–9 | ✅ | `test_reject_reason` (Gegenrichtung, beide Richtungen, „Rollo auf 50 Prozent“, „Anlage an“) |
| AK-10–12 | ✅ | `test_reject_reason`, Timer ausgenommen |
| AK-13 | ✅ | `test_time_rule_in_user_language`; Prompt nur bei `time_reference` erweitert (main.py) |
| AK-14 | ⚠️ | Verhalten des echten LLM nicht live geprüft; Regel steht im System-Prompt |
| AK-15–18 | ✅ | „Bis zum nächsten Mal.“ abgelehnt; „Stell 5 Minuten“, „Wie lange läuft der Timer noch?“ bleiben |
| AK-19–22 | ✅ | Domänenfälle, Gerätename-Vorrang (`names_entity`), mehrere Stichwörter |
| AK-23–24 | ✅ | Bestehende Tests grün |
| AK-25–27 | ✅ | Kein Bezug zu Kanal, Rolle oder Spracheinstellung im Code |
| AK-28–29 | ✅ | `test_decide_logs_one_entry_per_rejected_part`, feste Reihenfolge |
| AK-30 | ✅ | `test_checks_are_fast` (< 1 ms im Mittel) |
| AK-31 | ✅ (indirekt) | Nur Regex ohne I/O; Entity-Index nur bei Domänen-Stichwort, sonst von der Raumauflösung wiederverwendet |
| AK-32–35 | ⏳ | Live-Tests nach Deploy (Voice PE) |

Keine kritischen oder hohen Fehler gefunden.
