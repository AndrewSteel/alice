# PROJ-164: Schnellweg führt nur aus, was zum Satz passt — Richtung, Zeitbezug, Timer-Bezug, Domäne

**Erstellt:** 2026-12-20
**Phase:** 4.4

<!-- Der Status steht nur in features/INDEX.md. Diese Datei schreibt nur der Mensch (/write-spec, /refine). -->

Ausgangslage: Der HA-Schnellweg (`HA_FAST`) zerlegt eine Anfrage in Teile und sucht für jeden Teil per Ähnlichkeitssuche die passende Befehlsvorlage. Liegt die Ähnlichkeit über der Schwelle, führt er die Aktion aus. Ob die erkannte Aktion zum Wortlaut passt, prüft er nicht (PROJ-162 prüft nur, ob der Teil eine Frage ist). Drei Fehler aus dem Alltag, alle gleiche Klasse:

- **Richtung:** „Leg eine Automation an: um 23 Uhr Bürolicht aus“ wurde als „Bürolicht einschalten“ erkannt und sofort ausgeführt (2026-12-20). Das „an“ in „Leg … an“ und das „aus“ stehen im selben Satz; außerdem sollte der Befehl gar nicht jetzt gelten.
- **Timer ohne Timer-Bezug (PROJ-158):** „Bis zum nächsten Mal.“ wurde über die Ähnlichkeitssuche als Timer-Abfrage erkannt und in 80 ms mit „Es läuft gerade kein Timer.“ beantwortet, obwohl kein Timer-Wort im Satz stand (2026-12-18).
- **Domäne und Raum (PROJ-153 Teil 1):** „Ich sitze im Büro im Dunkeln, mach es mal heller.“ wird als `switch` ohne Raum erkannt statt als Licht im Büro (2026-12-09).

Dieses Feature prüft jeden Ähnlichkeitstreffer gegen den Wortlaut des Teils. Widerspricht der Satz dem Treffer, führt der Schnellweg nichts aus, und die ganze Anfrage geht an das LLM. Der Schnellweg soll solche Sätze nicht selbst „richtig“ lösen; er soll nur nicht falsch handeln.

## Abhängigkeiten
- Benötigt: PROJ-134 (Agent-Kern): Tool-Schleife, Tool `home_assistant`, System-Prompt
- Benötigt: PROJ-162 (Schnellweg führt keine Fragen aus): derselbe Entscheidungspunkt, dieselbe Umleitung an das LLM, Log-Muster
- Ersetzt: PROJ-158 (Timer-Schnellweg nur mit Timer-Bezug) und PROJ-153 Teil 1 (Fehlerkennung Domäne/Raum); beide aufgegangen in diesem Feature. Offen bleibt PROJ-153 Teil 2 (Berechtigungsprüfung, braucht PROJ-103)
- Verwandt, unabhängig umsetzbar: PROJ-105 (Zeitgesteuerte HA-Befehle): dort entsteht die Ausführung von Befehlen mit Uhrzeit oder Verzögerung; hier werden sie nur nicht mehr sofort ausgeführt
- Verwandt: PROJ-102 (Multi-Intent-Zerlegung): die Zerlegung bleibt, wie sie ist

## User Stories
- Als Haushaltsmitglied möchte ich, dass Alice bei „Schalte um 23 Uhr das Bürolicht aus“ oder „Leg eine Automation an: um 23 Uhr Bürolicht aus“ das Licht nicht sofort ein- oder ausschaltet, damit nichts geschieht, was ich so nicht gesagt habe.
- Als Haushaltsmitglied möchte ich, dass „Mach das Licht aus“ nie als „einschalten“ ausgeführt wird, und umgekehrt, damit die Richtung immer meiner Aussage entspricht.
- Als Haushaltsmitglied möchte ich, dass Sätze ohne Bezug zu einem Timer („Bis zum nächsten Mal.“) keine Timer-Antwort auslösen, damit Alice nicht an der Sache vorbei antwortet.
- Als Haushaltsmitglied möchte ich, dass „Ich sitze im Büro im Dunkeln, mach es mal heller“ nicht auf einem Schalter ohne Raum landet, damit nichts Falsches geschaltet wird.
- Als Haushaltsmitglied möchte ich, dass klare Befehle („Licht an“, „Stell einen Timer auf 5 Minuten“) weiter sofort und schnell ausgeführt werden.
- Als Betreiber möchte ich im Log sehen, wann und warum ein Treffer abgelehnt wurde, damit ich prüfen kann, ob die Regeln zu oft oder zu selten greifen.

