# PROJ-152: Antwortzeit des Chats — Thinking nur, wo es zählt, weniger Wartezeit bei Archivfragen

**Erstellt:** 2026-12-09
**Phase:** 4.4

<!-- Der Status steht nur in features/INDEX.md. Diese Datei schreibt nur der Mensch (/write-spec, /refine). -->

PROJ-151 hat die Antwortqualität verbessert, aber das Zeitziel verfehlt (Median 22,8 s statt ≤ 17,3 s, gemessen **ohne** Thinking und mit angehaltenen Hintergrunddiensten). Eine Referenzmessung unter Alltagsbedingungen am 2026-12-09 (Thinking an, alle Dienste laufen, Katalog mit 30 Fragen, 3 Läufe mit `alice-agent-eval`) ergab:

| Wert | Referenz 2026-12-09 |
|---|---|
| Median der Antwortzeit (Mittel über 3 Läufe) | **60,96 s** |
| Maximum (Mittel über 3 Läufe) | 159,81 s |
| Inhaltsquote | 92,2 % (90,0 / 90,0 / 96,7) |
| Quellenquote | 92,2 % (86,7 / 93,3 / 96,7) |
| Mail: Inhalt / Quelle | 77,8 % / 77,8 % |
| Dokument / mehrschrittig / Wiki: Inhalt | 100,0 % / 93,3 % / 94,4 % |

Heute denkt das Modell in **jeder** LLM-Runde der Tool-Schleife (im Schnitt 2,7 Tool-Aufrufe je Frage, maximal 7). Die Denkphasen kosten gegenüber der Messung ohne Thinking etwa 38 s je Frage. Diese Spec halbiert die Antwortzeit unter Alltagsbedingungen, ohne die Qualität von PROJ-151 aufzugeben.

## Abhängigkeiten
- Benötigt: PROJ-151 (Antwortqualität des Chats) — Suchpflicht, Nachsuche in allen Beständen, Quellenzeile; Verhalten bleibt erhalten
- Benötigt: PROJ-134 (Agent-Kern ausbauen) — Tool-Schleife, Rundenlimit
- Benötigt: PROJ-133 (`alice-agent-eval`) — Messung mit dem Fragenkatalog
- Danach: PROJ-148 (Planung und Sub-Agents für mehrschrittige Fragen)

## User Stories
- Als Haushaltsmitglied möchte ich auf eine Frage zu unseren Rechnungen, Mails oder Dokumenten in etwa der halben Zeit eine Antwort bekommen, damit ich den Chat im Alltag nutze statt selbst zu suchen.
- Als Haushaltsmitglied möchte ich per Sprache (Voice PE) genauso schnell eine Antwort bekommen wie in der WebApp, weil ich dort keinen Fortschritt sehe und Warten mehr stört.
- Als Admin möchte ich, dass die schnellere Antwort nicht auf Kosten der Inhalts- und Quellenqualität geht, die PROJ-151 erreicht hat.

## Außerhalb des Umfangs
- Planung und Sub-Agents für mehrschrittige Fragen (PROJ-148)
- Lücken im HA-Schnellweg und Berechtigungsprüfung dort (PROJ-153); der HA-Schnellweg bleibt unverändert
- Wechsel des Modells oder der Hardware; Änderungen am LLM-Gateway außerhalb dessen, was die Tool-Schleife pro Aufruf mitschickt
- Thinking global abschalten (`OLLAMA_THINK=false` bleibt als Schalter, wie er ist, ist aber nicht der Weg zum Ziel)
- Änderungen an Suchqualität, Quellenzeile, Suchpflicht oder Rechteprüfung aus PROJ-151/PROJ-121
- Neue Anzeige in der WebApp (z. B. Fortschrittsbalken); das SSE-Format bleibt
- Pflege des Fragenkatalogs (Dokumenttitel als erwartete Quellen) — eigene Aufgabe auf dem Server

## Akzeptanzkriterien

