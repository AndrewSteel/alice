# PROJ-169: Spracheingabe nicht nach 6 s abschneiden

**Erstellt:** 2026-12-22
**Phase:** 4.4

<!-- Der Status steht nur in features/INDEX.md. Diese Datei schreibt nur der Mensch (/write-spec, /refine). -->

## Ausgangslage

Am Voice PE endet heute jede Aufnahme spätestens 6 s nach ihrem Beginn, auch wenn noch gesprochen wird. Im Live-Test zu PROJ-103 AK-28 (2026-12-22) dauerten zwei Aufnahmen genau 6,000 s und 6,016 s. Ursache ist die Firmware (`devices/ha-voice-pe/`): Ein einziger Wert (`listen_timeout_ms`, in beiden Geräten 6000) regelt zwei Dinge.

1. Wie lange das Gerät wartet, bis gesprochen wird. Kommt keine Sprache, endet die Sitzung still.
2. Die Höchstdauer einer Aufnahme ab ihrem Beginn. Das ist das Sicherheitsnetz aus PROJ-57 gegen Dauerlärm, der die Aufnahme sonst nie enden ließe.

Weil beides ab dem Beginn der Aufnahme zählt, geht Überlegen auch von der Sprechzeit ab: Wer 3 s überlegt und dann 4 s spricht, wird abgeschnitten.

## Abhängigkeiten
- Benötigt: PROJ-42 (HA-Voice-Integration, eigene Firmware `wyoming_satellite`)
- Benötigt: PROJ-57 (adaptive Stille-Erkennung, Sicherheitsnetz gegen Dauerlärm)
- Verwandt: PROJ-103 (Nachlernen am Gerät braucht Sprache direkt nach dem Wake-Word, siehe EC-4)

## User Stories
- Als Haushaltsmitglied möchte ich am Voice PE auch längere Aufträge (z. B. einen Termin mit Details) in einem Satz sagen, damit Alice nicht nur den Anfang bekommt.
- Als Haushaltsmitglied möchte ich nach dem Wake-Word kurz überlegen dürfen, ohne dass mir das von der Sprechzeit abgeht.
- Als Haushaltsmitglied möchte ich, dass das Gerät nach einem versehentlichen Wake-Word oder nach einer Antwort ohne Folgefrage schnell wieder in Bereitschaft geht.

## Außerhalb des Umfangs
- Hinweis oder Ansage, wenn die Höchstdauer erreicht wurde (z. B. „Das war zu lang“). Das Gerät kann Dauerlärm nicht von Sprache unterscheiden, die Ansage wäre bei Lärm irreführend (2026-12-22).
- Getrennte Wartezeiten für den ersten Turn und für die Folgefrage (2026-12-22).
- Unterschiedliche Werte für Küche und Büro als Anforderung; die Einstellung pro Gerät bleibt aber möglich.
- Höchstdauer oder Wartezeit im Gateway; das Gateway begrenzt die Aufnahmedauer heute nicht und bleibt unverändert.
- Stoppwörter und Unterbrechen während Denken und Ausgabe (PROJ-170).
- Änderungen an der Stille-Erkennung selbst (Schwelle, `silence_ms`, Lärmpegel aus PROJ-57).

