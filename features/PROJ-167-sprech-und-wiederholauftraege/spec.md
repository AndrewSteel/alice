# PROJ-167: Sprech- und Wiederholaufträge — ohne Suchpflicht, wörtlich und fest wiederholt

**Erstellt:** 2026-12-21
**Phase:** 4.4

<!-- Der Status steht nur in features/INDEX.md. Diese Datei schreibt nur der Mensch (/write-spec, /refine). -->

Im Live-Test von PROJ-159 (AK-34, 2026-12-21) sollte Alice „Sage bitte wörtlich, ich gehe zu Dr. Müller.“ vorlesen. Der Satz löste die Suchpflicht aus PROJ-151 aus. Die Pflicht-Runde dachte rund 2,5 Minuten, danach antwortete der Notversuch aus PROJ-165. Auf dem Voice PE kam keine Ausgabe mehr an.

Befund im Code (Stand 2026-12-21): `answer_quality.needs_search` sucht im Zweifel. Der Satz enthält kein Datenwort, steht aber auch nicht in der Liste der Nicht-Datenfragen. Die Floskel-Ausnahme aus PROJ-165 greift nur, wenn die ganze Nachricht aus Floskel-Wörtern besteht.

Dieses Feature:
- (a) gibt ausdrückliche Wörtlich-Aufträge fest und ohne LLM aus,
- (b) wiederholt auf „Wiederhole das bitte“ und Ähnliches fest und ohne LLM das zuletzt Gesagte der laufenden Sitzung,
- (c) nimmt freiere Sprechaufträge („Sag bitte Hallo zu Oma“) von der Suchpflicht aus.

## Abhängigkeiten
- Benötigt: PROJ-151 (Antwortqualität des Chats): Suchpflicht und Wortlisten in `alice-agent`
- Benötigt: PROJ-165 (Abgeschnittene LLM-Runde nicht wiederholen): Floskel-Ausnahme, Logzeile je Runde, Abbruchmeldung
- Betrifft: PROJ-83 (Speech-Gateway): Begrüßung vor der ersten Antwort, entfällt heute schon beim HA-Schnellweg
- Betrifft: PROJ-159 (Sprachaufbereitung): Die feste Ausgabe wird wie jede Sprachantwort aufbereitet
- Betrifft: PROJ-156 (Lebenszeichen im Chat-Stream): Stall-Meldung als „zuletzt Gesagtes“

## User Stories
- Als Haushaltsmitglied möchte ich Alice einen Satz wörtlich sagen lassen („Sag wörtlich: Das Essen ist fertig.“) und genau diesen Satz sofort hören, ohne Zusätze und ohne Wartezeit.
- Als Nutzer am Voice PE möchte ich nach einer Antwort, die ich nicht verstanden habe, „Wiederhole das bitte“ sagen und genau dieselbe Antwort noch einmal hören, nicht eine neu formulierte.
- Als Haushaltsmitglied möchte ich, dass Sprechaufträge wie „Sag bitte Hallo zu Oma“ ohne Archivsuche beantwortet werden.

## Außerhalb des Umfangs
- Den Grundsatz „im Zweifel suchen“ aus PROJ-151 ändern. Ausgenommen werden nur die hier genannten Aufträge.
- Wiederholung über Sitzungsgrenzen hinweg, also nach einem neuen Wake Word oder in einem anderen Chat.
- Wiederholung einer älteren Antwort („Was hast du vorhin über die Rechnung gesagt?“). Das bleibt eine normale Frage.
- „Versuch es noch mal“ oder ein erneutes Stellen der letzten Frage. Das ist kein Wiederholauftrag und läuft normal.
- Feste Antworten auf Floskeln (bewusst nicht gebaut, siehe PROJ-165).
- Eine eigene Darstellung oder Schaltfläche für Wiederholungen in der WebApp.
- Änderungen an der Sprachaufbereitung aus PROJ-159 und PROJ-166.

## Akzeptanzkriterien

