# PROJ-154: Vorrang für den Chat im LLM-Gateway — Hintergrundanfragen abbrechen, LLM für die Agenten-Anfrage reservieren

**Erstellt:** 2026-12-09
**Phase:** 4.4

<!-- Der Status steht nur in features/INDEX.md. Diese Datei schreibt nur der Mensch (/write-spec, /refine). -->

Das LLM hat genau einen Verarbeitungsplatz. Das LLM-Gateway (PROJ-111) gibt ihn wartenden Chat-Anfragen zwar vor Hintergrundanfragen, bricht eine **laufende** Hintergrundanfrage aber nicht ab (in PROJ-111 bewusst so festgelegt). Die Messung von PROJ-152 (2026-12-09, `features/PROJ-152-antwortzeit-chat/design.md` Abschnitt 8) zeigt die Folge im Alltag:

- Jeder LLM-Aufruf des Chats wartet im Schnitt 8 bis 11 s im Gateway, weil die Bildverarbeitung (PROJ-125) 150 bis 350 Hintergrundanfragen pro Stunde schickt, die jeweils 5 bis 20 s dauern.
- Eine Chat-Anfrage braucht rund 5 LLM-Aufrufe; zwischen ihnen laufen Tools (Suchen, Kalender, HA). In jeder Lücke kann wieder eine Hintergrundanfrage den Platz belegen.
- Etwa 45 s des Medians von 61 s (Thinking an, Hintergrunddienste laufen) sind reine Wartezeit. Ohne Hintergrundlast lag die Wartezeit bei 0,25 s.

Abgebrochene Hintergrundarbeit geht nicht verloren: Bildverarbeitung, Wiki-Ingest, Mail-Import und Dokument-Klassifizierung nehmen zurückgegebene Arbeit später wieder auf. Dieses Feature gibt Anfragen von `alice-agent` (WebApp und Sprache) für ihre gesamte Dauer das LLM exklusiv.

Referenzmessung (2026-12-09, `alice-agent-eval`, 3 Läufe, 30 Fragen, Thinking an, alle Dienste laufen, Stand ohne PROJ-152):

| Wert | Referenz |
|---|---|
| Median der Antwortzeit | 60,96 s |
| Maximum (Mittel) | 159,81 s |
| Inhalt / Quelle | 92,2 % / 92,2 % |
| Mail-Inhalt | 77,8 % |
| Wartezeit je Chat-Aufruf im Gateway (`wait_ms`) | 8 bis 11 s im Stundenmittel |

## Abhängigkeiten
- Benötigt: PROJ-111 (LLM-Gateway mit Priorisierung) — Warteschlange, Stufen interaktiv/Hintergrund, Schlüssel je Aufrufer; wird erweitert
- Benötigt: PROJ-134 (Agent-Kern) — Tool-Schleife in `alice-agent`
- Betrifft: PROJ-125 (Bildverarbeitung), PROJ-129/PROJ-130 (Wiki-Ingest und Wiki-Lint), PROJ-123 (Mail-Import), PROJ-118 (Dokument-Klassifizierung) — Umgang mit dem Abbruch
- Ersetzt: PROJ-152 (verworfen)
- Danach: Entscheidung über PROJ-148 anhand der Messung (AK-22)

## User Stories
- Als Haushaltsmitglied möchte ich, dass Alice meine Frage in der WebApp so schnell beantwortet, als liefe im Hintergrund nichts, damit ich nicht eine Minute auf eine Antwort warte.
- Als Haushaltsmitglied möchte ich per Sprache (Voice PE) dieselbe kurze Wartezeit, weil ich dort keinen Fortschritt sehe.
- Als Admin möchte ich, dass Bilder, Wiki-Seiten, Mails und Dokumente, deren Verarbeitung für eine Chat-Anfrage abgebrochen wurde, später vollständig verarbeitet werden und nie als fehlgeschlagen enden.
- Als Admin möchte ich im Log und in Prometheus sehen, wie oft und wie lange der Chat das LLM reserviert hat und welche Hintergrundanfragen dafür abgebrochen wurden.

## Außerhalb des Umfangs
- Reservierung und Abbruch für OpenWebUI und den externen Zugang: Sie behalten den Vorrang aus PROJ-111 ohne Abbruch
- Anpassung von `dms-extractor-*` und n8n-Workflows: werden mit PROJ-142 abgeschaltet. Ein Abbruch dort darf den Altbestand als fehlgeschlagen markieren
- Deaktivieren der alten n8n-Bildpipeline vor PROJ-142 (eigene Entscheidung)
- Thinking-Steuerung je Runde (PROJ-152, verworfen), Begrenzung der Denklänge, parallele Suchen
- Zweiter Verarbeitungsplatz, zweite GPU oder Modellwechsel
- Titelerzeugung für Sitzungen: läuft wie bisher als interaktive Anfrage ohne Reservierung und ohne Abbruch
- HA-Schnellweg und Antworten ohne LLM: reservieren nicht (unverändert)

