# PROJ-168: Begrüßung im Sprachdialog ohne Gegenfrage

**Erstellt:** 2026-12-22
**Phase:** 4.4

<!-- Der Status steht nur in features/INDEX.md. Diese Datei schreibt nur der Mensch (/write-spec, /refine). -->

Ausgangslage: Beim ersten Turn einer Sprachsitzung begrüßt Alice den Sprecher (PROJ-43). Auf dem LLM-Pfad ersetzt die Begrüßung den Wartesatz und wird gesprochen, während die Anfrage schon bearbeitet wird. Erkannte Sprecher hören „Hallo {Name}, einen Moment…“, unerkannte Sprecher „Hallo Gast, was kann ich für dich tun?“. Die Gast-Variante ist eine Gegenfrage, obwohl die Anfrage schon läuft; danach folgt ohne Pause die eigentliche Antwort. Aufgefallen im Live-Test zu PROJ-103 (2026-12-21, Frage nach der Uhrzeit als Gast).

## Abhängigkeiten
- Benötigt: PROJ-43 (Sprecher-Erkennung und Begrüßung im ersten Turn): Begrüßungslogik, die hier geändert wird
- Benötigt: PROJ-48 (Wartesatz beim Überlegen): die Begrüßung ersetzt diesen Wartesatz im ersten Turn
- Verwandt: PROJ-83 (keine Begrüßung auf dem Schnellweg), PROJ-167 (keine Begrüßung bei festen Ausgaben), PROJ-156 (Wartesatz bei Warteschlange), PROJ-144 (feste Systemtexte sind deutsch); alle bleiben unverändert

## User Stories
- Als Gast (unerkannter Sprecher) möchte ich nach meiner Frage keine Gegenfrage „was kann ich für dich tun?“ hören, damit ich nicht glaube, Alice hätte meine Frage nicht verstanden.
- Als Haushaltsmitglied möchte ich, dass die Begrüßung für erkannte und unerkannte Sprecher gleich aufgebaut ist und nur den Namen bzw. „Gast“ unterscheidet, damit Alice einheitlich klingt.

## Außerhalb des Umfangs
- Feste Systemtexte (Wartesätze, Begrüßung, Fehlertexte) in der Sprache des Nutzers sprechen; sie bleiben deutsch wie in PROJ-144 festgelegt. Wenn gewünscht, wird das ein eigenes Feature für alle festen Texte
- Änderungen an der Begrüßung für erkannte Sprecher („Hallo {Name}, einen Moment…“)
- Änderungen daran, wann begrüßt wird (nur erster Turn) und wann die Begrüßung entfällt (Schnellweg, feste Ausgaben)
- Änderungen an der Sprecher-Erkennung selbst (PROJ-103)
- Begrüßung oder Wartesätze in der WebApp-Textansicht