### Wörtlich-Auftrag: feste Ausgabe
- [ ] AK-1: Angenommen eine Nachricht beginnt mit einem ausdrücklichen Wörtlich-Auftrag, gefolgt von Text, wenn sie gestellt wird, dann gibt Alice genau diesen Text aus, ohne LLM-Aufruf und ohne Tool-Aufruf. Groß- und Kleinschreibung, „bitte“ und die Anrede „Alice“ im Auftrag spielen keine Rolle. Diese Formen werden mindestens erkannt: „Sag wörtlich …“, „Sage bitte wörtlich …“, „Bitte sag wörtlich …“, „Sprich mir nach …“, „Sprich nach …“, „Sag genau …“, „Repeat after me …“, „Say exactly …“, „Say word for word …“.
- [ ] AK-2: Angenommen ein Wörtlich-Auftrag nach AK-1, wenn der Text ermittelt wird, dann werden Trennzeichen zwischen Auftrag und Text entfernt (Komma, Doppelpunkt, Gedankenstrich), ebenso Anführungszeichen um den Text. Wortlaut, Satzzeichen im Text und Satzende bleiben erhalten. Beispiel: „Sage bitte wörtlich, ich gehe zu Dr. Müller.“ ergibt „ich gehe zu Dr. Müller.“, „Sag wörtlich: „Das Essen ist fertig!““ ergibt „Das Essen ist fertig!“.
- [ ] AK-3: Angenommen ein Wörtlich-Auftrag, dessen Text Datenwörter enthält (z. B. „Sag wörtlich: Die Rechnung ist bezahlt.“), wenn er gestellt wird, dann gilt AK-1. Der Auftrag hat Vorrang vor den Datenwörtern, es gibt keine Suchpflicht und keine Suche.
- [ ] AK-4: Angenommen ein Wörtlich-Auftrag ohne Text (z. B. „Sag wörtlich.“, „Sprich mir nach“), wenn er gestellt wird, dann gibt es keine feste Ausgabe und keine Suchpflicht. Die Runde läuft frei (`tool_choice=auto`), und das LLM antwortet, zum Beispiel mit einer Rückfrage.

### Wiederholung: das zuletzt Gesagte, fest
- [ ] AK-5: Angenommen die Nachricht besteht nur aus einem Wiederholauftrag ohne eigenen Inhalt, wenn sie gestellt wird, dann gibt Alice das zuletzt Gesagte der laufenden Sitzung unverändert aus, ohne LLM-Aufruf und ohne Tool-Aufruf. Groß- und Kleinschreibung, Satzzeichen, „bitte“, „Alice“ und Floskel-Wörter wie „Entschuldigung“ oder „danke“ spielen keine Rolle. Diese Formen werden mindestens erkannt: „Wiederhole das“, „Wiederhole bitte“, „Wiederholen“, „Kannst du das wiederholen?“, „Noch mal bitte“, „Nochmal“, „Sag das noch mal“, „Was hast du gesagt?“, „Wie bitte?“, „Repeat that“, „Say that again“, „Could you repeat that?“, „What did you say?“, „Pardon?“.
- [ ] AK-6: Angenommen eine Nachricht mit Wiederholwort und eigenem Inhalt (z. B. „Was hast du vorhin über die Rechnung gesagt?“, „Wiederhole die Einkaufsliste“, „Versuch es noch mal“), wenn sie gestellt wird, dann ist sie kein Wiederholauftrag nach AK-5 und wird wie heute verarbeitet, einschließlich Suchpflicht, Kalender- und Listen-Logik.
- [ ] AK-7: Angenommen das zuletzt Gesagte der Sitzung ist eine LLM-Antwort, eine Antwort des HA-Schnellwegs, eine feste Ausgabe aus AK-1 oder AK-5 oder eine Fehlermeldung, die der Nutzer im Stream erhalten hat (z. B. Abbruchmeldung aus PROJ-165, Stall-Meldung aus PROJ-156), wenn der Wiederholauftrag kommt, dann wird genau dieser Text wiederholt. Auf eine ältere Antwort davor wird nicht zurückgegriffen.
- [ ] AK-8: Angenommen die laufende Sitzung enthält noch nichts Gesagtes von Alice (z. B. erste Nachricht nach einem neuen Wake Word oder in einem neuen Chat), wenn ein Wiederholauftrag kommt, dann antwortet Alice fest und ohne LLM mit einer kurzen Meldung in der Sprache des Nutzers, sinngemäß „Ich habe in diesem Gespräch noch nichts gesagt, das ich wiederholen könnte.“
- [ ] AK-9: Angenommen ein Nutzer mit zwei Sitzungen A und B, in denen Alice jeweils geantwortet hat, wenn in Sitzung B ein Wiederholauftrag kommt, dann wird nur das zuletzt Gesagte aus Sitzung B verwendet, nie eines aus Sitzung A.

