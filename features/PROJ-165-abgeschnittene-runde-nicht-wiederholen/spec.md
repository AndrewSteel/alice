# PROJ-165: Abgeschnittene LLM-Runde nicht wiederholen

**Erstellt:** 2026-12-20
**Phase:** 4.4

<!-- Der Status steht nur in features/INDEX.md. Diese Datei schreibt nur der Mensch (/write-spec, /refine). -->

Im Sprachdialog am 2026-12-20 (13:33) kam als Folgefrage „Vielen Dank.“. `alice-agent` startete daraufhin eine Pflicht-Tool-Runde (`tool_choice=required`). Das Modell rief kein Tool auf. Stattdessen dachte es, bis `LLM_MAX_TOKENS` erreicht war (4.096 Tokens, `finish_reason=length`, rund 1:45 min). Danach wiederholte der Agent dieselbe Runde mit unverändertem Prompt bis `TOOL_MAX_ROUNDS` und Abschlussrunde. Das waren 5 × ~4.100 Tokens, rund 9 Minuten Volllast auf der GPU, und am Ende gab es keine Antwort. Der Stall-Wächter aus PROJ-156 griff nicht, weil die ganze Zeit Tokens flossen.

Befund im Code (Stand 2026-12-20):
- **Auslöser:** Die Suchpflicht aus PROJ-151 (`answer_quality.needs_search`) gilt im Zweifel. „Vielen Dank.“ steht nicht in der Liste der Nicht-Datenfragen, dort steht nur „danke“ am Satzanfang. Deshalb wird die erste Runde zur Suche gezwungen.
- **Wiederholung:** Endet eine Pflicht-Runde ohne Tool-Aufruf, startet `streaming.py` die nächste Runde. Die Suchpflicht setzt dort erneut `tool_choice=required`, und `finish_reason` wird nicht ausgewertet. So läuft derselbe Prompt immer wieder.

Dieses Feature (a) begrenzt jede Pflicht-Runde ohne Tool-Aufruf auf einen einzigen Notversuch, (b) nimmt Höflichkeits- und Abschlussfloskeln von der Suchpflicht aus und (c) macht nachvollziehbar, warum eine Runde zur Pflicht-Runde wurde.

## Abhängigkeiten
- Benötigt: PROJ-151 (Antwortqualität des Chats): Suchpflicht, Wortlisten und Such-Zustand in `alice-agent`
- Benötigt: PROJ-156 (Lebenszeichen im Chat-Stream): `error`-Event mit Code im Stream, Zähler-Muster (`CHAT_LLM_STALLED_TOTAL`)
- Betrifft: PROJ-87/106 (Kalender, Listen): Pflicht-Runde für Kalender- und Listen-Tools in der ersten Runde
- Betrifft: PROJ-150 (HA über MCP): Pflicht-Runde nach Bestätigung eines Schreibaufrufs
- Verwandt: PROJ-157 (erfundene Whisper-Texte in der Folgefrage verwerfen)

## User Stories
- Als Haushaltsmitglied möchte ich auf „Vielen Dank.“ oder „Tschüss“ eine kurze Antwort bekommen und nicht minutenlang auf nichts warten.
- Als Haushaltsmitglied möchte ich, dass eine einzelne missglückte Anfrage die GPU nicht minutenlang blockiert, damit meine nächste Frage und die Hintergrunddienste nicht warten müssen.
- Als Admin möchte ich im Log sehen, warum eine Runde zur Pflicht-Runde wurde und wie sie endete, und in Prometheus, wie oft Notversuche und Abbrüche vorkommen.

## Außerhalb des Umfangs
- Erfundene Whisper-Texte im Sprachdialog erkennen und verwerfen (PROJ-157).
- Feste Antworten auf Floskeln ohne LLM-Aufruf.
- Den Grundsatz „im Zweifel suchen“ aus PROJ-151 ändern. Nur die Floskeln werden ausgenommen.
- Freie Runden (ohne Pflicht-Tool), die mit `finish_reason=length` enden. Sie beenden die Anfrage schon heute mit dem bis dahin erzeugten Text und wiederholen sich nicht. Abgeschnittene Antworttexte sind ein eigenes Thema.
- Werte von `LLM_MAX_TOKENS`, `TOOL_MAX_ROUNDS` oder `LLM_STALL_SECONDS` ändern.
- Thinking allgemein abschalten. Nur der Notversuch läuft ohne Thinking.
- Neue Ansage im Speech-Gateway. Die bestehende Behandlung von `error`-Events wird verwendet.

## Akzeptanzkriterien