## Akzeptanzkriterien
- [ ] AK-1: Angenommen der erste Turn einer Sprachsitzung, der Sprecher ist nicht erkannt (Gast) und die Anfrage läuft über den LLM-Pfad mit Überlegen (Ereignis „Überlegen beginnt“), wenn die Begrüßung gesprochen wird, dann lautet sie genau „Hallo Gast, einen Moment…“ (an die TTS gemockt übergeben) und enthält keine Frage.
- [ ] AK-2: Angenommen dieselbe Lage wie in AK-1, wenn die Antwort des LLM eintrifft, dann wird sie nach der Begrüßung gesprochen wie bisher; der Ablauf (Begrüßung ersetzt den Wartesatz, danach die Antwort) ist sonst unverändert.
- [ ] AK-3: Angenommen der erste Turn einer Sprachsitzung mit erkanntem Sprecher auf dem LLM-Pfad mit Überlegen, wenn die Begrüßung gesprochen wird, dann lautet sie wie bisher „Hallo {Name}, einen Moment…“.
- [ ] AK-4: Angenommen der erste Turn auf dem LLM-Pfad ohne Überlegen (die Antwort beginnt direkt mit Text), wenn die Antwort gesprochen wird, dann steht wie bisher „Hallo Gast,“ bzw. „Hallo {Name},“ vor dem ersten Satz.
- [ ] AK-5: Angenommen der erste Turn läuft über den Schnellweg oder ist eine feste Ausgabe (PROJ-83, PROJ-167), wenn geantwortet wird, dann entfällt die Begrüßung wie bisher, für Gäste und erkannte Sprecher.
- [ ] AK-6: Angenommen ein späterer Turn derselben Sitzung (nicht der erste) auf dem LLM-Pfad mit Überlegen, wenn der Wartesatz gesprochen wird, dann ist es der normale Wartesatz wie bisher, ohne Begrüßung.
- [ ] AK-7: Angenommen der erste Turn eines Gastes, bei dem die Anfrage hinter einer anderen Anfrage wartet (PROJ-156), wenn gesprochen wird, dann verhält es sich wie bisher: Der Warteschlangen-Satz wird statt der Begrüßung als Wartesatz gesprochen, und „Hallo Gast,“ steht vor dem ersten Satz der Antwort.
- [ ] AK-8: Angenommen ein erkannter Sprecher mit einer anderen Spracheinstellung als Deutsch, wenn die Begrüßung im ersten Turn gesprochen wird, dann wird sie deutsch gesprochen wie die übrigen festen Systemtexte; nur die LLM-Antwort folgt der Spracheinstellung (unverändert nach PROJ-144).
- [ ] AK-9: Angenommen die festen Begrüßungstexte in der Konfiguration, wenn sie geprüft werden, dann enthält keiner ein Fragezeichen und keiner fordert zu einer neuen Eingabe auf.
- [ ] AK-10: Angenommen die bestehenden Tests von `alice-speech-gateway` (darunter die Tests zu PROJ-43, PROJ-83, PROJ-156, PROJ-167), wenn die Änderung gebaut ist, dann sind alle grün; Tests, die den alten Gast-Text erwarten, sind auf den neuen Text angepasst.
- [ ] AK-11 (Live-Test nach Deploy): Angenommen ein unerkannter Sprecher am Voice PE, wenn er im ersten Turn eine Frage stellt, die über das LLM läuft (z. B. „Wie spät ist es?“), dann hört er „Hallo Gast, einen Moment…“ und danach die Antwort, ohne Gegenfrage.

## Edge Cases
- EC-1: Ein erkannter Sprecher hat keinen Anzeigenamen. Dann gilt er für die Begrüßung als Gast und hört „Hallo Gast, einen Moment…“ (wie bisher die Gast-Begrüßung, nur ohne Frage).
- EC-2: Ein Nutzer heißt mit Anzeigenamen „Gast“. Da beide Texte dieselbe Form haben, hört er „Hallo Gast, einen Moment…“; ein Unterschied entsteht nicht.
- EC-3: Der Turn wird durch Barge-in unterbrochen, bevor das Überlegen beginnt. Dann wird keine Begrüßung gesprochen, wie bisher.
- EC-4: Die Sitzung läuft über die WebApp-Sprachverbindung statt Voice PE. Dort gilt dieselbe Begrüßung, sofern der erste Turn begrüßt wird; am Verhalten, wann begrüßt wird, ändert sich nichts.

## Technische Anforderungen (optional)
- Kein neuer Dienst, keine neue Konfigurationsoption; nur der Wortlaut der Gast-Begrüßung ändert sich

## Offene Fragen
- Keine

## Product Decisions
- Gast-Begrüßung lautet „Hallo Gast, einen Moment…“, gleiche Form wie für erkannte Sprecher: Die Anfrage läuft schon, eine Gegenfrage verwirrt; die einheitliche Form unterscheidet nur Name und „Gast“ (2026-12-22)
- Begrüßung für erkannte Sprecher bleibt „Hallo {Name}, einen Moment…“: Sie enthält keine Frage und passt zum laufenden Auftrag (2026-12-22)
- Begrüßung bleibt deutsch wie alle festen Systemtexte (PROJ-144); eine Übersetzung nur der Begrüßung wäre uneinheitlich, alle festen Texte zusammen wären ein eigenes Feature (2026-12-22)
- Verworfen: Gast nur mit normalem Wartesatz oder ganz ohne Wartesatz begrüßen: Die Begrüßung zeigt, dass Alice den Sprecher nicht erkannt hat, und füllt die Wartezeit (2026-12-22)