### Ausgabe in beiden Kanälen
- [ ] AK-10: Angenommen eine feste Ausgabe (AK-1, AK-5, AK-8), wenn sie gestreamt wird, dann nutzt der Agent das bestehende SSE-Format (bestehende Ereignistypen, `[DONE]` am Ende), ohne Thinking-Ereignisse und ohne Schrittanzeige von Tools.
- [ ] AK-11: Angenommen eine feste Ausgabe, wenn sie fertig ist, dann wird sie wie jede Antwort in der Sitzung gespeichert. Ein zweiter Wiederholauftrag direkt danach liefert wieder denselben Text.
- [ ] AK-12: Angenommen die WebApp und eine Wiederholung einer Antwort mit Quellenzeile (PROJ-151), wenn sie angezeigt wird, dann erscheint sie als neue Nachricht mit derselben Quellenzeile.
- [ ] AK-13: Angenommen der Sprachdialog (`source=esphome:…`), wenn eine feste Ausgabe kommt, dann enthält der vorgelesene Text weder Quellen-Markierungen noch Quellenzeile (wie AK-13 aus PROJ-151) und durchläuft die bestehende Sprachaufbereitung (PROJ-159).
- [ ] AK-14: Angenommen der Sprachdialog und ein erkannter Sprecher, wenn eine feste Ausgabe kommt, dann setzt das Speech-Gateway keine persönliche Begrüßung davor, genau wie beim HA-Schnellweg. Auf dem LLM-Weg bleibt die Begrüßung unverändert.

### Sprechaufträge ohne Suchpflicht
- [ ] AK-15: Angenommen ein Nutzer mit Archivzugriff und eine Nachricht, die mit einem freieren Sprechauftrag beginnt, der kein Wörtlich-Auftrag ist (z. B. „Sag bitte Hallo zu Oma“, „Sag mal was Nettes“, „Sag Gute Nacht zu den Kindern“, „Say hello to grandma“), wenn sie gestellt wird, dann gilt keine Suchpflicht. Die erste Runde läuft frei (`tool_choice=auto`, alle für die Rolle verfügbaren Tools).
- [ ] AK-16: Angenommen eine Frage in Auftragsform (z. B. „Sag mir, was die Rechnung vom Fahrradhändler gekostet hat“, „Sag mir, wann die Mail vom Verein kam“, „Tell me what the insurance cost“), wenn sie gestellt wird, dann gilt die Suchpflicht wie bisher.
- [ ] AK-17: Angenommen die bestehenden Tests zur Suchpflicht aus PROJ-151 und zur Floskel-Ausnahme aus PROJ-165, wenn sie laufen, dann sind sie weiter grün.

### Rollen und Nachvollziehbarkeit
- [ ] AK-18: Angenommen ein Gast oder ein nicht erkannter Sprecher, wenn er einen Wörtlich- oder Wiederholauftrag stellt, dann gilt dasselbe Verhalten wie für andere Rollen (AK-1 bis AK-14).
- [ ] AK-19: Angenommen eine feste Ausgabe, wenn sie endet, dann schreibt der Agent eine Logzeile mit der Art (`verbatim`, `repeat`, `repeat_empty`) und der Länge des ausgegebenen Texts, ohne Nachricht des Nutzers und ohne ausgegebenen Text.

### Live-Tests nach Deploy
- [ ] AK-20 (Live-Test nach Deploy): Angenommen ein Sprachdialog mit Voice PE, wenn „Sage bitte wörtlich, ich gehe zu Dr. Müller.“ gesagt wird, dann spricht Alice innerhalb weniger Sekunden „Ich gehe zu Doktor Müller.“ (bzw. die Form der Sprachaufbereitung), ohne Begrüßung, und im Log steht eine feste Ausgabe `verbatim` ohne LLM-Runde.
- [ ] AK-21 (Live-Test nach Deploy): Angenommen ein Sprachdialog mit Voice PE und eine beliebige Antwort von Alice, wenn als Folgefrage „Wiederhole das bitte“ gesagt wird, dann hört der Nutzer dieselbe Antwort wortgleich noch einmal.
- [ ] AK-22 (Live-Test nach Deploy): Angenommen die WebApp, wenn „Sag mir, was die letzte Stromrechnung gekostet hat“ gefragt wird, dann wird wie bisher gesucht und mit Quelle geantwortet.