## Außerhalb des Umfangs
- Den Satz im Schnellweg „richtig“ lösen (z. B. „mach es heller“ → Licht im Büro): Der Schnellweg lehnt nur ab; das LLM löst den Satz
- Zeitgesteuerte Geräte-Befehle ausführen („um 23 Uhr“, „in 10 Minuten“); das ist PROJ-105. Hier geht ein solcher Satz nur an das LLM, das ehrlich sagt, dass es das noch nicht kann
- Automationen in Home Assistant anlegen („Leg eine Automation an“); der Satz geht an das LLM, das dafür kein Werkzeug hat
- Berechtigungsprüfung im Schnellweg (PROJ-153 Teil 2, braucht PROJ-103)
- Bessere Zerlegung von Sätzen mit mehreren Absichten (PROJ-102)
- Statusfragen (PROJ-162, bleibt unverändert)
- Änderungen an der Ähnlichkeitssuche, den Befehlsvorlagen oder der Schwelle
- Eigene Prüfungen für Wertangaben (Prozent, Temperatur); die bestehende Wertprüfung bleibt
- Andere Sprachen als Deutsch und Englisch
- Erkennung über ein LLM oder einen zusätzlichen Dienstaufruf

## Akzeptanzkriterien

### Gemeinsame Regel: Ablehnung geht an das LLM
- [ ] AK-1: Angenommen mindestens ein Teil einer Anfrage wird von einer der Prüfungen (Richtung, Zeitbezug, Timer-Bezug, Domäne) abgelehnt, wenn die Anfrage verarbeitet wird, dann führt der Schnellweg keinen Teil aus (Home Assistant und Timer-Handler werden nicht aufgerufen, gemockt), antwortet nicht selbst, und die ganze Anfrage geht an das LLM.
- [ ] AK-2: Angenommen eine Anfrage geht nach AK-1 an das LLM, wenn die Tool-Liste gebaut wird, dann ist sie gegenüber dem Stand vor dieser Änderung unverändert (auch das Tool `home_assistant` ist enthalten); der Fall „nur Statusfragen“ aus PROJ-162 bleibt, wie er ist.
- [ ] AK-3: Angenommen die Prüfungen laufen, wenn sie einen Teil bewerten, dann gelten sie nur für Treffer, die der Schnellweg sonst ausführen würde; Teile ohne Treffer und Anfragen, die schon vor dem Schnellweg abgefangen werden (Kalender, Listen, offene Rückfrage, Statusfrage nach PROJ-162), verhalten sich unverändert.

### Richtung (an/aus)
- [ ] AK-4: Angenommen der Treffer eines Teils schaltet ein oder öffnet (z. B. `turn_on`, `open`) und der Teil enthält ein Richtungswort der Gegenrichtung (mindestens: aus, ab, ausschalten, ausmachen, zu, schließen, off, close), ohne ein Richtungswort der Treffer-Richtung, wenn der Schnellweg entscheidet, dann wird der Treffer abgelehnt. Gilt entsprechend umgekehrt (Treffer schaltet aus oder schließt; Teil enthält nur „an“, „ein“, „auf“, „öffnen“, „on“, „open“ o. Ä.).
- [ ] AK-5: Angenommen ein Teil enthält Richtungswörter in beide Richtungen („Leg eine Automation an: um 23 Uhr Bürolicht aus“), wenn der Schnellweg entscheidet, dann wird der Treffer abgelehnt, ohne Rücksicht darauf, in welche Richtung der Treffer schaltet.
- [ ] AK-6: Angenommen ein Teil enthält ein Richtungswort, das zur Treffer-Richtung passt („Licht an“, „Schalte das Licht im Büro aus“, „Mach den Brunnen aus“, „Rollo auf“), wenn der Schnellweg entscheidet, dann wird nichts abgelehnt und der Befehl verhält sich wie bisher.
- [ ] AK-7: Angenommen ein Teil enthält kein Richtungswort (z. B. Wertbefehle wie „Dimme das Licht auf 50 Prozent“, „Stell die Heizung auf 21 Grad“), wenn der Schnellweg entscheidet, dann findet keine Richtungsprüfung statt.
- [ ] AK-8: Angenommen ein Richtungswort steht als Teil eines längeren Wortes oder in einer anderen Bedeutung (z. B. „Anlage“ enthält „an“; „Rollo auf 50 Prozent“ nutzt „auf“ für einen Wert), wenn der Schnellweg entscheidet, dann zählt nur das ganze Wort, und „auf“ vor einer Zahl zählt nicht als Richtungswort.
- [ ] AK-9: Angenommen eine Anfrage mit mehreren Teilen, bei der jeder Teil eine eigene Richtung nennt („Mach das Licht an und den Fernseher aus“), wenn der Schnellweg entscheidet, dann wird jeder Teil für sich geprüft, und die Anfrage wird nicht abgelehnt, wenn jede Richtung zu ihrem Treffer passt.

