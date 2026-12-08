# PROJ-151: Antwortqualität des Chats — keine Antwort ohne Suche, Quellen vom System, bessere Mail-Treffer

**Erstellt:** 2026-12-08
**Phase:** 4.4

<!-- Der Status steht nur in features/INDEX.md. Diese Datei schreibt nur der Mensch (/write-spec, /refine). -->

Die Messung nach dem Deploy von PROJ-134 (2026-12-08, `features/PROJ-134-agent-kern-ausbauen/design.md` Abschnitt 8) hat die Qualitätsziele verfehlt: Inhaltsquote 80,0 % (Ziel ≥ 90 %), Quellenquote 32,2 %, Mail-Fragen 44,4 % Inhalt, 3 von 90 Antworten mit erfundenen Beträgen ohne jeden Tool-Aufruf. Die Antwortregeln stehen im Prompt, das Modell hält sie nicht zuverlässig ein. Diese Spec verbessert den **einzelnen Chat-Lauf** mit Mechanismen, die nicht vom guten Willen des LLM abhängen. Planung und Sub-Agents für mehrschrittige Fragen bleiben PROJ-148.

Diagnose der Mail-Fehler (2026-12-08, direkt gegen die Suche geprüft):
- Eine Suche nach „Café-Treffen“ findet die Mail „Cafe Treffen …“ nicht; Akzente/Umlaute werden nicht gleichgesetzt. Zusätzlich hat das LLM bei dieser Frage die Mail-Suche gar nicht aufgerufen (nur Wiki und Kalender).
- Weitergeleitete Mails („Fwd: … Ihre Rechnung von <Versorger>“) haben den Nutzer als Absender; ein Absenderfilter auf den ursprünglichen Absender schließt sie aus. Das LLM setzt diesen Filter oft, die gesuchte Mail fällt heraus.
- Das LLM ersetzt die Begriffe des Nutzers durch eigene Umschreibungen („<Versorger> Gas Zähler Abrechnung“ statt „Zählerausbau“) und findet damit die passende Mail nicht, die mit den Originalbegriffen an erster Stelle steht.

## Abhängigkeiten
- Benötigt: PROJ-134 (Agent-Kern: Tool-Registry, Tool-Schleife, Antwortregeln, Messwerte) — deployt
- Benötigt: PROJ-128 (Such-Tools `alice-search-tools`), PROJ-132 (Wiki-Tool), PROJ-121 (Archivzugriff nur `admin`/`haushalt`)
- Mess-Skript `alice-agent-eval` (PROJ-133/134) und der Katalog mit 30 Fragen (außerhalb des Repos)
- Wird gebraucht von: PROJ-148 (Planung und Sub-Agents baut auf diesem Stand auf)

## User Stories
- Als Haushaltsmitglied (`haushalt`/`admin`) möchte ich, dass Alice Fragen zu meinen Rechnungen, Dokumenten, Mails und Wiki-Inhalten nur nach einer Suche beantwortet, damit sie keine Beträge oder Daten erfindet.
- Als Haushaltsmitglied möchte ich unter jeder Antwort aus dem Archiv die genutzten Quellen sehen, damit ich die Aussage nachprüfen kann — auch bei Summen und Zählungen.
- Als Haushaltsmitglied möchte ich, dass Alice eine Mail findet, auch wenn ich ein Wort anders schreibe (mit/ohne Akzent oder Umlaut) oder die Mail weitergeleitet wurde.
- Als Haushaltsmitglied möchte ich, dass Alice erst „nichts gefunden“ sagt, wenn sie in Mails, Dokumenten und Wiki gesucht hat.
- Als Nutzer möchte ich, dass Smalltalk, Rechnen, Smart Home, Kalender, Listen und Timer genauso schnell bleiben wie heute.

## Außerhalb des Umfangs
- Plan-Schritt, Teilaufgaben, Sub-Agents, mehrschrittige Zerlegung (PROJ-148)
- Ausführungsprotokoll mit vollen Tool-Ein- und Ausgaben (PROJ-149), sichtbare Agent-Schritte (PROJ-135)
- Nachträgliche Prüfung und Neuerzeugung fertiger Antworten (verworfen zugunsten der Vorbeugung, siehe Product Decisions)
- Neue Ansichten in der WebApp (eine eigene Quellansicht für Dokumente/Mails); verlinkt wird nur auf vorhandene Ziele
- Quellen in gesprochenen Antworten (Voice PE)
- Wechsel des Modells, Thinking-Einstellung, Fine-Tuning
- Datenqualität im Archiv (Wertpapiere PROJ-147, Wiki-Nachlauf PROJ-146), Änderungen am Messkatalog
- HA-Schnellpfad (Erkennung und Rechteprüfung) — eigenes Thema
- Gäste und nicht erkannte Sprecher: Verhalten unverändert (kein Archivzugriff, PROJ-121)

