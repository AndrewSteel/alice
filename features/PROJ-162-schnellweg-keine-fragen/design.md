# PROJ-162: Design — Schnellweg führt keine Fragen aus

## Ansatz
Reine Textprüfung am Teilanfang im `alice-agent` (kein LLM, kein Dienstaufruf, Regex, weit unter 1 ms).

- `ha_path.is_status_question(teil)`: Teil wird kleingeschrieben, Satzzeichen/Füllwörter am Anfang entfernt. Aufforderungen in Frageform (kannst du, könntest du, würdest du, machst du, magst du, can/could/would/will you, auch mit „bitte“/„please“) sind keine Statusfrage. Sonst: Frageverb (ist, sind, läuft, …) oder Fragewort (wie, was, welche…, wo, wann, …) am Anfang → Statusfrage. Ein Fragezeichen allein entscheidet nicht.
- `decide_path`: Nach der Ähnlichkeitssuche gilt ein Teil als Statusfrage, wenn er so beginnt und **keine Timer-Absicht** ist. Gibt es mindestens einen solchen Teil, ist der Pfad `LLM_ONLY` (kein Home-Assistant-Aufruf), im Log steht `fast path skipped: status question` mit den Teilen. `status_only` ist wahr, wenn alle übrigen Teile nur Anrede/Füllwort sind („Alice“, „Sag mal“).
- `main.py`: Bei Statusfrage hängt der System-Prompt die Regel an (Deutsch/Englisch nach Spracheinstellung, `memory.status_question_rule`). Bei `status_only` übergibt der Agent `exclude_tools={"home_assistant"}` an `stream_chat`; das Tool fehlt in der Tool-Liste und wird, falls das Modell es trotzdem aufruft, nicht ausgeführt. Gemischte Sätze behalten das Tool.
- Anfragen ohne Statusfrage: Code-Pfade, Tool-Liste und Prompt unverändert.

## Entscheidungen
- Geprüft werden die Teile der bestehenden Zerlegung (`split_message`); bessere Zerlegung bleibt bei PROJ-102.
- Kalender-/Listen-Umleitung (vor `decide_path`) bleibt unberührt.
- Gilt für WebApp und Sprache sowie alle Rollen gleich (keine Rechte-Logik).

## Nebenbei behoben
`app/mcp_client.py` hatte durch einen fehlerhaften Merge (PROJ-135/PROJ-150) einen Syntaxfehler (verwaiste Zeile `cloud=…`), der alle Agent-Tests blockierte. Zeile in den `ServerConfig(...)`-Aufruf eingefügt, sonst unverändert.
