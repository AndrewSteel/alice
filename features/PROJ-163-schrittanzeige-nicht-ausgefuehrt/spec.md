# PROJ-163: Schrittanzeige meldet „Ausgeführt“ nur bei echter Ausführung

**Erstellt:** 2026-12-20
**Phase:** 4.4

<!-- Der Status steht nur in features/INDEX.md. Diese Datei schreibt nur der Mensch (/write-spec, /refine). -->

Ausgangslage: Die Schritte im Chat (PROJ-135) zeigen bei Home Assistant „Ausgeführt“ mit grünem Haken, obwohl nichts geschaltet wurde. Beobachtet am 2026-12-20:
- **LLM-Weg (`home_assistant`-Tool):** Ein Schritt gilt als erfolgreich, sobald das Ergebnis keinen Fehler meldet. Die Ergebnisse „keine Berechtigung“, „Raum fehlt (Rückfrage)“, „Befehl nicht erkannt“ und „Bestätigung nötig (Schloss/Alarmanlage)“ melden keinen Fehler. Die Zusammenfassung lautet dann fest „Ausgeführt“.
- **HA-Schnellweg:** Ein Schritt ohne Ergebnis (z. B. Rückfrage „In welchem Raum …?“) gilt als erfolgreich und zeigt „Ausgeführt“.

Ziel: Abgelehnte und nicht ausgeführte Aufrufe sind in der Schrittanzeige als solche erkennbar.

## Abhängigkeiten
- Benötigt: PROJ-135 (Agent-Schritte im Chat sichtbar) — Schrittanzeige, Sammelzeile, Speichern und Neuladen der Schritte
- Benötigt: PROJ-134 (Agent-Kern) — `home_assistant`-Tool mit Berechtigungsprüfung

## User Stories
- Als Haushaltsmitglied (`haushalt`/`admin`) möchte ich an der Schrittanzeige sofort sehen, ob Home Assistant einen Befehl wirklich ausgeführt hat, damit ich mich nicht auf ein falsches „Ausgeführt“ verlasse.
- Als Haushaltsmitglied möchte ich bei einem nicht ausgeführten Befehl den Grund sehen (keine Berechtigung, Raum fehlt, nicht erkannt, Bestätigung nötig), damit ich weiß, was ich anders sagen oder einstellen muss.
- Als Haushaltsmitglied möchte ich bei einem Befehl mit mehreren Teilen sehen, welcher Teil ausgeführt wurde und welcher nicht.
- Als Haushaltsmitglied mit anderer Spracheinstellung möchte ich diese Texte in meiner Sprache lesen.

## Außerhalb des Umfangs
- Kalender- und Listen-Tools: Ihre Rückfragen („Löschen bestätigen?“, „mehrdeutig“ usw.) haben schon eigene Texte; Anzeige bleibt wie bisher
- MCP-Tools und alle übrigen eigenen Tools
- Änderungen an der gesprochenen bzw. geschriebenen Antwort von Alice, an der Tool-Auswahl und an dem, was das LLM als Tool-Ergebnis bekommt
- Änderungen an Messwerten (Prometheus `outcome` der Tool-Aufrufe) und an `alice-agent-eval`
- Nachträgliche Korrektur gespeicherter Schritte aus Sitzungen vor diesem Feature
- Fehlerkennungen des Schnellwegs selbst (PROJ-164) und Berechtigungsprüfung im Schnellweg (PROJ-153)
- Gast-Konten in der WebApp (Gäste nur per Sprache)

## Akzeptanzkriterien

### Zustand „Nicht ausgeführt“ (LLM-Weg, `home_assistant`-Tool)
- [ ] AK-1: Angenommen ein `home_assistant`-Aufruf, bei dem der Nutzer für das Zielgerät keine Steuerberechtigung hat (gemocktes HA, Berechtigung in der Test-Datenbank verweigert), wenn der Schritt angezeigt wird, dann zeigt die eingeklappte Zeile das Warnsymbol (nicht den Haken) und die Zusammenfassung „Nicht ausgeführt: keine Berechtigung“ / „Not executed: no permission“; an HA wurde kein Schaltbefehl gesendet.
- [ ] AK-2: Angenommen ein `home_assistant`-Aufruf, der eine Raum-Rückfrage auslöst (Gerät ohne Raum, mehrere Kandidaten), wenn der Schritt angezeigt wird, dann zeigt er das Warnsymbol und „Nicht ausgeführt: Raum fehlt“ / „Not executed: room missing“.
- [ ] AK-3: Angenommen ein `home_assistant`-Aufruf, dessen Befehl nicht erkannt wird (auch: Timer-Befehl an dieses Werkzeug, fehlender oder ungültiger Wert), wenn der Schritt angezeigt wird, dann zeigt er das Warnsymbol und „Nicht ausgeführt: Befehl nicht erkannt“ / „Not executed: command not recognised“.
- [ ] AK-4: Angenommen ein `home_assistant`-Aufruf für ein Schloss oder eine Alarmanlage (Bestätigungspflicht), wenn der Schritt angezeigt wird, dann zeigt er das Warnsymbol und „Nicht ausgeführt: Bestätigung nötig“ / „Not executed: confirmation required“.
- [ ] AK-5: Angenommen ein `home_assistant`-Aufruf, bei dem alle Teile ausgeführt wurden und HA Erfolg meldet, wenn der Schritt angezeigt wird, dann zeigt er wie bisher den Haken und „Ausgeführt“ / „Executed“. „Ausgeführt“ erscheint nur in diesem Fall.
- [ ] AK-6: Angenommen ein nicht ausgeführter Schritt (AK-1 bis AK-4), wenn er aufgeklappt wird, dann zeigt er Werkzeug, Argumente und Dauer wie in PROJ-135 und statt der Ergebnis-Zusammenfassung den Grund; es erscheint kein Fehlertext für einen technischen Fehler.
- [ ] AK-7: Angenommen ein echter technischer Fehler (HA nicht erreichbar oder nicht konfiguriert, alle ausgeführten Teile von HA mit Fehler beantwortet, Befehl fehlt), wenn der Schritt angezeigt wird, dann wird er wie bisher als fehlgeschlagen mit Fehlertext angezeigt (PROJ-135 AK-10), nicht als „Nicht ausgeführt“.