## Akzeptanzkriterien

### Keine Antwort zu eigenen Daten ohne Suche (Vorbeugung)
- [ ] AK-1: Angenommen ein Nutzer mit Archivzugriff fragt nach eigenen Daten des Haushalts (Beispiele: „Was hat die Rechnung vom Fahrradhändler vom April 2026 gekostet?“, „Was hat die Teilnahme an der Konferenz X gekostet?“, „Wann kam die Mail vom Verein?“, „Welche Kündigungsfrist hat mein Mietvertrag?“), wenn die Anfrage verarbeitet wird, dann ruft das LLM in der ersten Runde mindestens ein Such- oder Abfrage-Tool des Archivs oder Wikis auf (erzwungen, nicht nur per Prompt). Test: ein Fake-LLM, das ohne Zwang direkt antworten würde, bekommt die erste Runde mit Tool-Pflicht.
- [ ] AK-2: Angenommen eine Anfrage ohne Bezug zu eigenen Daten (Beispiele: „Hallo“, „Erzähl einen Witz“, „Wie viel sind 15 % von 80?“, „Was ist die Hauptstadt von Frankreich?“, „Mach das Licht im Büro an“, „Was steht morgen im Kalender?“, „Setz Milch auf die Einkaufsliste“, „Stell einen Timer auf 5 Minuten“), wenn sie verarbeitet wird, dann wird keine Suche erzwungen und Kalender-, Listen-, Timer- und HA-Verhalten sind unverändert (bestehende Tests grün).
- [ ] AK-3: Angenommen die Entscheidung „eigene Daten oder nicht“ ist unsicher, wenn die Anfrage verarbeitet wird, dann wird gesucht (im Zweifel suchen). Die Factory legt im Test eine Liste mit mindestens 20 Beispielsätzen je Seite fest (darunter die aus AK-1 und AK-2); alle werden richtig eingeordnet.
- [ ] AK-4: Angenommen eine beliebige Anfrage, wenn die Vorabentscheidung läuft, dann kostet sie höchstens 300 ms (gemessen im Test ohne Netzwerkdienste) und startet keinen eigenen LLM-Lauf; der HA-Schnellpfad wird davon nicht verzögert.
- [ ] AK-5: Angenommen ein Nutzer ohne Archivzugriff (Gast, nicht erkannter Sprecher) stellt eine Frage aus AK-1, wenn sie verarbeitet wird, dann wird keine Suche erzwungen und das Verhalten ist unverändert zu PROJ-121 (Ablehnung des Archivzugriffs).

### Erst nach allen Beständen „nichts gefunden“
- [ ] AK-6: Angenommen eine Frage zu eigenen Daten und die ersten Suchen liefern nichts Passendes (leeres Ergebnis), wenn die Anfrage weiterläuft, dann wird in den noch nicht durchsuchten Beständen gesucht (Mails, Dokumente, Wiki), bevor die Antwort „nichts gefunden“ lautet. Eine Antwort „nichts gefunden“ ohne Suche in allen drei Beständen gibt es nicht (Test mit Fake-LLM, das nach einer leeren Suche aufgeben will). Das Rundenlimit aus PROJ-134 gilt weiter.
- [ ] AK-7: Angenommen alle drei Bestände wurden ohne Treffer durchsucht, wenn die Antwort kommt, dann sagt sie in der Sprache des Nutzers, dass nichts gefunden wurde und wo gesucht wurde, ohne Beträge oder Daten zu nennen; ist der Index unvollständig (`index_backlog`), wird das erwähnt (unverändert).

