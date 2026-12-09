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

Messung am 2026-12-09 nach dem Deploy mit `alice-agent-eval`, 3 Läufe über den Katalog mit 30 Fragen, Alltagsbedingungen wie bei der Referenz (`OLLAMA_THINK=true`, alle Dienste und Hintergrunddienste laufen).

| Kriterium | Ziel | Gemessen | Referenz | Ergebnis |
|---|---|---|---|---|
| AK-13 Median der Antwortzeit | ≤ 30 s | 92,06 s, Maximum im Mittel 187,21 s | 60,96 s / 159,81 s | **verfehlt, schlechter als vorher** |
| AK-14 Inhalt | ≥ 90 % | 95,6 % (96,7 / 93,3 / 96,7) | 92,2 % | erfüllt |
| AK-14 Quelle | ≥ 85 % | 92,2 % (93,3 / 90,0 / 93,3) | 92,2 % | erfüllt |
| AK-14 Mail-Inhalt | ≥ 75 % | 77,8 % | 77,8 % | erfüllt |
| AK-15 bis AK-17 | | nicht geprüft (Rollback) | | offen |

Werte je Kategorie: Dokument 100 % Inhalt / 91,7 % Quelle, mehrschrittig 100 / 96,7, Mail 77,8 / 77,8, Wiki 100 / 100.

## 8. Ursache (Logs des LLM-Gateways, 2026-12-09)

- **Warteschlange:** Jeder LLM-Aufruf des Chats (`caller=chat-stream`) wartet unter Alltagslast im Schnitt 8 bis 11 s (`wait_ms`), weil die Bildverarbeitung (PROJ-125) 150 bis 350 Hintergrundanfragen pro Stunde schickt und eine laufende Hintergrundanfrage (5 bis 20 s) nicht unterbrochen wird. Das galt schon bei der Referenzmessung (10–14 Uhr: 8,0 bis 9,1 s je Aufruf); ohne Hintergrundlast (7 Uhr, Messung von PROJ-151) lag die Wartezeit bei 0,25 s. Bei rund 5 LLM-Aufrufen je Frage sind das etwa 45 s der 61 s Referenz.
- **Probe-Runden:** 111 abgebrochene Probe-Runden (`client_abort`) bei 90 Fragen. Ein Abbruch kam im Median erst nach 6,0 s Vorlauf (Einlesen der Tool-Ergebnisse), dazu die Wartezeit. Die Wiederholung mit Thinking wartet erneut und muss den Kontext neu einlesen, weil zwischendurch eine Hintergrundanfrage denselben Slot des LLM-Servers belegt hat (kein Prompt-Cache-Treffer). Mehrkosten etwa 20 bis 30 s je Frage, deutlich mehr als der Wegfall von Thinking in Zwischenrunden spart.
- **Folgerung:** Nicht Thinking, sondern die Wartezeit hinter Hintergrundanfragen bestimmt die Antwortzeit im Alltag. Jeder zusätzliche LLM-Aufruf je Frage ist unter Last teuer.

## 9. Deployment und Rollback (2026-12-09)

- **Ausgerollt:** PR #64 nach `sync-compose`, `alice-agent` neu gebaut, nginx neu geladen. Messung wie in Abschnitt 7.
- **Rollback (Entscheidung des Menschen):** Commit `c0bce94` stellt `app/streaming.py` und die Tests auf den Stand vor PR #64 zurück (`test_thinking_rounds.py` entfernt, Fixture in `conftest.py` entfernt). Sync, `alice-agent` neu gebaut, nginx neu geladen, Health ok. `design.md` und `qa-report.md` bleiben als Dokumentation.
- **Folge:** PROJ-152 ist verworfen. Das eigentliche Problem geht PROJ-154 an (Vorrang für den Chat im LLM-Gateway). PROJ-148 bleibt zurückgestellt; die mehrschrittigen Fragen lagen auch in dieser Messung bei 100 % Inhalt und 96,7 % Quelle.