## Akzeptanzkriterien
- [ ] AK-1: Angenommen eine Aufnahme, in der Sprache erkannt wurde, wenn ab der ersten erkannten Sprache 15 s vergangen sind und die Aufnahme noch läuft, dann beendet das Gerät die Aufnahme und schickt sie zur Verarbeitung wie bei einem normalen Satzende (Spracherkennung und Antwort wie heute).
- [ ] AK-2: Angenommen der Nutzer überlegt nach dem Wake-Word 3 s und spricht dann 10 s ohne Pause über `silence_ms`, wenn die Aufnahme läuft, dann wird sie nicht vor dem Satzende abgeschnitten (Gesamtdauer 13 s, unter 3 + 15 s).
- [ ] AK-3: Angenommen das Gerät wartet nach dem Wake-Word auf Sprache, wenn 4 s lang keine Sprache erkannt wird, dann endet die Sitzung still wie heute (keine Spracherkennung, keine Ansage, Gerät zurück auf Wake-Word).
- [ ] AK-4: Angenommen das Gerät wartet nach einer Antwort auf eine Folgefrage, wenn 4 s lang keine Sprache erkannt wird, dann endet die Sitzung still wie in AK-3.
- [ ] AK-5: Angenommen Dauerlärm, den das Gerät als Sprache wertet (der Pegel fällt nie unter die Stille-Schwelle), wenn die Aufnahme läuft, dann endet sie spätestens 15 s nach ihrem Beginn (Sicherheitsnetz aus PROJ-57 bleibt wirksam).
- [ ] AK-6: Angenommen eine Gerätekonfiguration ohne Angaben zu Wartezeit und Höchstdauer, wenn die Firmware gebaut wird, dann gelten 4 s Wartezeit ohne Sprache und 15 s Höchstdauer ab der ersten Sprache.
- [ ] AK-7: Angenommen eine Gerätekonfiguration, wenn Wartezeit und Höchstdauer dort angegeben sind, dann gelten diese Werte; beide sind unabhängig voneinander einstellbar.
- [ ] AK-8: Angenommen die Beispielkonfiguration und die Geräte-README, wenn sie gelesen werden, dann beschreiben sie beide Werte mit ihren Vorgaben (4 s, 15 s) und dass die Wartezeit für den ersten Turn und die Folgefrage gilt.
- [ ] AK-9: Angenommen ein Satz, der kürzer als 15 s ist, wenn danach `silence_ms` Stille folgt, dann endet die Aufnahme wie heute am Satzende (keine Verzögerung durch die neue Höchstdauer).
- [ ] AK-10 (Live-Test nach Deploy): Angenommen beide Voice PE mit der neuen Firmware, wenn der Nutzer einen Satz von etwa 8 bis 10 s spricht, dann zeigt das Gateway-Log eine Aufnahme über 6 s, und die Spracherkennung enthält den ganzen Satz.
- [ ] AK-11 (Live-Test nach Deploy): Angenommen beide Voice PE mit der neuen Firmware, wenn der Nutzer nach dem Wake-Word nichts sagt, dann geht das Gerät nach etwa 4 s still zurück auf Wake-Word; dasselbe nach einer Antwort ohne Folgefrage.
- [ ] AK-12 (Live-Test nach Deploy): Angenommen das Nachlernen am Gerät (PROJ-103), wenn der Nutzer direkt nach dem Wake-Word einen kurzen Satz sagt, dann läuft das Nachlernen wie bisher durch.

## Edge Cases
- EC-1: Ein kurzes Geräusch (Husten, Tür) vor dem eigentlichen Satz zählt als erste Sprache. Die 15 s laufen dann ab dem Geräusch. Das ist hingenommen: Der Satz endet in der Regel vorher am Satzende.
- EC-2: Der Nutzer spricht länger als 15 s. Die Aufnahme endet nach 15 s ab der ersten Sprache und wird verarbeitet; der Rest des Satzes fehlt (AK-1).
- EC-3: Dauerlärm (Dunstabzug, Staubsauger) direkt am Gerät. Er gilt sofort als Sprache, die Aufnahme endet nach 15 s und geht an die Spracherkennung; Whisper liefert dann meist leeren oder unsinnigen Text wie heute.
- EC-4: Das Nachlernen am Gerät (PROJ-103) bricht ab, wenn nach dem Wake-Word keine Sprache kommt. Mit 4 s statt 6 s ist das Fenster kürzer; der Hinweis in der WebApp sagt seit 2026-12-22 schon, direkt nach dem Wake-Word einen kurzen Satz zu sagen.
- EC-5: Eine Gerätekonfiguration setzt die Wartezeit weiter ausdrücklich auf 6000. Dann gilt dieser Wert (AK-7); die beiden echten Gerätedateien werden beim Deploy auf die Vorgabe umgestellt.

## Technische Anforderungen
- Änderung nur in der Firmware-Komponente unter `devices/ha-voice-pe/`; Gateway und Agent bleiben unverändert.
- Die Gerätedateien `espHome-*.yaml` sind gitignored und enthalten keine Zugangsdaten im Repo; Werte darin werden lokal angepasst.

## Offene Fragen
- Keine.

## Product Decisions
- Höchstdauer 15 s: deckt diktierte Aufträge ab (längster Satz im Test 5,6 s), bei Dauerlärm ist das Gerät nicht unnötig lange blockiert (2026-12-22).
- Die 15 s zählen ab der ersten erkannten Sprache, nicht ab Aufnahmebeginn: Überlegen kostet keine Sprechzeit; das Sicherheitsnetz gegen Dauerlärm bleibt, weil Lärm sofort als Sprache zählt (2026-12-22).
- Wartezeit ohne Sprache 4 s statt 6 s, ein Wert für den ersten Turn und die Folgefrage: Das Gerät geht schneller in Bereitschaft, Fernsehton und Gespräche landen seltener als Folgefrage beim Agenten (2026-12-22).
- Nach 15 s wird die Aufnahme verarbeitet wie bisher, kein Verwerfen und keine Ansage: Das Wichtigste ist meist gesagt, und das Gerät kann Sprache und Dauerlärm nicht unterscheiden (2026-12-22).
- Lokal gebaut statt über die Software Factory: Die Factory kann die Firmware weder kompilieren noch am Gerät prüfen, der Umfang ist klein, und Gerätedateien und Flashen liegen ohnehin beim Menschen (2026-12-22).