### Teilweise ausgeführt
- [ ] AK-8: Angenommen ein Befehl mit mehreren Teilen, von denen mindestens einer ausgeführt und mindestens einer nicht ausgeführt wurde (abgelehnt, Raum fehlt, nicht erkannt, Bestätigung nötig oder von HA mit Fehler beantwortet), wenn der Schritt angezeigt wird, dann zeigt er das Warnsymbol und „Teilweise ausgeführt“ / „Partially executed“.
- [ ] AK-9: Angenommen ein Teilbefehl für mehrere Geräte eines Raums, bei dem für einen Teil der Geräte die Berechtigung fehlt, wenn der Schritt angezeigt wird, dann gilt er nach AK-8 als „Teilweise ausgeführt“.
- [ ] AK-10: Angenommen ein Schritt mit „Teilweise ausgeführt“ oder ein nicht ausgeführter Schritt mit mehreren Teilen, wenn er aufgeklappt wird, dann steht pro Teilbefehl der Befehl und sein Ergebnis in der Sprache des Nutzers (z. B. „Licht im Büro an: ausgeführt“, „Rollo im Schlafzimmer runter: keine Berechtigung“); bei verweigerten Geräten innerhalb eines Teils werden diese Geräte genannt.
- [ ] AK-11: Angenommen alle Teile eines Befehls wurden nicht ausgeführt, aus verschiedenen Gründen, wenn der Schritt angezeigt wird, dann lautet die Zusammenfassung „Nicht ausgeführt“ / „Not executed“ ohne Einzelgrund; die Gründe stehen aufgeklappt pro Teil nach AK-10.

### HA-Schnellweg
- [ ] AK-12: Angenommen ein Befehl über den Schnellweg, der mit einer Rückfrage endet (z. B. „In welchem Raum …?“) oder bei dem nichts geschaltet wurde (leere Ergebnisliste), wenn der Schritt „Home Assistant (Schnellweg)“ angezeigt wird, dann zeigt er das Warnsymbol und „Nicht ausgeführt“ mit Grund, soweit bekannt (z. B. „Raum fehlt“), nicht „Ausgeführt“.
- [ ] AK-13: Angenommen ein Schnellweg-Befehl mit mehreren Teilen, von denen einer erfolgreich und einer erfolglos war, wenn der Schritt angezeigt wird, dann gelten AK-8 und AK-10.
- [ ] AK-14: Angenommen ein Schnellweg-Befehl, bei dem alle Teile erfolgreich geschaltet wurden, wenn der Schritt angezeigt wird, dann zeigt er wie bisher Haken und „Ausgeführt“.
- [ ] AK-15: Angenommen der HA-Schnellweg, wenn die Server-Antwortzeit mit und ohne diese Änderung verglichen wird (gemocktes HA, Mittel über mindestens 20 Aufrufe), dann ist sie um höchstens 5 ms länger.

### Sammelzeile, Sprache, Neuladen
- [ ] AK-16: Angenommen eine abgeschlossene Anfrage mit mindestens zwei Schritten, von denen mindestens einer „Nicht ausgeführt“ oder „Teilweise ausgeführt“ ist, wenn die Sammelzeile angezeigt wird, dann zeigt sie das Warnsymbol (wie bei einem fehlgeschlagenen Schritt, PROJ-135 AK-18).
- [ ] AK-17: Angenommen die Spracheinstellung Englisch bzw. Deutsch, wenn die Texte aus AK-1 bis AK-14 angezeigt werden, dann sind sie in dieser Sprache; alle festen Texte der WebApp kommen aus der i18n-Schicht.
- [ ] AK-18: Angenommen eine Sitzung mit nicht ausgeführten oder teilweise ausgeführten Schritten (WebApp oder Voice PE), wenn sie neu geladen bzw. in der WebApp geöffnet wird, dann erscheinen die Schritte mit demselben Zustand, Grund und denselben Teilergebnissen, in der aktuellen Spracheinstellung.
- [ ] AK-19: Angenommen eine Sitzung von vor diesem Feature, wenn sie geladen wird, dann wird sie unverändert wie bisher angezeigt, ohne Fehler.