### Thinking nur in der ersten Runde und in der Antwortrunde
- [ ] AK-1: Angenommen Thinking ist eingeschaltet (`OLLAMA_THINK=true`) und eine Anfrage durchläuft die Tool-Schleife, wenn die erste LLM-Runde (Tool-Auswahl) läuft, dann ist Thinking für diese Runde aktiv. Test mit Fake-LLM: der Aufruf der ersten Runde fordert Thinking an.
- [ ] AK-2: Angenommen Thinking ist eingeschaltet und eine Anfrage braucht mehrere Tool-Runden, wenn eine Zwischenrunde läuft (weder erste Runde noch Runde, aus der der Antworttext an den Nutzer kommt), dann ist Thinking für diese Runde aus. Test mit Fake-LLM, das in Runde 1, 2 und 3 je ein Tool aufruft und in Runde 4 antwortet: Runden 2 und 3 fordern kein Thinking an.
- [ ] AK-3: Angenommen Thinking ist eingeschaltet, wenn der Antworttext für den Nutzer entsteht (auch wenn das Rundenlimit aus PROJ-134 die Antwort erzwingt), dann entsteht er mit Thinking. Hinweis: Ob eine Runde die Antwortrunde wird, entscheidet das Modell erst in der Runde selbst — wie das gelöst wird, legt die Factory in `design.md` fest. Test mit Fake-LLM: die Runde, deren Text gestreamt wird, hat Thinking angefordert; Text aus einer Runde ohne Thinking wird nicht als Antwort ausgegeben.
- [ ] AK-4: Angenommen eine Anfrage ohne Tool-Aufruf (z. B. Smalltalk), wenn sie beantwortet wird, dann mit Thinking und in genau einer LLM-Runde wie bisher (keine zusätzliche Runde).
- [ ] AK-5: Angenommen Thinking ist ausgeschaltet (`OLLAMA_THINK=false`), wenn eine Anfrage verarbeitet wird, dann fordert keine Runde Thinking an (unverändert zu heute).
- [ ] AK-6: Angenommen die WebApp zeigt eine Anfrage mit mehreren Tool-Runden, wenn gestreamt wird, dann kommen Thinking-Ereignisse nur aus der ersten Runde und der Antwortrunde; Tool-Statusanzeigen kommen wie bisher; das SSE-Format (Ereignistypen) ist unverändert. Der gespeicherte Thinking-Text der Nachricht enthält genau das, was gestreamt wurde.

### Weitere Beschleunigung
- [ ] AK-7: Die Factory darf zusätzlich die Länge der Denkphasen begrenzen, voneinander unabhängige Suchen parallel ausführen (z. B. die Nachsuche in Mails, Dokumenten und Wiki aus PROJ-151 AK-6) und Runden einsparen. Angenommen eine dieser Maßnahmen ist umgesetzt, wenn die bestehenden Tests von `alice-agent` und `alice-search-tools` laufen, dann sind alle grün; insbesondere gelten Suchpflicht, „nichts gefunden erst nach allen drei Beständen“, die zusätzliche Suche mit den Begriffen des Nutzers, Quellenzeile und Rechteprüfung unverändert.
- [ ] AK-8: Angenommen die Länge einer Denkphase ist begrenzt und das Modell erreicht die Grenze, wenn die Runde weiterläuft, dann kommt trotzdem eine Tool-Auswahl bzw. eine vollständige Antwort (kein leerer oder abgebrochener Antworttext). Test mit Fake-LLM, das endlos „denkt“.
- [ ] AK-9: Angenommen Suchen laufen parallel, wenn die Ergebnisse an das LLM gehen, dann sind es dieselben Ergebnisse (Inhalt, Kennungen für die Quellenzeile) wie bei der Ausführung nacheinander, und jede Suche erscheint als eigene Tool-Statusanzeige. Schlägt eine der parallelen Suchen fehl, gehen die anderen Ergebnisse trotzdem an das LLM.

### Sprache und unveränderte Pfade
- [ ] AK-10: Angenommen eine Anfrage per Sprache (`source=esphome:…`), wenn sie die Tool-Schleife durchläuft, dann gelten AK-1 bis AK-9 genauso wie in der WebApp; Links und Quellenzeile fallen wie bisher weg.
- [ ] AK-11: Angenommen eine Anfrage, die den HA-Schnellweg (`HA_FAST`) nimmt, wenn sie verarbeitet wird, dann ist das Verhalten unverändert (kein LLM-Aufruf, bestehende Tests grün).
- [ ] AK-12: Angenommen die bestehenden Tests von `alice-agent`, `alice-search-tools` und `alice-agent-eval`, wenn die Änderung gebaut ist, dann sind alle grün; Tool-Namen, Rechteprüfung, SSE-Format und das Messverfahren von `alice-agent-eval` sind unverändert.

