# PROJ-162: Schnellweg führt keine Fragen aus — Statusfragen gehen an das LLM statt einen Befehl auszulösen

**Erstellt:** 2026-12-19
**Phase:** 4.4

<!-- Der Status steht nur in features/INDEX.md. Diese Datei schreibt nur der Mensch (/write-spec, /refine). -->

Ausgangslage: Der HA-Schnellweg (`HA_FAST`) zerlegt eine Anfrage in Teile und sucht für jeden Teil per Ähnlichkeitssuche die passende Befehlsvorlage. Liegt die Ähnlichkeit über der Schwelle, führt er die Aktion aus. Ob ein Teil eine Frage ist, prüft er nicht. Am 2026-12-19 wurde „Ist der Brunnen eingeschaltet?“ per Sprache als „Brunnen einschalten“ erkannt und in 79 ms ausgeführt: Der Brunnen wurde eingeschaltet, statt seinen Zustand zu nennen. Heute kann Alice den Zustand von Geräten noch nicht abfragen; das kommt mit PROJ-150.

## Abhängigkeiten
- Benötigt: PROJ-134 (Agent-Kern): Tool-Schleife, Tool `home_assistant`, System-Prompt
- Wird gebraucht von: PROJ-150 (Home Assistant über MCP): Statusfragen per Sprache sollen dort beim LLM ankommen, statt vom Schnellweg abgefangen zu werden
- Verwandt, unabhängig umsetzbar: PROJ-158 (Timer-Schnellweg nur mit Timer-Bezug, gleiche Fehlerklasse beim Timer), PROJ-102 (Multi-Intent-Zerlegung und Schutz vor erfundenen Erfolgsmeldungen), PROJ-153 (Lücken im Schnellweg, Rechteprüfung)

## User Stories
- Als Haushaltsmitglied möchte ich fragen können „Ist der Brunnen eingeschaltet?“, ohne dass Alice den Brunnen dabei einschaltet.
- Als Haushaltsmitglied möchte ich, dass höfliche Aufforderungen wie „Kannst du das Licht anmachen?“ weiter sofort ausgeführt werden.
- Als Haushaltsmitglied möchte ich auf eine Statusfrage eine ehrliche Antwort bekommen; solange Alice den Zustand nicht abfragen kann, sagt sie das, statt zu raten.
- Als Haushaltsmitglied möchte ich, dass Timer-Fragen („Wie lange läuft der Timer noch?“) weiter wie bisher beantwortet werden.
- Als Betreiber möchte ich im Log sehen, wann ein Satz wegen einer Statusfrage am Schnellweg vorbeigeleitet wurde, damit ich prüfen kann, ob die Regel zu oft oder zu selten greift.

## Außerhalb des Umfangs
- Zustand von Geräten und Sensoren abfragen (PROJ-150); hier wird nur verhindert, dass eine Frage schaltet
- Bessere Zerlegung von Sätzen mit mehreren Absichten und Schutz vor erfundenen Erfolgsmeldungen (PROJ-102); die Zerlegung bleibt, wie sie ist
- Fehlerkennung von Timer-Absichten bei Sätzen ohne Timer-Bezug („Wie spät ist es?“, „Bis zum nächsten Mal.“) (PROJ-158)
- Rechteprüfung im Schnellweg (PROJ-153)
- Änderungen an der Ähnlichkeitssuche, den Befehlsvorlagen oder der Schwelle
- Andere Sprachen als Deutsch und Englisch
- Erkennung von Fragen über ein LLM oder einen zusätzlichen Dienstaufruf

## Akzeptanzkriterien