## Akzeptanzkriterien

### Reservierung für alice-agent
- [ ] AK-1: Angenommen eine Hintergrundanfrage läuft gerade am LLM, wenn eine Anfrage von `alice-agent` zum ersten Mal das LLM braucht, dann bricht das Gateway die laufende Hintergrundanfrage sofort ab und gibt den Platz an `alice-agent`. Test mit Fake-LLM, das langsam antwortet: die Anfrage von `alice-agent` beginnt, ohne das Ende der Hintergrundanfrage abzuwarten (höchstens 1 s nach Eingang).
- [ ] AK-2: Angenommen eine Anfrage von `alice-agent` hat das LLM reserviert, wenn zwischen zwei ihrer LLM-Aufrufe (während Tools laufen) Hintergrundanfragen eintreffen oder warten, dann geht keine davon an das LLM, bis die Reservierung endet.
- [ ] AK-3: Angenommen eine Anfrage von `alice-agent` ist fertig (Antwort vollständig, auch nach Fehler, Abbruch durch den Nutzer, Kontext-Überlauf oder Rundenlimit), wenn die Antwort beendet ist, dann endet die Reservierung und wartende Hintergrundanfragen laufen in der bisherigen Reihenfolge weiter.
- [ ] AK-4: Angenommen das Ende einer Reservierung wird nicht gemeldet (z. B. `alice-agent` stürzt ab oder wird neu gestartet), wenn seit Beginn der Reservierung 5 Minuten vergangen sind, dann endet sie von selbst und Hintergrundanfragen laufen weiter. Die Grenze ist ohne Codeänderung einstellbar.
- [ ] AK-5: Angenommen zwei Anfragen von `alice-agent` laufen gleichzeitig (zwei Nutzer), wenn beide das LLM brauchen, dann bekommen sie es in Eingangsreihenfolge wie in PROJ-111; Hintergrundanfragen laufen erst wieder, wenn keine Reservierung mehr besteht.
- [ ] AK-6: Angenommen eine Anfrage von `alice-agent` braucht kein LLM (HA-Schnellweg `HA_FAST`, Kalender- oder Listenantwort aus Vorlage), wenn sie verarbeitet wird, dann wird nichts reserviert und keine Hintergrundanfrage abgebrochen.
- [ ] AK-7: Angenommen `alice-agent` erzeugt nach der Antwort einen Sitzungstitel per LLM, wenn diese Anfrage an das Gateway geht, dann reserviert sie nicht und bricht nichts ab (Vorrang wie bisher).
- [ ] AK-8: Angenommen eine Reservierung besteht, wenn OpenWebUI oder der externe Zugang eine Anfrage schicken, dann warten diese bis zum Ende der Reservierung und werden danach vor Hintergrundanfragen bedient (PROJ-111). Sie selbst brechen nie etwas ab und reservieren nie.
- [ ] AK-9: Angenommen ein beliebiger anderer Aufrufer als `alice-agent` (auch mit gültigem interaktivem Schlüssel), wenn er versucht, eine Reservierung anzufordern oder zu beenden, dann wird das abgelehnt; die Berechtigung hängt allein am Schlüssel des Aufrufers, wie die Stufe in PROJ-111.
- [ ] AK-10: Angenommen gleich viele Anfragen von `alice-agent` wie heute, wenn der Chat läuft, dann schickt `alice-agent` keine zusätzlichen LLM-Aufrufe je Frage (die Reservierung kostet keinen LLM-Aufruf).

