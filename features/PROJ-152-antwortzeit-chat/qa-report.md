# PROJ-152: QA-Bericht

**Stand:** 2026-12-09 · **Ergebnis:** AK-1 bis AK-6, AK-10 bis AK-12 per automatischem Test bestanden; AK-7 bis AK-9 nicht umgesetzt (optional, siehe design.md); AK-13 bis AK-17 sind Live-Tests des Menschen (offen). Keine kritischen oder hohen Fehler gefunden.

Getestet mit Fake-LLM. Nicht live geprüft: echtes LLM (Verhalten von `enable_thinking` je Runde, Antwortzeit).

| AK | Ergebnis | Test |
| --- | --- | --- |
| AK-1/2 | ✅ | `alice-agent/tests/test_thinking_rounds.py::test_ak1_ak2_only_first_and_answer_round_think` |
| AK-3 | ✅ | `test_ak3_text_of_a_round_without_thinking_is_never_the_answer`, `test_ec2_…` (Rundenlimit) |
| AK-4 | ✅ | `test_ak4_no_tool_call_is_one_round_with_thinking` |
| AK-5 | ✅ | `test_ak5_thinking_off_requests_no_thinking_in_any_round` |
| AK-6 | ✅ | `test_ak6_thinking_events_only_from_first_and_answer_round` |
| AK-7..9 | — | nicht umgesetzt (Begründung in design.md) |
| AK-10 | ✅ | `test_ak10_voice_same_behaviour` |
| AK-11 | ✅ | bestehende HA-Pfad-Tests grün, Code unberührt |
| AK-12 | ✅ | alle Tests von `alice-agent` grün |
| AK-13..17 | offen | Live nach Deploy |

Sicherheit: keine neuen Eingaben, Endpunkte oder Rechte; verworfener Text wird weder gestreamt noch gespeichert.