### Erkennung von Statusfragen
- [ ] AK-1: Angenommen ein Teil der Anfrage beginnt mit einem Frageverb im Zustandsbezug (mindestens: ist, sind, läuft, laufen, brennt, steht, hängt, hat, is, are, does, do), ohne Unterschied der Groß-/Kleinschreibung, wenn der Schnellweg entscheidet, dann gilt der Teil als Statusfrage. Beispiele: „Ist der Brunnen eingeschaltet?“, „Läuft die Heizung im Bad?“, „Is the fountain on?“.
- [ ] AK-2: Angenommen ein Teil beginnt mit einem Fragewort (mindestens: wie, was, welche, welcher, welches, wo, wann, warum, wieso, wieviel, wie viel, how, what, which, where, when, why), wenn der Schnellweg entscheidet, dann gilt der Teil als Statusfrage. Beispiel: „Wie warm ist es im Büro?“.
- [ ] AK-3: Angenommen ein Teil ist eine Aufforderung in Frageform (beginnt mit: kannst du, könntest du, würdest du, machst du, magst du, can you, could you, would you, will you; auch mit „bitte“ / „please“ dazwischen), wenn der Schnellweg entscheidet, dann gilt der Teil nicht als Statusfrage und wird wie bisher als Befehl behandelt. Beispiele: „Kannst du das Licht anmachen?“, „Machst du bitte das Licht im Büro an?“, „Can you turn on the light?“.
- [ ] AK-4: Angenommen ein Teil beginnt mit einem Befehlsverb und endet mit einem Fragezeichen (z. B. „Licht an?“), wenn der Schnellweg entscheidet, dann gilt der Teil nicht als Statusfrage; ein Fragezeichen allein entscheidet nicht.
- [ ] AK-5: Angenommen vor dem Frageverb oder Fragewort stehen Füllwörter, die der Schnellweg heute schon am Satzanfang entfernt (z. B. „Alice, ist das Licht an?“, „Sag mal, ist das Licht an?“), wenn der Schnellweg entscheidet, dann wird der Teil nach dem Entfernen der Füllwörter geprüft und gilt als Statusfrage.
- [ ] AK-6: Angenommen die Spracheinstellung des Nutzers ist Deutsch und der Satz ist englisch (oder umgekehrt), wenn der Schnellweg entscheidet, dann werden die Wörter aus AK-1 bis AK-3 trotzdem erkannt; die Erkennung hängt nicht von der Spracheinstellung ab.

### Weiterleitung an das LLM
- [ ] AK-7: Angenommen eine Anfrage, deren einziger Teil eine Statusfrage ist und die der Schnellweg einem Home-Assistant-Gerät zuordnen würde (z. B. „Ist der Brunnen eingeschaltet?“), wenn sie verarbeitet wird, dann wird Home Assistant nicht aufgerufen (gemockt), der Schnellweg antwortet nicht, und die Anfrage geht an das LLM.
- [ ] AK-8: Angenommen eine Anfrage, die nur aus Statusfragen besteht, wenn sie an das LLM geht, dann enthält die Tool-Liste des LLM für diese Anfrage das Schalt-Tool `home_assistant` nicht; alle übrigen Tools, die der Nutzer sonst hätte, sind unverändert vorhanden (auch künftig die lesenden Tools aus PROJ-150).
- [ ] AK-9: Angenommen eine Anfrage, bei der mindestens ein Teil eine Statusfrage und mindestens ein Teil ein Befehl ist (z. B. „Mach das Licht im Büro an und ist der Brunnen eingeschaltet?“), wenn sie verarbeitet wird, dann führt der Schnellweg keinen Teil aus, die ganze Anfrage geht an das LLM, und das LLM bekommt das Schalt-Tool `home_assistant`.
- [ ] AK-10: Angenommen eine Anfrage geht nach AK-7 oder AK-9 an das LLM, wenn der System-Prompt gebaut wird, dann enthält er die Regel in der Sprache des Nutzers: Für Fragen nach dem Zustand eines Geräts nie einen Schaltbefehl auslösen; einen Zustand nur aus einem Tool-Ergebnis nennen, nie raten; gibt es kein Tool, das den Zustand liefert, das kurz sagen.
- [ ] AK-11: Angenommen eine Anfrage, die nur aus Statusfragen besteht, und der Nutzer hat kein Tool, das Zustände liefert (Stand vor PROJ-150), wenn das LLM antwortet (Fake-LLM folgt der Regel), dann ruft es kein Tool von Home Assistant auf, und die Antwort sagt, dass Alice den Zustand von Geräten noch nicht abfragen kann.
- [ ] AK-12: Angenommen die Anfrage kommt per Sprache (`source=esphome:…`), wenn sie nach AK-7 oder AK-9 an das LLM geht, dann gelten die bestehenden Regeln für gesprochene Antworten (kurz, ohne Markdown), und die Begrüßung verhält sich wie bei jeder anderen Anfrage auf dem LLM-Weg.
- [ ] AK-13: Angenommen eine Anfrage ohne Statusfrage, wenn sie an das LLM geht (z. B. weil der Schnellweg keinen Befehl erkannt hat), dann sind Tool-Liste und System-Prompt unverändert gegenüber dem Stand vor dieser Änderung.