### Abbruch von Hintergrundanfragen
- [ ] AK-11: Angenommen das Gateway bricht eine Hintergrundanfrage für eine Reservierung ab, wenn der Hintergrund-Aufrufer die Antwort bekommt, dann ist es ein eigener, eindeutiger Fehler (eigener Code bzw. Kennung), der sich von Zeitüberschreitung, Überlast und Fehlern des LLM unterscheidet. Das gilt auch, wenn die Antwort der Hintergrundanfrage schon gestreamt wurde (der Aufrufer erkennt den Abbruch eindeutig, statt eine abgeschnittene Antwort für vollständig zu halten).
- [ ] AK-12: Angenommen die Bildverarbeitung (`alice-image-processing`) bekommt den Abbruch-Fehler, wenn sie ihn verarbeitet, dann gibt sie das Bild ohne Fehlversuch und ohne Pause zurück; es wird später normal verarbeitet. Test: ein Bild, dessen Beschreibung 3-mal hintereinander abgebrochen wird, hat danach 0 Fehlversuche und wird beim 4. Mal beschrieben.
- [ ] AK-13: Wie AK-12 für Wiki-Ingest und Wiki-Lint (`alice-wiki-ingest`).
- [ ] AK-14: Wie AK-12 für den Mail-Import (`alice-mail-import`, Einordnung).
- [ ] AK-15: Wie AK-12 für die Dokument-Klassifizierung (`alice-document-classify`).
- [ ] AK-16: Angenommen ein Hintergrund-Aufrufer bekommt den Abbruch-Fehler, wenn er seine nächste Anfrage sofort schickt, dann wartet diese im Gateway bis zum Ende der Reservierung (keine Fehlerschleife, kein Busy-Waiting gegen das Gateway).

### Sichtbarkeit
- [ ] AK-17: Angenommen eine Hintergrundanfrage wird abgebrochen, wenn das Gateway sie protokolliert, dann steht im Log-Eintrag ein eigenes Ergebnis (z. B. „verdrängt“) mit Aufrufer und Laufzeit bis zum Abbruch; Prometheus zählt die Abbrüche je Aufrufer.
- [ ] AK-18: Angenommen eine Reservierung endet, wenn das Gateway sie protokolliert, dann stehen Dauer, Anzahl der LLM-Aufrufe darin und Art des Endes (gemeldet oder nach 5 Minuten von selbst) im Log; Prometheus zeigt, ob gerade eine Reservierung besteht, und die Dauer der Reservierungen.
- [ ] AK-19: Angenommen die bestehenden Tests von `alice-llm-gateway`, `alice-agent`, `alice-image-processing`, `alice-wiki-ingest`, `alice-mail-import` und `alice-document-classify`, wenn die Änderung gebaut ist, dann sind alle grün; Verhalten aus PROJ-111 (Schlüssel, Stufen, Reihenfolge, Streaming, Abbruch durch den Aufrufer) ist unverändert, soweit diese Spec es nicht ändert.

### Live-Tests nach Deploy
- [ ] AK-20 (Live-Test nach Deploy): Angenommen Alltagsbedingungen wie bei der Referenz (Thinking an, Bildverarbeitung und übrige Hintergrunddienste laufen, Katalog mit 30 Fragen, 3 Läufe mit `alice-agent-eval`), wenn der Chat gemessen wird, dann gilt: Median der Antwortzeit ≤ 30 s (Referenz 60,96 s). Median, Maximum und Werte je Kategorie kommen in `design.md`.
- [ ] AK-21 (Live-Test nach Deploy): Angenommen dieselben drei Läufe, wenn das Gateway-Log ausgewertet wird, dann ist die Wartezeit der Chat-Aufrufe (`wait_ms`) im Median unter 1 s.
- [ ] AK-22 (Live-Test nach Deploy): Angenommen dieselben drei Läufe, wenn die Qualität ausgewertet wird, dann gilt: Inhalt ≥ 90 %, Quelle ≥ 85 %, Mail-Inhalt ≥ 75 %, 0 von 90 Antworten mit Beträgen, Daten oder Zahlen ohne Tool-Aufruf. Der Wert der mehrschrittigen Fragen kommt in `design.md` (Grundlage für die Entscheidung über PROJ-148).
- [ ] AK-23 (Live-Test nach Deploy): Angenommen der Messzeitraum ist vorbei, wenn die Hintergrunddienste geprüft werden, dann ist kein Bild, keine Wiki-Quelle, keine Mail und kein Dokument wegen eines Abbruchs als fehlgeschlagen markiert, und alle Hintergrunddienste verarbeiten wieder (Abbrüche im Log zu sehen, Fehlversuche nicht gestiegen).
- [ ] AK-24 (Live-Test nach Deploy): Angenommen ein Haushaltsmitglied stellt bei laufender Bildverarbeitung über Voice PE eine Archivfrage, wenn die Antwort kommt, dann ist sie richtig und hörbar schneller als vor dem Deploy.