### Quellen vom System
- [ ] AK-8: Angenommen ein Archiv- oder Wiki-Tool liefert Treffer, wenn das Ergebnis an das LLM geht, dann trägt jeder Treffer eine kurze Kennung, mit der das LLM ihn im Antworttext markieren kann.
- [ ] AK-9: Angenommen eine Summen- oder Zählabfrage (`query_*`, auch `mode='summary'`), wenn sie ein Ergebnis liefert, dann enthält es die zugrunde liegenden Belege (Titel und Kennung) — bei vielen Belegen die ersten (höchstens 10) und die Gesamtzahl.
- [ ] AK-10: Angenommen das LLM markiert im Antworttext Treffer, wenn die Antwort fertig ist, dann ersetzt das System die Markierungen durch eine saubere Darstellung und hängt eine Zeile „Quellen:“ (Bezeichnung in der Sprache des Nutzers) mit Titel jeder markierten Quelle an, in der WebApp mit Link, wo es ein Ziel gibt (Wiki-Seite, Quellansicht der Wiki-Ansicht). Eine markierte Quelle steht nur einmal in der Zeile. Unbekannte Markierungen werden entfernt, nicht angezeigt.
- [ ] AK-11: Angenommen Archiv- oder Wiki-Tools haben Treffer geliefert, aber das LLM markiert keine, wenn die Antwort fertig ist, dann hängt das System die stärksten Treffer der genutzten Tool-Ergebnisse an (höchstens 3) — Rückfall statt Quellenlosigkeit.
- [ ] AK-12: Angenommen keine Archiv- oder Wiki-Tools wurden genutzt oder sie lieferten keine Treffer, wenn die Antwort fertig ist, dann gibt es keine Quellenzeile.
- [ ] AK-13: Angenommen die Anfrage kommt per Sprache (`source=esphome:…`), wenn die Antwort fertig ist, dann enthält sie weder Markierungen noch eine Quellenzeile; die gespeicherte Antwort in der Sitzung darf die Quellen enthalten.
- [ ] AK-14: Angenommen die Quellenzeile wird angefügt, wenn die Antwort gestreamt wird, dann bleibt das SSE-Format unverändert (bestehende Ereignistypen), und die gespeicherte Antwort entspricht dem, was die WebApp angezeigt hat.

### Bessere Treffer in der Suche
- [ ] AK-15: Angenommen eine Mail mit dem Betreff „Cafe Treffen 08.10.“ und ein Dokument mit „Zaehlerausbau“ im Text, wenn mit „Café-Treffen“ bzw. „Zählerausbau“ gesucht wird (und umgekehrt), dann werden sie gefunden: Akzente, Umlaute und ihre Umschreibung (ä/ae, ö/oe, ü/ue, ß/ss) gelten bei allen Archiv-Suchen als gleich.
- [ ] AK-16: Angenommen eine weitergeleitete Mail (Absender ist ein Haushaltsmitglied, im Text steht der ursprüngliche Absender, z. B. „Fwd: Ihre Rechnung von <Versorger>“), wenn mit dem Absenderfilter auf den ursprünglichen Absender gesucht wird, dann wird die Mail gefunden; eine direkte Mail des Absenders weiterhin auch.
- [ ] AK-17: Angenommen der Nutzer nennt konkrete Begriffe (z. B. „Zählerausbau“, eine Nummer, einen Namen), wenn das LLM eine Suche aufruft, deren Suchtext keinen dieser Begriffe enthält, dann wird zusätzlich mit den Begriffen des Nutzers gesucht und beide Ergebnisse gehen an das LLM (Test mit Fake-LLM, das umschreibt).

### Keine Regression
- [ ] AK-18: Angenommen die bestehenden Tests von `alice-chat-stream` und `alice-search-tools`, wenn die Änderung gebaut ist, dann sind alle grün; Tool-Namen, Rechteprüfung und das SSE-Format sind unverändert, und `alice-agent-eval` misst weiterhin unverändert (Quelle zählt nur im Antworttext).

### Live-Tests nach Deploy (Mensch)
- [ ] AK-19 (Live-Test nach Deploy): Angenommen der Katalog mit 30 Fragen und die Messbedingungen wie in PROJ-134 (Thinking aus, LLM-Hintergrunddienste angehalten, Mittel aus 3 Läufen mit `alice-agent-eval`), wenn der Chat gemessen wird, dann gilt: Inhaltsquote ≥ 90 %, Quellenquote ≥ 80 %, Mail-Inhaltsquote ≥ 80 %, Median der Antwortzeit ≤ 17,3 s. Die Werte kommen in `design.md`.
- [ ] AK-20 (Live-Test nach Deploy): Angenommen dieselben drei Läufe, wenn die Ergebnisdateien geprüft werden, dann gibt es keine Antwort mit konkreten Beträgen, Daten oder Zahlen ohne Tool-Aufruf (0 von 90).
- [ ] AK-21 (Live-Test nach Deploy): Angenommen der Admin fragt in der WebApp „Hallo, wie geht's?“, „Mach das Licht im Büro an“ und „Was steht morgen im Kalender?“, wenn die Antworten kommen, dann ohne Archivsuche, ohne Quellenzeile und gefühlt so schnell wie vorher.