### Kompatibilität
- [ ] AK-20: Angenommen die bestehenden Abnehmer des Chat-Streams (`alice-speech-gateway` `chat_client`, `alice-agent-eval`), wenn sie den Stream nach dieser Änderung lesen, dann funktionieren sie unverändert (keine zusätzliche Ansage, keine Änderung an Messwerten, keine Fehler durch neue Felder).
- [ ] AK-21: Angenommen eine Anfrage mit `home_assistant`-Aufruf, wenn sie mit und ohne diese Änderung verarbeitet wird (Fake-LLM, gleiche Tool-Aufrufe), dann sind die an das LLM gesendeten Nachrichten (inkl. Tool-Ergebnis) und der Antworttext identisch.
- [ ] AK-22: Angenommen die bestehenden Tests von `alice-agent`, `alice-speech-gateway` und `alice-agent-eval` sowie der Frontend-Build, wenn die Änderung gebaut ist, dann sind alle grün.

### Live-Test nach Deploy
- [ ] AK-23 (Live-Test nach Deploy): Angenommen ein Nutzer ohne Steuerberechtigung für ein Gerät bittet in der WebApp, es zu schalten, wenn die Antwort fertig ist, dann zeigt der Schritt „Nicht ausgeführt: keine Berechtigung“ mit Warnsymbol, und nach dem Neuladen ist es gleich.
- [ ] AK-24 (Live-Test nach Deploy): Angenommen ein Befehl, der über den Schnellweg die Rückfrage „In welchem Raum …?“ auslöst, wenn die Sitzung in der WebApp angezeigt wird, dann zeigt der Schnellweg-Schritt „Nicht ausgeführt“ statt „Ausgeführt“.

## Edge Cases
- EC-1: Ein Teil wurde ausgeführt, HA meldet aber für ein Gerät keinen Erfolg: zählt als nicht ausgeführter Teil (AK-8), nicht als technischer Fehler des ganzen Schritts, solange mindestens ein Teil ausgeführt wurde.
- EC-2: Die Berechtigungsabfrage selbst schlägt fehl (Datenbank nicht erreichbar): das Gerät gilt wie heute als verweigert (fail closed) und erscheint als „keine Berechtigung“.
- EC-3: Ein Ergebnis hat einen unbekannten Status (z. B. neuer Status aus einer späteren Änderung): der Teil gilt als nicht ausgeführt mit allgemeinem Grund, nie als „Ausgeführt“.
- EC-4: Das LLM ruft `home_assistant` in einer Anfrage mehrmals auf: Jeder Schritt bekommt seinen eigenen Zustand.
- EC-5: Gerätenamen oder Befehlsteile enthalten Markdown/HTML: Sie werden als reiner Text angezeigt (wie PROJ-135 EC-8).
- EC-6: Die Spracheinstellung wird zwischen Anfrage und Neuladen geändert: Zustand und Gründe folgen der neuen Einstellung; Befehlstexte und Gerätenamen bleiben, wie sie waren.

## Technische Anforderungen
- Kein neuer Container.
- Der HA-Schnellweg wird um höchstens 5 ms langsamer (AK-15).
- Stream-Änderungen rückwärtskompatibel (AK-20); was das LLM sieht, bleibt gleich (AK-21).

## Offene Fragen
- (keine)

## Product Decisions
- Dritter Zustand „Nicht ausgeführt“ mit Warnsymbol und kurzem Grund statt Darstellung als Fehler: Abgelehnt oder Rückfrage ist kein technischer Ausfall; Fehlertexte bleiben echten Fehlern vorbehalten (2026-12-20).
- Nur Home Assistant (Tool im LLM-Weg und Schnellweg): Kalender und Listen haben schon eigene, zutreffende Rückfrage-Texte (2026-12-20).
- Gemischte Ergebnisse als „Teilweise ausgeführt“ mit Warnsymbol, aufgeklappt pro Teilbefehl: „Ausgeführt“ mit Haken nur, wenn alles ausgeführt wurde (2026-12-20).
- Sammelzeile zeigt das Warnsymbol auch bei nicht oder teilweise ausgeführten Schritten: Wer nur die Sammelzeile sieht, soll nicht übersehen, dass etwas nicht geschaltet wurde (2026-12-20).
- Antwort von Alice, LLM-Eingaben und Messwerte bleiben unverändert: Das Feature korrigiert nur die Anzeige; die Antwort meldet die Ablehnung bereits (2026-12-20).
- Alte Sitzungen werden nicht nachträglich korrigiert: Kein Migrationsaufwand, Fehler betrifft nur die Anzeige (2026-12-20).