## Edge Cases
- EC-1: `alice-agent` wird während einer Reservierung neu gestartet: die Reservierung endet spätestens nach 5 Minuten (AK-4); eine neue Anfrage nach dem Neustart reserviert neu.
- EC-2: Das Gateway wird während einer Reservierung neu gestartet: die Reservierung ist weg (Zustand nur im Speicher wie die Warteschlange aus PROJ-111); die laufende Chat-Anfrage bekommt den bisherigen Fehler bei Gateway-Ausfall, die nächste reserviert neu.
- EC-3: Der Nutzer bricht die Anfrage in der WebApp ab (Tab geschlossen, Stopp): die Reservierung endet wie in AK-3, nicht erst nach 5 Minuten.
- EC-4: Eine Anfrage von `alice-agent` läuft länger als 5 Minuten (z. B. sehr lange Antwort): nach Ablauf der Grenze dürfen Hintergrundanfragen wieder dazwischen, die Chat-Anfrage läuft trotzdem zu Ende und hat weiter Vorrang vor wartenden Hintergrundanfragen (PROJ-111); sie wird nicht abgebrochen.
- EC-5: Eine Chat-Anfrage nach der anderen (Dauerlast im Chat): Hintergrunddienste warten so lange; das ist gewollt (Mensch vor Maschine). Sie dürfen dadurch nicht in Fehler laufen (AK-16).
- EC-6: Die abgebrochene Hintergrundanfrage gehört zu einem Aufrufer, der nicht angepasst ist (`dms-extractor-image`, n8n): er bekommt den Abbruch-Fehler und behandelt ihn wie einen sonstigen Fehler (Außerhalb des Umfangs).
- EC-7: Abbruch genau in dem Moment, in dem die Hintergrundanfrage fertig wird: entweder bekommt der Aufrufer die vollständige Antwort oder den Abbruch-Fehler, nie eine abgeschnittene Antwort ohne Fehler.
- EC-8: Das LLM rechnet nach dem Abbruch intern noch weiter (Verbindung nicht sofort beendet): die Anfrage von `alice-agent` darf dadurch nicht länger warten als wenige Sekunden; die Factory weist in `design.md` nach, dass das LLM den abgebrochenen Lauf beendet.

## Technische Anforderungen (optional)
- Kein neuer Container
- Weiterhin genau ein Verarbeitungsplatz am LLM und genau eine Gateway-Instanz
- Reservieren und Beenden darf nur der Schlüssel von `alice-agent` (AK-9)
- Keine zusätzlichen LLM-Aufrufe je Chat-Anfrage (AK-10)
- Test nur mit Fake-LLM und Wegwerf-Datenbanken; Antwortzeit, Qualität und Verhalten der Hintergrunddienste unter echter Last prüfen AK-20 bis AK-24

## Offene Fragen
- Keine

## Product Decisions
- Laufende Hintergrundanfragen werden für den Chat abgebrochen (Änderung gegenüber PROJ-111): abgebrochene Bild-, Wiki-, Mail- und Dokumentverarbeitung wird später wieder aufgenommen, ein Abbruch erzeugt keinen dauerhaften Ausfall (2026-12-09)
- Das LLM wird für die gesamte Agenten-Anfrage reserviert, nicht nur je LLM-Aufruf: sonst belegt in jeder Tool-Lücke eine Hintergrundanfrage den Platz und muss gleich wieder abgebrochen werden (2026-12-09)
- Nur `alice-agent` (WebApp und Sprache) reserviert und bricht ab; OpenWebUI und externer Zugang behalten den Vorrang aus PROJ-111, weil dort das Ende einer Sitzung nicht bekannt ist (2026-12-09)
- Die Reservierung beginnt beim ersten LLM-Bedarf der Anfrage und endet mit der fertigen Antwort; HA-Schnellweg, Vorlagenantworten und Titelerzeugung reservieren nicht (2026-12-09)
- Sicherheitsgrenze 5 Minuten (entspricht dem nginx-Timeout für den Chat), damit Hintergrunddienste nie dauerhaft blockiert werden (2026-12-09)
- Eigener, eindeutiger Fehler für den Abbruch; Hintergrunddienste geben die Arbeit ohne Fehlversuch und ohne Pause zurück — heute zählt die Bildverarbeitung einen Gateway-Fehler als Fehlversuch, bei häufigen Abbrüchen würden Bilder sonst dauerhaft scheitern (2026-12-09)
- Angepasst werden Bildverarbeitung, Wiki-Ingest (mit Lint), Mail-Import und Dokument-Klassifizierung; `dms-extractor-*` und n8n nicht, weil sie nur noch von n8n genutzt und mit PROJ-142 abgeschaltet werden (2026-12-09)
- Zielwerte: Median ≤ 30 s unter Alltagsbedingungen, Wartezeit der Chat-Aufrufe im Median < 1 s, Qualität nicht schlechter als die Referenz, kein Fehlversuch durch Abbrüche (2026-12-09)