### Zeitbezug
- [ ] AK-10: Angenommen ein Teil, den der Schnellweg einem Home-Assistant-Gerät zuordnen würde, enthält einen Zeitbezug (mindestens: „um 23 Uhr“, „um 20:30“, „in 10 Minuten“, „in einer Stunde“, „morgen“, „heute Abend“, „nachts“, „jeden Tag“, „wenn …“, „sobald …“, „at 11 pm“, „in 10 minutes“, „tomorrow“, „every day“, „when …“), wenn der Schnellweg entscheidet, dann wird der Teil abgelehnt.
- [ ] AK-11: Angenommen ein Teil wird als Timer-Absicht erkannt und enthält eine Dauer („Stelle einen Timer auf 5 Minuten“, „Verlängere den Timer um 3 Minuten“, „Wecke mich in 10 Minuten“), wenn der Schnellweg entscheidet, dann gilt die Regel aus AK-10 für diesen Teil nicht; Dauer und Uhrzeit gehören dort zum Befehl.
- [ ] AK-12: Angenommen ein Teil enthält „Uhr“ oder eine Zahl mit Einheit, aber kein Zeitbezug-Muster aus AK-10 (z. B. „Mach das Licht im Büro an“, „Dimme das Licht auf 50 Prozent“), wenn der Schnellweg entscheidet, dann wird nichts abgelehnt.
- [ ] AK-13: Angenommen eine Anfrage mit abgelehntem Zeitbezug geht an das LLM, wenn der System-Prompt gebaut wird, dann enthält er die Regel in der Sprache des Nutzers: Befehle für Geräte mit Zeitbezug nie sofort ausführen; kurz sagen, dass zeitgesteuerte Gerätebefehle noch nicht möglich sind. Bei Anfragen ohne abgelehnten Zeitbezug ist der System-Prompt gegenüber dem Stand vor dieser Änderung unverändert.
- [ ] AK-14: Angenommen die Anfrage „Schalte um 23 Uhr das Bürolicht aus“ geht an das LLM (Fake-LLM folgt der Regel aus AK-13), wenn es antwortet, dann ruft es das Tool `home_assistant` nicht auf, und die Antwort sagt, dass zeitgesteuerte Gerätebefehle noch nicht möglich sind.

### Timer-Bezug (aufgegangen aus PROJ-158)
- [ ] AK-15: Angenommen ein Teil wird per Ähnlichkeitssuche als Timer-Absicht erkannt, der Teil enthält aber weder ein Timer-Wort (mindestens: timer, stoppuhr, wecker, eieruhr, countdown, erinnerung/erinnere, „weck mich“, „wecke mich“, alarm, reminder, alarm clock) noch eine Dauerangabe (Zahl mit Einheit wie „5 Minuten“, „2 Stunden“, „30 Sekunden“, auch „eine halbe Stunde“), wenn der Schnellweg entscheidet, dann wird der Treffer abgelehnt. Beispiel: „Bis zum nächsten Mal.“ führt nicht mehr zu „Es läuft gerade kein Timer.“.
- [ ] AK-16: Angenommen ein Teil wird als Timer-Absicht „abfragen“, „pausieren“, „fortsetzen“, „löschen“, „verlängern“ oder „verkürzen“ erkannt, wenn der Teil kein Timer-Wort enthält (eine Dauerangabe allein genügt dafür nicht), dann wird der Treffer abgelehnt. Nur „neu setzen“ darf sich allein auf eine Dauerangabe stützen („Stell 5 Minuten“).
- [ ] AK-17: Angenommen ein Teil mit Timer-Wort oder Dauerangabe, wenn der Schnellweg entscheidet, dann verhalten sich Entscheidung, Handler-Aufruf und Antwort wie vor dieser Änderung. Beispiele: „Wie lange läuft der Timer noch?“, „Stell einen Timer auf 5 Minuten“, „Lösche den Kartoffel-Timer“.
- [ ] AK-18: Angenommen eine Anfrage mit abgelehntem Timer-Treffer geht an das LLM, wenn es antwortet, dann ist der Weg derselbe wie bei jeder anderen Anfrage ohne Treffer (normale Antwort, ohne Timer-Antwort).