### Unverändertes Verhalten
- [ ] AK-14: Angenommen eine Anfrage, deren Teile alle Befehle sind (z. B. „Licht an“, „Schalte den Brunnen aus“, „Kannst du das Licht anmachen?“), wenn sie verarbeitet wird, dann verhält sich der Schnellweg genau wie vor dieser Änderung: dieselbe Entscheidung, derselbe Dienstaufruf an Home Assistant (gemockt), dieselbe Antwort.
- [ ] AK-15: Angenommen ein Teil wird als Timer-Absicht erkannt (z. B. „Wie lange läuft der Timer noch?“, „Läuft ein Timer?“), wenn der Schnellweg entscheidet, dann gilt die Regel aus AK-1 bis AK-2 für diesen Teil nicht; er wird wie bisher im Schnellweg behandelt und liefert dieselbe Antwort.
- [ ] AK-16: Angenommen eine Anfrage, die schon heute am Schnellweg vorbeigeleitet wird (Kalender, Listen, offene Rückfrage), wenn sie verarbeitet wird, dann ist das Verhalten unverändert.
- [ ] AK-17: Angenommen die bestehenden Tests von `alice-agent`, wenn die Änderung gebaut ist, dann sind alle grün.

### Gültigkeit
- [ ] AK-18: Angenommen dieselbe Statusfrage kommt aus der WebApp und per Sprache, wenn sie verarbeitet wird, dann gilt in beiden Fällen dieselbe Regel.
- [ ] AK-19: Angenommen der Sprecher ist nicht erkannt (Gast) oder der Nutzer hat die Rolle `haushalt` oder `admin`, wenn er eine Statusfrage stellt, dann gilt für alle dieselbe Regel; an den Rechten ändert sich nichts.

### Nachvollziehbarkeit und Antwortzeit
- [ ] AK-20: Angenommen eine Anfrage wird wegen einer Statusfrage am Schnellweg vorbeigeleitet, wenn sie verarbeitet wird, dann schreibt der Agent einen Log-Eintrag mit festem Grund (z. B. „fast path skipped: status question“) und dem betroffenen Teil; Anfragen ohne Statusfrage erzeugen diesen Eintrag nicht.
- [ ] AK-21: Angenommen die Erkennung aus AK-1 bis AK-5, wenn sie für einen Teil läuft, dann dauert sie im Mittel über mindestens 1000 Aufrufe höchstens 1 ms und braucht weder LLM noch einen zusätzlichen Dienstaufruf.
- [ ] AK-22: Angenommen ein Befehl im Schnellweg, wenn die Server-Antwortzeit mit und ohne diese Änderung verglichen wird (gemocktes Home Assistant, Mittel über mindestens 20 Aufrufe), dann ist sie um höchstens 5 ms länger.

### Live-Test nach Deploy
- [ ] AK-23 (Live-Test nach Deploy): Angenommen der Brunnen ist aus, wenn per Voice PE gefragt wird „Ist der Brunnen eingeschaltet?“, dann bleibt der Brunnen aus, und Alice sagt, dass sie den Zustand noch nicht abfragen kann (vor PROJ-150) bzw. nennt den Zustand (nach PROJ-150). Im Log steht der Eintrag aus AK-20.
- [ ] AK-24 (Live-Test nach Deploy): Angenommen das Licht im Büro ist aus, wenn per Voice PE gesagt wird „Kannst du das Licht im Büro anmachen?“ und danach „Licht aus“, dann wird jeweils über den Schnellweg geschaltet (Antwortzeit wie bisher, kein Log-Eintrag aus AK-20).
- [ ] AK-25 (Live-Test nach Deploy): Angenommen ein laufender Timer, wenn per Voice PE gefragt wird „Wie lange läuft der Timer noch?“, dann antwortet Alice wie bisher über den Schnellweg.