### Notversuch statt Wiederholung
- [ ] AK-1: Angenommen eine Runde läuft mit `tool_choice=required` (aus beliebigem Grund: Suchpflicht, Kalender, Listen, Bestätigung), wenn das LLM sie mit `finish_reason=length` ohne Tool-Aufruf beendet, dann startet der Agent genau einen Notversuch: dieselben Nachrichten, alle für die Rolle verfügbaren Tools, `tool_choice=auto` und Thinking aus (`enable_thinking=false`).
- [ ] AK-2: Angenommen eine Runde läuft mit `tool_choice=required`, wenn das LLM sie ohne Tool-Aufruf mit einem anderen `finish_reason` beendet (z. B. `stop`), dann startet der Agent ebenfalls genau einen Notversuch wie in AK-1.
- [ ] AK-3: Angenommen der Notversuch liefert Antworttext ohne Tool-Aufruf, wenn er endet, dann wird dieser Text wie eine normale Antwort gestreamt bzw. vorgelesen, und die Anfrage endet regulär.
- [ ] AK-4: Angenommen der Notversuch ruft selbst ein Tool auf, wenn das Tool-Ergebnis vorliegt, dann läuft die Tool-Schleife normal weiter. In keiner weiteren Runde dieser Anfrage wird eine Pflicht gesetzt (`tool_choice` bleibt `auto`), auch nicht durch die Suchpflicht (`missing_tools`), Kalender oder Listen.
- [ ] AK-5: Angenommen ein Notversuch hat stattgefunden, wenn die Anfrage weiterläuft, dann zählt der Notversuch als Runde gegen `TOOL_MAX_ROUNDS`. Die Gesamtzahl der LLM-Runden einer Anfrage einschließlich Abschlussrunde ist nicht größer als heute.
- [ ] AK-6: Angenommen der Notversuch endet mit `finish_reason=length` oder ohne Antworttext und ohne Tool-Aufruf, wenn er endet, dann bricht der Agent die Anfrage ab. Es gibt keine weitere LLM-Runde. Der Agent sendet ein `error`-Event mit eigenem Code und einer kurzen Meldung in der Sprache des Nutzers (sinngemäß „Ich konnte darauf gerade keine Antwort finden.“) und beendet den Stream regulär (`[DONE]`).
- [ ] AK-7: Angenommen ein Mock-LLM beantwortet jede Pflicht-Runde mit `finish_reason=length` ohne Tool-Aufruf und jeden Notversuch ebenso, wenn eine Anfrage mit Suchpflicht gestellt wird, dann gibt es insgesamt genau zwei LLM-Aufrufe (Pflicht-Runde und Notversuch) und danach den Abbruch aus AK-6.
- [ ] AK-8: Angenommen eine Pflicht-Runde endet mit einem Tool-Aufruf (Normalfall), wenn die Anfrage weiterläuft, dann ist das Verhalten unverändert gegenüber heute (Suchpflicht über mehrere Speicher, Kalender- und Listen-Antworten, Bestätigung nach PROJ-150).
- [ ] AK-9: Angenommen eine Pflicht-Runde schreibt Text vor oder statt eines Tool-Aufrufs, wenn sie endet, dann wird dieser Text wie heute nicht gestreamt und nicht vorgelesen. Nur der Text des Notversuchs (AK-3) erreicht den Nutzer.

### Floskeln ohne Suchpflicht
- [ ] AK-10: Angenommen ein Nutzer mit Archivzugriff (`admin`/`haushalt`), wenn die Nachricht nur aus einer Höflichkeits- oder Abschlussfloskel besteht, dann gilt keine Suchpflicht. Beispiele, die mindestens erkannt werden (Groß-/Kleinschreibung, Satzzeichen und Umlaute egal): „Vielen Dank.“, „Danke schön“, „Dankeschön“, „Danke sehr“, „Super, danke!“, „Alles klar“, „Okay“, „OK danke“, „Passt“, „Prima“, „Bis später“, „Bis dann“, „Tschüss“, „Gute Nacht“, „Thank you“, „Thanks a lot“, „Okay, bye“, „Good night“.
- [ ] AK-11: Angenommen eine Floskel nach AK-10, wenn sie gestellt wird, dann läuft die erste Runde frei (`tool_choice=auto`, alle für die Rolle verfügbaren Tools), und das LLM antwortet ohne Pflicht-Tool.
- [ ] AK-12: Angenommen eine Nachricht beginnt mit einer Floskel und enthält zusätzlich eine Frage, wenn sie gestellt wird (z. B. „Danke, und wann kam die Stromrechnung?“, „Okay, was hat die Versicherung gekostet?“), dann gilt die Suchpflicht wie bisher.
- [ ] AK-13: Angenommen die bestehenden Tests zur Suchpflicht aus PROJ-151, wenn sie laufen, dann sind sie weiter grün. Die bisher erkannten Nicht-Datenfragen und Datenfragen werden unverändert eingeordnet.

### Nachvollziehbarkeit
- [ ] AK-14: Angenommen eine beliebige LLM-Runde, wenn sie endet, dann schreibt der Agent eine Logzeile mit: Rundennummer, `tool_choice` (`required`/`auto`/keiner), Grund der Pflicht (`search`, `calendar`, `lists`, `confirmation`, `fallback` für den Notversuch, sonst `none`), Namen der angebotenen Tools, `finish_reason`, Zahl der erzeugten Tokens und ob ein Tool aufgerufen wurde. Die Nachricht des Nutzers und Tool-Ergebnisse stehen nicht in dieser Zeile.
- [ ] AK-15: Angenommen ein Notversuch startet, wenn er startet, dann erhöht sich ein Prometheus-Zähler für Notversuche mit dem Label `reason` (`length` bzw. `no_tool_call`), abrufbar über den bestehenden Metrics-Endpunkt von `alice-agent`.
- [ ] AK-16: Angenommen der Agent bricht nach AK-6 ab, wenn er abbricht, dann erhöht sich ein eigener Prometheus-Zähler für diese Abbrüche, und eine Warnung steht im Log (Rundennummer, `finish_reason`, erzeugte Tokens).

