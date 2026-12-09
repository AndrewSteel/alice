# PROJ-152: Antwortzeit des Chats — Design

**Spec:** [spec.md](spec.md) · **Stand:** 2026-12-09

Änderung nur in `alice-agent` (`app/streaming.py`). Kein neuer Container, keine Migration, keine neuen Umgebungsvariablen, SSE-Format, Tool-Namen und Rechteprüfung unverändert.

## 1. Überblick

Mit Thinking (`OLLAMA_THINK=true`) denkt das Modell nur noch dort, wo es zählt:

| Runde | Thinking |
| --- | --- |
| Runde 1 (Tool-Auswahl, Suchbegriffe) | an |
| Zwischenrunden (nach Tool-Ergebnissen, wieder Tools) | aus |
| Antwortrunde (Text für den Nutzer) | an |
| Erzwungene letzte Runde (Rundenlimit, ohne Tools) | an |

## 2. Wie wird die Antwortrunde erkannt (AK-3)

Ob eine Runde die Antwort liefert, steht erst fest, wenn das Modell Text statt eines Tool-Aufrufs schreibt. Lösung ohne zusätzliche gleichzeitige LLM-Aufrufe:

1. Zwischenrunden laufen ohne Thinking (`enable_thinking=false`) im „Probe“-Modus.
2. Beginnt das Modell in einer Probe-Runde mit Text (erstes Nicht-Leerzeichen-Token), wird der Strom **sofort abgebrochen**, der Text verworfen (nie gestreamt, nie gespeichert, EC-5).
3. Dieselbe Runde läuft danach erneut **mit** Thinking (Antwortrunde, alle Tools weiter angeboten). Ruft das Modell dort doch ein Tool auf (EC-1), geht es mit der nächsten Zwischenrunde ohne Thinking weiter.
4. Die Wiederholung zählt nicht gegen das Rundenlimit (`TOOL_MAX_ROUNDS`), sonst würde die Antwortrunde das Limit früher auslösen als heute.

Tool-Aufrufe beginnen beim Modell ohne vorangehenden Text; der Abbruch kostet deshalb nur wenige Token, der Prompt-Cache des LLM-Servers macht die Wiederholung beim Vorlauf billig. Runde 1 und die letzte Runde werden nie geprobt (AK-4: ohne Tool-Aufruf genau eine Runde). Erzwungene Tool-Runden (Suchpflicht, Kalender, Listen) unterdrücken Text ohnehin und bleiben ohne Probe.

`OLLAMA_THINK=false`: keine Runde fordert Thinking an, kein Probe-Modus — Verhalten wie bisher (AK-5).

## 3. Streaming und Speicherung (AK-6)

Thinking-Ereignisse entstehen nur in Runden mit Thinking (Runde 1, Antwortrunde); `thinking_text` der Nachricht ist exakt die Summe der gestreamten Thinking-Chunks. Ereignistypen unverändert. Sprache (`strip_links`) nimmt denselben Weg (AK-10); HA-Schnellweg liegt vor der Schleife und ist unberührt (AK-11).

## 4. Bewusst nicht umgesetzt (AK-7 bis AK-9 sind „darf“)

- **Begrenzung der Denklänge:** nicht umgesetzt; das Hauptziel kommt aus dem Wegfall von Thinking in Zwischenrunden. Falls AK-13 live verfehlt wird, wäre das der nächste Schritt (AK-8: Grenze erreicht → trotzdem vollständige Antwort).
- **Parallele Suchen:** nicht umgesetzt; die Nachsuche in Bestände ist vom Ergebnis der vorigen Suche abhängig (PROJ-151), und die Reihenfolge von Statusanzeigen/Kennungen (`S1`, `S2`) bleibt so unverändert.

## 5. Tests

- Neu: `alice-agent/tests/test_thinking_rounds.py` (Fake-LLM): AK-1..6, AK-10, EC-1, EC-2, EC-5.
- `tests/conftest.py`: ein autouse-Fixture setzt `OLLAMA_THINK=False` für die älteren Tests. Sie skripten genau eine LLM-Runde je Schritt und prüfen Tool-Schleife, Quellen usw., nicht Thinking; mit Thinking an würde die Antwortrunde eine zusätzliche gescriptete Runde brauchen. Ihre Aussagen bleiben unverändert grün (AK-12).

## 6. Deploy-Schritte (Mensch)

1. PR mergen, `./scripts/sync-compose.sh`.
2. `alice-agent` neu bauen und starten; nginx neu laden (Container-IP).
3. Keine Migration, keine neuen Variablen.
4. Live-Tests AK-13 bis AK-17.

## 7. Messwerte (AK-13 bis AK-17)

Vom Menschen nach dem Deploy nachzutragen (Referenz 2026-12-09: Median 60,96 s, Inhalt 92,2 %, Quelle 92,2 %, Mail-Inhalt 77,8 %).