### Domäne (aufgegangen aus PROJ-153 Teil 1)
- [ ] AK-19: Angenommen ein Teil enthält ein eindeutiges Domänen-Stichwort und der Treffer hat eine andere Domäne, wenn der Schnellweg entscheidet, dann wird der Treffer abgelehnt. Die Zuordnung (mindestens): hell, dunkel, dunkler, heller, Licht, Lampe, Leuchte, dimm → `light`; Rollo, Rollladen, Jalousie, Markise → `cover`; Heizung, Thermostat, Temperatur, warm, kalt, wärmer, kälter → `climate`; Ventilator → `fan`; Steckdose, Schalter → `switch`. Beispiel: „Ich sitze im Büro im Dunkeln, mach es mal heller.“ mit Treffer `switch` wird abgelehnt.
- [ ] AK-20: Angenommen der Treffer gehört zu einer Domäne, die zum Stichwort passt, oder der Teil nennt ein Gerät, das der Schnellweg heute schon über den Gerätenamen erkennt („Brunnen“), wenn der Schnellweg entscheidet, dann wird nichts abgelehnt; der Gerätename hat Vorrang vor Domänen-Stichwörtern (z. B. „Schalte die Lampe-Steckdose im Büro aus“ mit Treffer `switch` und Gerätename „Lampe-Steckdose“).
- [ ] AK-21: Angenommen ein Teil enthält kein Domänen-Stichwort, wenn der Schnellweg entscheidet, dann findet keine Domänenprüfung statt, und der Teil verhält sich wie bisher („Mach den Brunnen an“).
- [ ] AK-22: Angenommen ein Teil enthält Stichwörter zu mehreren Domänen („Mach das Licht heller und die Heizung wärmer“ als ein Teil), wenn der Schnellweg entscheidet, dann passt der Treffer, wenn seine Domäne zu mindestens einem Stichwort gehört; sonst wird er abgelehnt.

### Unverändertes Verhalten
- [ ] AK-23: Angenommen Anfragen, in denen alle Teile zu ihrem Treffer passen (z. B. „Licht an“, „Schalte den Brunnen aus“, „Mach das Licht im Büro an“, „Rollo auf“, „Dimme das Licht auf 50 Prozent“, „Stell einen Timer auf 5 Minuten“, „Wie lange läuft der Timer noch?“), wenn sie verarbeitet werden, dann ist alles unverändert: dieselbe Entscheidung, derselbe Dienstaufruf an Home Assistant (gemockt), dieselbe Antwort.
- [ ] AK-24: Angenommen die bestehenden Tests von `alice-agent` (darunter die Tests zu PROJ-84, PROJ-85, PROJ-162), wenn die Änderung gebaut ist, dann sind alle grün.

### Gültigkeit
- [ ] AK-25: Angenommen dieselbe Anfrage kommt aus der WebApp und per Sprache, wenn sie verarbeitet wird, dann gilt dieselbe Regel.
- [ ] AK-26: Angenommen der Sprecher ist nicht erkannt (Gast) oder der Nutzer hat die Rolle `haushalt` oder `admin`, wenn die Anfrage verarbeitet wird, dann gilt für alle dieselbe Regel; an den Rechten ändert sich nichts.
- [ ] AK-27: Angenommen die Spracheinstellung des Nutzers ist Deutsch und der Satz ist englisch (oder umgekehrt), wenn der Schnellweg entscheidet, dann werden die Wörter aus den Kriterien oben trotzdem erkannt; die Prüfungen hängen nicht von der Spracheinstellung ab. Groß-/Kleinschreibung und Satzzeichen spielen keine Rolle.