### Live-Tests nach Deploy
- [ ] AK-13 (Live-Test nach Deploy): Angenommen Alltagsbedingungen wie bei der Referenzmessung (Thinking an, alle Dienste und Hintergrunddienste laufen, Katalog mit 30 Fragen, 3 Läufe mit `alice-agent-eval`), wenn der Chat gemessen wird, dann gilt: **Median der Antwortzeit ≤ 30 s** (Referenz 60,96 s). Median, Maximum und Werte je Kategorie kommen in `design.md`.
- [ ] AK-14 (Live-Test nach Deploy): Angenommen dieselben drei Läufe, wenn die Qualität ausgewertet wird, dann gilt: Inhaltsquote ≥ 90 %, Quellenquote ≥ 85 %, Mail-Inhaltsquote ≥ 75 %.
- [ ] AK-15 (Live-Test nach Deploy): Angenommen dieselben drei Läufe, wenn die Ergebnisdateien geprüft werden, dann gibt es keine Antwort mit konkreten Beträgen, Daten oder Zahlen ohne Tool-Aufruf (0 von 90).
- [ ] AK-16 (Live-Test nach Deploy): Angenommen ein Haushaltsmitglied stellt über Voice PE eine Archivfrage (z. B. nach dem Betrag einer bekannten Rechnung), wenn die Antwort kommt, dann ist sie richtig, ohne Quellenzeile und hörbar schneller als vor dem Deploy.
- [ ] AK-17 (Live-Test nach Deploy): Angenommen der Admin fragt in der WebApp eine Archivfrage mit mehreren Suchen, wenn die Antwort gestreamt wird, dann erscheint Thinking nur am Anfang und vor der Antwort, dazwischen nur Tool-Statusanzeigen.

## Edge Cases
- EC-1: Das Modell ruft in der Antwortrunde doch noch ein Tool auf, nachdem schon gedacht wurde: die Schleife läuft weiter, die nächste Zwischenrunde ohne Thinking; die Antwort entsteht wie in AK-3 mit Thinking.
- EC-2: Rundenlimit aus PROJ-134 erreicht: die erzwungene Antwortrunde läuft mit Thinking (AK-3); Hinweis auf Unvollständigkeit und Quellen wie bisher.
- EC-3: Kontext-Überlauf: Regeln aus PROJ-134 unverändert; Thinking-Text zählt nicht zusätzlich gegen das Limit, wenn er nicht an das Modell zurückgeht.
- EC-4: Eine von mehreren parallelen Suchen läuft in einen Timeout: die anderen Ergebnisse gehen an das LLM, die fehlgeschlagene Suche wird wie heute als Tool-Fehler behandelt (AK-9).
- EC-5: Das Modell gibt in einer Zwischenrunde ohne Thinking Text statt eines Tool-Aufrufs aus: der Text wird nicht ungeprüft als Antwort ausgegeben, sondern die Antwort entsteht mit Thinking (AK-3).
- EC-6: Mehrere Nutzer fragen gleichzeitig: Verhalten wie heute (Warteschlange des LLM); die Änderung darf keine zusätzlichen parallelen LLM-Aufrufe pro Anfrage erzeugen, die andere Nutzer stärker blockieren.

## Technische Anforderungen (optional)
- Kein neuer Container
- Gleiches Verhalten für WebApp und Sprache
- Keine zusätzlichen gleichzeitigen LLM-Aufrufe pro Anfrage (EC-6); parallel dürfen nur Tool-Aufrufe (Suchen) laufen
- Test nur mit Fake-LLM und Wegwerf-Datenbanken; Antwortzeit und Antwortqualität prüfen AK-13 bis AK-17 live

## Offene Fragen
- Keine

## Product Decisions
- Messung unter Alltagsbedingungen (Thinking an, alle Dienste laufen) statt wie in PROJ-134/151 ohne Thinking: das ist die Zeit, die der Nutzer erlebt (2026-12-09)
- Referenzmessung vor der Übergabe an die Factory durch den Menschen: Median 60,96 s, Inhalt 92,2 %, Quelle 92,2 %, Mail-Inhalt 77,8 % (2026-12-09)
- Ziel Median ≤ 30 s (Halbierung) statt ursprünglich ≤ 20 s: nach der Referenzmessung wäre ≤ 20 s nur mit fast vollständigem Verzicht auf Thinking erreichbar, was den Qualitätsgewinn bei den Quellen (92,2 % mit Thinking gegenüber 72,2 % ohne) gefährdet (2026-12-09)
- Thinking bleibt in der ersten Runde (Tool-Auswahl und Suchbegriffe sind die wichtigste Entscheidung) und in der Antwortrunde (Zusammenrechnen, Abwägen); in Zwischenrunden fällt es weg, weil Nachsuchen seit PROJ-151 vom System geregelt sind (2026-12-09)
- Die Factory darf zusätzlich die Länge der Denkphasen begrenzen, Suchen parallelisieren und Runden einsparen; welche Mittel, entscheidet sie in `design.md` (2026-12-09)
- Qualitätsgrenze gegen die Referenz, nicht gegen die alten Ziele: Inhalt ≥ 90 %, Quelle ≥ 85 %, Mail-Inhalt ≥ 75 % (Referenz 77,8 %, Spielraum für Schwankungen), 0 erfundene Antworten (2026-12-09)
- Gleiches Verhalten für Sprache und WebApp; gemessen wird über `alice-agent-eval`, Sprache zusätzlich als Live-Test (2026-12-09)