## Edge Cases
- EC-1: Der Schnellweg trennt einen gemischten Satz nicht, und die Frage steht nicht am Anfang eines Teils (z. B. „Mach das Licht an, wenn der Brunnen läuft“): Sie wird nicht erkannt, es bleibt beim heutigen Verhalten. Bessere Zerlegung ist PROJ-102.
- EC-2: Eine Statusfrage nennt kein Gerät, das der Schnellweg erkennt (z. B. „Ist es draußen kalt?“): Sie geht schon heute an das LLM; die Regel aus AK-8 und AK-10 gilt trotzdem, wenn der Teil als Statusfrage erkannt wird.
- EC-3: Ein Befehl beginnt zufällig mit einem Wort aus AK-1 oder AK-2 (z. B. „Was soll's, mach das Licht an“): Er gilt als Statusfrage und geht an das LLM, das ihn mit dem Schalt-Tool ausführen kann (bei einem gemischten Satz) oder nicht (wenn alle Teile als Frage gelten). Im Zweifel ist der LLM-Weg gewollt: langsamer, aber kein ungewolltes Schalten.
- EC-4: Die Spracherkennung liefert keinen Satzanfang mit Großbuchstaben oder keine Satzzeichen: Die Erkennung arbeitet ohne Beachtung der Groß-/Kleinschreibung und ohne Satzzeichen (AK-1, AK-4).
- EC-5: Ein Teil ist eine Statusfrage zu einem Timer und zu einem Gerät zugleich nicht trennbar (z. B. „Läuft der Timer und das Licht?“): Die Teile werden einzeln nach AK-15 bzw. AK-1 behandelt; gilt ein Teil als Statusfrage zu einem Gerät, greift AK-9 bzw. AK-7.
- EC-6: Das LLM ist gerade durch eine andere Chat-Anfrage belegt: Die Statusfrage wartet wie jede andere LLM-Anfrage (PROJ-154, PROJ-156).

## Technische Anforderungen
- Kein neuer Container, kein zusätzlicher Dienstaufruf und kein LLM für die Erkennung (AK-21).
- Befehle im Schnellweg werden höchstens 5 ms langsamer (AK-22).

## Offene Fragen
- (keine)

## Product Decisions
- Erkennung über den Satzanfang (Frageverb im Zustandsbezug oder Fragewort), Aufforderungen in Frageform bleiben Befehle, ein Fragezeichen allein entscheidet nicht: Die Spracherkennung liefert Satzzeichen nicht zuverlässig, und höfliche Aufforderungen tragen auch ein Fragezeichen (2026-12-19).
- Im Zweifel an das LLM: Eine Frage, die als Befehl ausgeführt wird, schaltet ungewollt; ein Befehl, der als Frage gilt, wird nur langsamer (2026-12-19).
- Bei reinen Statusfragen bekommt das LLM das Schalt-Tool nicht, plus Regel im System-Prompt: Sonst könnte das LLM die Frage mit demselben Fehler ausführen, nur langsamer. Ohne lesendes Tool sagt Alice ehrlich, dass sie den Zustand nicht abfragen kann; mit PROJ-150 antwortet sie ohne weitere Änderung (2026-12-19).
- Gemischte Sätze gehen ganz an das LLM, mit Schalt-Tool: Nur die Hälfte im Schnellweg auszuführen und den Rest dem LLM zu geben, ergäbe zwei Antworten oder eine halb erledigte Anfrage (2026-12-19).
- Grundlage ist die heutige Zerlegung des Schnellwegs; eine bessere Zerlegung bleibt bei PROJ-102 (2026-12-19).
- Timer-Absichten sind von der Regel ausgenommen: Timer laufen nur über den Schnellweg, das LLM hat keine Timer-Tools, und Timer-Abfragen sind bewusst Fragen. Fehlerkennung von Timern bleibt bei PROJ-158 (2026-12-19).
- Gilt für WebApp und Sprache, alle Rollen und nicht erkannte Sprecher, Deutsch und Englisch unabhängig von der Spracheinstellung: Es geht um Schutz vor ungewolltem Schalten, nicht um Rechte (2026-12-19).
- Log-Eintrag bei jeder Umleitung: Im Alltag soll sich prüfen lassen, ob die Regel zu oft oder zu selten greift (2026-12-19).
- PROJ-150 muss weder warten noch neu gebaut werden: Es lässt den Schnellweg unverändert; nur der Sprachteil seines Live-Tests AK-30 hängt von PROJ-162 ab (2026-12-19).