## Edge Cases
- EC-1: Whisper transkribiert den Auftrag leicht abweichend („Sage wörtlich ich gehe …“ ohne Komma, „Sprich mir bitte nach: …“). Erkannt wird über die Auftragswörter, nicht über die Satzzeichen.
- EC-2: Ein Wörtlich-Auftrag mit sehr langem Text. Der Text wird vollständig ausgegeben, es gelten die bestehenden Grenzen für die Länge einer Nachricht.
- EC-3: Der Text eines Wörtlich-Auftrags ist selbst ein Befehl („Sag wörtlich: Mach das Licht aus.“). Alice spricht nur den Satz aus und führt nichts aus.
- EC-4: Das zuletzt Gesagte war eine Rückfrage aus dem Kalender- oder Listen-Dialog (z. B. „Für welchen Tag?“). Die Rückfrage wird wiederholt, und der offene Dialog bleibt bestehen. Die nächste Antwort des Nutzers wird wie heute der Rückfrage zugeordnet.
- EC-5: Das zuletzt Gesagte war eine Bestätigungsfrage vor einem Schreibaufruf (PROJ-150). Die Frage wird wiederholt, die Bestätigung bleibt offen und gilt wie heute. Die Wiederholung selbst führt nichts aus.
- EC-6: Die letzte Runde wurde unterbrochen (Barge-in) oder hat nichts ausgegeben. Wiederholt wird das zuletzt vollständig Gesagte. Gibt es keins, gilt AK-8.
- EC-7: Gemischte Nachricht aus Floskel und Wiederholauftrag („Danke, wiederhole das bitte“). Sie gilt als Wiederholauftrag (AK-5).
- EC-8: Englische Spracheinstellung: Die Meldung aus AK-8 kommt auf Englisch. Wörtlicher Text und Wiederholung bleiben in der Sprache, in der sie gesagt wurden.

## Technische Anforderungen
- Kein neuer Container, keine neue Umgebungsvariable.
- Die Erkennung kostet wie die Vorabentscheidung aus PROJ-151 höchstens 300 ms und startet keinen LLM-Lauf.
- Testbar mit dem gemockten OpenAI-kompatiblen LLM: Für feste Ausgaben gibt es keinen Aufruf an den Mock.

## Offene Fragen
- Keine.

## Product Decisions
- Der Auftrag hat Vorrang vor Datenwörtern im nachzusprechenden Text: Der Nutzer will den Satz hören und keine Archivsuche. Fragen in Auftragsform („Sag mir, was …“) bleiben bei der Suchpflicht (2026-12-21).
- Wiederholung fest aus der gespeicherten letzten Antwort, ohne LLM: Eine neu formulierte Wiederholung ist keine Wiederholung. Abweichung von der Floskel-Entscheidung aus PROJ-165, die hier bewusst getroffen wird (2026-12-21).
- Nur die laufende Sitzung: Mit einer Wiederholung über Sitzungen hinweg könnte Alice eine alte Antwort aus einem anderen Gerät oder Kontext vorlesen. Bei einem nicht erkannten Sprecher wäre zudem unklar, wessen Antwort gemeint ist (2026-12-21).
- Gleiches Verhalten in WebApp und Sprachdialog: Der Agent soll nicht nach Kanal unterscheiden. In der WebApp wird es selten genutzt, bleibt aber prüfbar (2026-12-21).
- Wiederholt wird genau das zuletzt Gesagte, auch Fehlermeldungen: Der Nutzer meint, was er gerade gehört hat, nicht eine ältere Antwort (2026-12-21).
- Feste Ausgabe nur bei ausdrücklichen Wörtlich-Aufträgen, nicht bei freieren Sprechaufträgen wie „Sag bitte Hallo zu Oma“: Diese bekommen nur die Ausnahme von der Suchpflicht, das LLM formuliert frei (2026-12-21).
- Die Begrüßung entfällt bei fester Ausgabe wie beim HA-Schnellweg: Sie würde den wörtlichen Satz verfälschen, und bei einer Wiederholung soll dasselbe zu hören sein wie vorher (2026-12-21).
- Gleiches Verhalten für alle Rollen: Ausgegeben wird nur, was der Nutzer selbst diktiert oder was Alice in dieser Sitzung bereits gesagt hat. Es werden keine neuen Daten preisgegeben (2026-12-21).