## Edge Cases
- EC-1: Die erzwungene Suche liefert ein Fehlerergebnis (Suche nicht erreichbar): Alice sagt, dass die Suche gerade nicht verfügbar ist, und erfindet nichts (bestehende Regel aus PROJ-128); kein Rückfall auf eine Antwort ohne Tool.
- EC-2: Kontext-Überlauf oder Rundenlimit während der Suche in allen Beständen (AK-6): es gelten die Regeln aus PROJ-134 (Antwort mit Hinweis auf Unvollständigkeit); Quellen der bis dahin genutzten Treffer werden trotzdem angehängt.
- EC-3: Gemischte Anfrage („Mach das Licht an und sag mir, was die Rechnung vom Fahrradhändler gekostet hat“): der Teil zu eigenen Daten löst die Suchpflicht aus, der HA-Teil läuft wie bisher.
- EC-4: Das LLM markiert eine Kennung, die zu einem Treffer eines früheren Tool-Aufrufs derselben Anfrage gehört: gilt als gültig; Kennungen aus früheren Anfragen der Sitzung nicht.
- EC-5: Antwort auf Englisch (`sprache=en`): Quellenzeile „Sources:“, Hinweistexte auf Englisch.
- EC-6: Sehr viele Belege bei einer Summe (z. B. 300 Abrechnungen): das Ergebnis enthält höchstens 10 Belege und die Gesamtzahl; die Kürzung aus PROJ-134 greift unverändert, wenn das Ergebnis trotzdem zu groß ist.
- EC-7: Ein Wiki-Treffer und ein Dokument-Treffer zeigen auf dieselbe Quelle: die Quelle steht einmal in der Zeile.

## Technische Anforderungen
- Vorabentscheidung „eigene Daten“: höchstens 300 ms, kein zusätzlicher LLM-Lauf; Smalltalk, Kalender, Listen, Timer und HA-Schnellpfad ohne spürbare Verzögerung
- Erzwingen über den vorhandenen Mechanismus der Tool-Pflicht in der ersten Runde (wie bei Kalender/Listen), nicht nur über den Prompt
- Kein neuer Container; Änderungen in `alice-chat-stream` und `alice-search-tools`
- Test nur mit Fake-LLM und Wegwerf-Datenbanken; die echte Antwortqualität prüfen AK-19 bis AK-21

## Offene Fragen
- (keine)

## Product Decisions
- Eigenes Feature vor PROJ-148 statt Teil davon: zuerst den einzelnen Chat-Lauf verlässlich machen, PROJ-148 baut für Mehrschrittiges darauf auf (2026-12-08)
- Vorbeugung statt Nachprüfung: bei Fragen zu eigenen Daten Suchpflicht in der ersten Runde; das Puffern und Neuerzeugen fertiger Antworten kostet Streaming und Zeit (2026-12-08)
- Im Zweifel suchen: eine überflüssige Suche kostet Sekunden, eine erfundene Zahl Vertrauen; Grenze 300 ms für die Vorabentscheidung, kein LLM-Lauf (2026-12-08)
- Quellen per Markierung durch das LLM mit Rückfall des Systems (höchstens 3 stärkste Treffer); pauschales Anhängen aller Treffer verworfen, weil eine Suche oft unpassende Treffer liefert (2026-12-08)
- Bei Sprache keine Quellen: die Quelle steht in der Sitzung der WebApp (2026-12-08)
- Summen und Zählungen liefern Belege mit, sonst hat das LLM bei mehrschrittigen Fragen keine Quelle zum Nennen (2026-12-08, Quellenquote mehrschrittig 0 %)
- Mail-Korrekturen mechanisch: Akzente/Umlaute gleichsetzen, Absenderfilter erfasst Weiterleitungen, Originalbegriffe des Nutzers zusätzlich suchen (Diagnose 2026-12-08)
- Zielwerte: Inhalt ≥ 90 %, Quelle ≥ 80 % (höher als 57,8 % in PROJ-134, weil die Quellenzeile vom System kommt), Mail-Inhalt ≥ 80 %, 0 erfundene Antworten, Median ≤ 17,3 s (2026-12-08)
- Katalogfrage mail-3 ist korrekt (Mail vom 27.10. existiert als Weiterleitung); kein Katalogfehler (2026-12-08)