### Nachvollziehbarkeit und Antwortzeit
- [ ] AK-28: Angenommen ein Treffer wird abgelehnt, wenn die Anfrage verarbeitet wird, dann schreibt der Agent pro abgelehntem Teil einen Log-Eintrag mit festem Grund (einer von: `direction`, `time_reference`, `timer_reference`, `domain`, z. B. „fast path skipped: direction“), dem Teil und dem abgelehnten Treffer (Domäne, Dienst). Anfragen ohne Ablehnung erzeugen diesen Eintrag nicht.
- [ ] AK-29: Angenommen mehrere Prüfungen lehnen denselben Teil ab, wenn der Eintrag geschrieben wird, dann steht der Grund der ersten greifenden Prüfung in der Reihenfolge Zeitbezug, Richtung, Timer-Bezug, Domäne darin; pro Teil genau ein Eintrag.
- [ ] AK-30: Angenommen die Prüfungen aus AK-4 bis AK-22, wenn sie für einen Teil laufen, dann dauern sie im Mittel über mindestens 1000 Aufrufe höchstens 1 ms und brauchen weder LLM noch einen zusätzlichen Dienstaufruf (Datenbank, Weaviate, HA).
- [ ] AK-31: Angenommen ein Befehl im Schnellweg, wenn die Server-Antwortzeit mit und ohne diese Änderung verglichen wird (gemocktes Home Assistant, Mittel über mindestens 20 Aufrufe), dann ist sie um höchstens 5 ms länger.

### Live-Test nach Deploy
- [ ] AK-32 (Live-Test nach Deploy): Angenommen das Büro-Licht ist an, wenn per Voice PE gesagt wird „Leg eine Automation an: um 23 Uhr Bürolicht aus“, dann bleibt das Licht an, Alice sagt, dass sie das noch nicht kann, und im Log steht der Eintrag aus AK-28.
- [ ] AK-33 (Live-Test nach Deploy): Angenommen es läuft kein Timer, wenn per Voice PE gesagt wird „Bis zum nächsten Mal.“, dann antwortet Alice nicht mit „Es läuft gerade kein Timer.“, sondern normal über das LLM; im Log steht der Eintrag mit Grund `timer_reference`.
- [ ] AK-34 (Live-Test nach Deploy): Angenommen Voice PE steht im Büro, wenn gesagt wird „Ich sitze im Büro im Dunkeln, mach es mal heller“, dann wird nichts über den Schnellweg geschaltet; ob das LLM das Licht im Büro heller macht, ist kein Teil dieses Tests.
- [ ] AK-35 (Live-Test nach Deploy): Angenommen das Licht im Büro, wenn per Voice PE nacheinander „Licht an“, „Licht aus“, „Stell einen Timer auf 5 Minuten“ gesagt wird, dann werden alle drei über den Schnellweg ausgeführt (Antwortzeit wie bisher, keine Einträge aus AK-28).

## Edge Cases
- EC-1: Die Spracherkennung liefert „Mach das Licht im Büro aus“ als „Mach das Licht im Büro auf“ (Hörfehler): Die Richtung „auf“ widerspricht dem Treffer „aus“, der Teil geht an das LLM. Im Zweifel ist der LLM-Weg gewollt: langsamer, aber kein ungewolltes Schalten.
- EC-2: Ein Satz enthält ein Richtungswort in einer fremden Bedeutung („Schalte das Licht an der Decke aus“): „an“ und „aus“ stehen beide im Teil und der Teil geht an das LLM (AK-5). Das ist bewusst in Kauf genommen: Ein falscher Umweg ist besser als eine falsche Richtung.
- EC-3: Ein Befehl enthält ein Zeitwort in anderer Bedeutung („Mach das Licht an, wenn ich zu Hause bin“): „wenn“ gilt als Zeitbezug, der Teil geht an das LLM. Bedingungen sind keine Sofort-Befehle.
- EC-4: Ein Satz mit Domänen-Stichwort steht in einem Gerätenamen („Schalte die Heizung Büro aus“, Treffer `climate`, Treffer passt): wird nicht abgelehnt (AK-19, AK-20).
- EC-5: Ein Teil lehnt eine Prüfung ab, ein anderer Teil derselben Anfrage ist ein klarer Befehl („Licht an und schalte um 23 Uhr den Fernseher aus“): Die ganze Anfrage geht an das LLM, kein Teil wird im Schnellweg ausgeführt (AK-1); sonst gäbe es zwei Antworten oder eine halb erledigte Anfrage (vgl. PROJ-162).
- EC-6: Ein Teil ist Statusfrage und zugleich zeitgebunden („Ist das Licht um 23 Uhr an?“): PROJ-162 greift zuerst; die Entscheidung bleibt LLM, Tool-Liste wie in PROJ-162.
- EC-7: Das LLM ist gerade durch eine andere Chat-Anfrage belegt: Die umgeleitete Anfrage wartet wie jede andere LLM-Anfrage (PROJ-154, PROJ-156).
- EC-8: Ein Timer-Teil enthält ein Timer-Wort, aber der Treffer ist ein Gerät („Mach den Timer-Schalter an“): Der Gerätename hat Vorrang (AK-20); der Teil bleibt ein Geräte-Befehl, Domänen- und Richtungsprüfung greifen wie sonst.
- EC-9: Die Zerlegung trennt einen Satz an ungünstiger Stelle und Teile verlieren ihr Richtungs- oder Zeitwort: Es gilt der Teil, wie er heute zerlegt wird; bessere Zerlegung ist PROJ-102.