### Live-Tests nach Deploy
- [ ] AK-17 (Live-Test nach Deploy): Angenommen ein Sprachdialog mit Voice PE, wenn nach einer Antwort als Folgefrage „Vielen Dank.“ gesagt wird, dann antwortet Alice innerhalb weniger Sekunden kurz (z. B. „Gern geschehen.“), und im Log steht für die erste Runde `tool_choice=auto` mit Grund `none`.
- [ ] AK-18 (Live-Test nach Deploy): Angenommen die WebApp, wenn „Danke, und wann kam die letzte Stromrechnung?“ gefragt wird, dann wird wie bisher gesucht und mit Quelle geantwortet.
- [ ] AK-19 (Live-Test nach Deploy): Angenommen der DMS-Testkatalog aus `alice-agent-eval`, wenn er nach dem Deploy läuft, dann liegen Inhalt und Quelle nicht unter den Zielen aus PROJ-151 (Inhalt ≥ 90 %, Quelle ≥ 80 %, 0 erfundene Antworten).

## Edge Cases
- EC-1: Das LLM ruft im Notversuch ein Tool auf, das für die Rolle nicht freigegeben ist. Es gelten die bestehenden Rechteprüfungen der Tools, wie in jeder freien Runde.
- EC-2: Der Notversuch ist schon die letzte erlaubte Runde (`rounds > TOOL_MAX_ROUNDS`). Dann läuft er wie die heutige Abschlussrunde ohne Tools mit dem Abschluss-Hinweis, ohne Thinking. Endet auch er ohne Text, gilt AK-6.
- EC-3: Der Stall-Wächter aus PROJ-156 löst in der Pflicht-Runde oder im Notversuch aus. Dann gilt das Verhalten aus PROJ-156 (Abbruch mit Stall-Meldung), kein Notversuch.
- EC-4: Die Pflicht-Runde ist die Wiederholung eines bestätigten Schreibaufrufs (PROJ-150) und endet ohne Tool-Aufruf. Der Notversuch darf keinen Erfolg melden, der nicht per Tool ausgeführt wurde. Es gelten die bestehenden Antwortregeln aus PROJ-134 und PROJ-150. Ein erneuter Schreibaufruf im Notversuch braucht wie heute eine gültige Bestätigung.
- EC-5: Eine Floskel kommt mitten in einem Kalender- oder Listen-Dialog mit offener Rückfrage (z. B. Alice fragt „Für welchen Tag?“, der Nutzer sagt „Danke, egal“). Die Kalender- und Listen-Logik entscheidet wie heute, ob eine Pflicht-Runde nötig ist. AK-10 betrifft nur die Suchpflicht.
- EC-6: Die Nachricht ist leer oder besteht nur aus Satzzeichen. Wie heute: keine Suchpflicht.
- EC-7: Die Meldung aus AK-6 kommt im Sprachdialog an. Das Speech-Gateway behandelt sie wie andere `error`-Events heute, ohne Änderung am Speech-Gateway.

## Technische Anforderungen
- Kein neuer Container, keine neue Umgebungsvariable nötig.
- Testbar mit dem gemockten OpenAI-kompatiblen LLM (Antworten mit `finish_reason=length` bzw. `stop`, mit und ohne Tool-Aufruf).

## Offene Fragen
- Keine.

## Product Decisions
- Ein Notversuch statt Abbruch oder Wiederholung: Der Nutzer bekommt bei Floskeln trotzdem eine Antwort, und die Last bleibt bei höchstens zwei Runden statt fünf. Eine Wiederholung mit Pflicht ohne Thinking würde das Modell zwingen, bei einem Dank ein sinnloses Tool aufzurufen (2026-12-20).
- Notversuch für jede Pflicht-Runde ohne Tool-Aufruf, nicht nur bei `length`: Auch eine normal beendete Pflicht-Runde ohne Tool-Aufruf wiederholt sich heute über die Suchpflicht (2026-12-20).
- Nach einem Notversuch keine Pflicht mehr in dieser Anfrage: Sonst setzt die Suchpflicht in der nächsten Runde wieder `required`, und die Schleife beginnt von vorn (2026-12-20).
- Floskeln von der Suchpflicht ausnehmen statt den Grundsatz „im Zweifel suchen“ zu ändern: Der Grundsatz sichert Inhalt und Quelle aus PROJ-151 (2026-12-20).
- Floskeln weiter vom LLM beantworten lassen, keine feste Antwort: Keine zusätzliche Funktion, und im Sprachdialog keine Überschneidung mit PROJ-157 (2026-12-20).
- Log ohne Nutzernachricht: Sie kann private Daten enthalten. Der Grund der Pflicht reicht zur Analyse (2026-12-20).