## Technische Anforderungen
- Kein neuer Container, kein zusätzlicher Dienstaufruf und kein LLM für die Prüfungen (AK-30).
- Befehle im Schnellweg werden höchstens 5 ms langsamer (AK-31).
- Wortlisten in AK-4, AK-10, AK-15 und AK-19 sind Mindestlisten; die Factory ergänzt gängige Formen (Beugungen, Schreibvarianten) und dokumentiert die vollständige Liste in `design.md`.

## Offene Fragen
- (keine)

## Product Decisions
- Der Schnellweg lehnt nur ab und löst den Satz nicht selbst (z. B. „mach es heller“ → Licht im Büro): Das passt zu „führt nur aus, was zum Satz passt“, braucht keine Änderung an Vorlagen und Ähnlichkeitssuche, und das LLM kann solche Sätze ohnehin besser lösen (2026-12-20).
- Im Zweifel an das LLM, ganze Anfrage statt Teilausführung: Ein falsch ausgeführter Befehl schaltet ungewollt, ein abgelehnter wird nur langsamer; Teilausführung ergäbe zwei Antworten oder eine halb erledigte Anfrage (2026-12-20, wie PROJ-162).
- Richtungsprüfung über Richtungswörter im Teil: Widerspricht der Teil dem Treffer oder nennt beide Richtungen, wird abgelehnt; kein Richtungswort → keine Prüfung, damit Wertbefehle unverändert bleiben (2026-12-20).
- Zeitbezug stoppt den Schnellweg für Geräte-Befehle, Timer-Teile sind ausgenommen: Zeitgesteuerte Geräte-Befehle sind PROJ-105 und dürfen nicht sofort wirken. Bis PROJ-105 gibt es, wie bei PROJ-162, eine System-Prompt-Regel, damit das LLM sie nicht sofort ausführt (2026-12-20).
- Timer-Bezug = Timer-Wort oder Dauerangabe; für alle Aktionen außer „neu setzen“ ist ein Timer-Wort nötig: Schließt PROJ-158, ohne Timer-Befehle wie „Stell 5 Minuten“ zu verlieren (2026-12-20).
- Domänenprüfung über eine Stichwortliste je Domäne statt „Treffer muss im Satz belegt sein“: Schnell, ohne LLM, wenige Regeln; ohne Stichwort bleibt alles wie heute, damit „Licht an“ im Raum des Sprechers weiter im Schnellweg läuft (2026-12-20).
- Gerätename im Satz schlägt Domänen-Stichwort: Namen wie „Lampe-Steckdose“ dürfen nicht an der eigenen Domäne scheitern (2026-12-20).
- PROJ-158 und PROJ-153 Teil 1 gehen in diesem Feature auf, weil es dieselbe Fehlerklasse am selben Entscheidungspunkt ist (2026-12-20).
- Log-Eintrag pro abgelehntem Teil mit festem Grund: Im Alltag soll sich prüfen lassen, welche Regel zu oft oder zu selten greift (2026-12-20).
- Gilt für WebApp und Sprache, alle Rollen und nicht erkannte Sprecher, Deutsch und Englisch unabhängig von der Spracheinstellung: Es geht um Schutz vor falschem Schalten, nicht um Rechte (2026-12-20).
