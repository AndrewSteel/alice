# PROJ-171: Wake-Word-Melodie nicht als Sprache werten

**Erstellt:** 2026-12-22
**Phase:** 4.4

<!-- Der Status steht nur in features/INDEX.md. Diese Datei schreibt nur der Mensch (/write-spec, /refine). -->

## Ausgangslage

Im Live-Test zu PROJ-169 (2026-12-22, Büro und Küche) endeten zwei Aufnahmen am Voice PE schon nach 1,0 bzw. 1,3 s, bevor der Nutzer sprach. Whisper fand darin keine Sprache, die Sitzung endete ohne Antwort, und für den Nutzer wirkt die Wartezeit nach dem Wake-Word sehr kurz.

Vermutete Ursache: Die Firmware (`devices/ha-voice-pe/`) startet die Aufnahme sofort beim Wake-Word, während die Wake-Word-Melodie noch läuft (Gerätelog: Aufnahmebeginn etwa 0,6 s vor dem Ende der Melodie). Das Mikrofon wertet die Melodie als Sprache. Nach ihrem Ende beendet die Stille-Regel (`silence_ms`, 900 ms) die Aufnahme. Die Wartezeit ohne Sprache (4 s, PROJ-169) greift dann gar nicht.

Die Ursache wird vor dem Fix am Gerät bestätigt (Schritt 1, AK-1 bis AK-3).

## Abhängigkeiten
- Benötigt: PROJ-42 (HA-Voice-Integration, eigene Firmware `wyoming_satellite`)
- Benötigt: PROJ-57 (adaptive Stille-Erkennung)
- Benötigt: PROJ-169 (Wartezeit 4 s ohne Sprache, Höchstdauer 15 s ab der ersten Sprache)

## User Stories
- Als Haushaltsmitglied möchte ich nach dem Wake-Word die vollen 4 s Zeit zum Ansetzen haben, damit die Sitzung nicht endet, bevor ich etwas sage.
- Als Haushaltsmitglied möchte ich auch dann verstanden werden, wenn ich schon während der Melodie zu sprechen beginne.

## Außerhalb des Umfangs
- Folgefrage nach einer Antwort: bleibt wie heute (Mikrofon 400 ms nach dem Ende der Antwort, keine neue Sperre). Endet eine Folgefrage zu früh, wird das ein eigener Befund (2026-12-22).
- Änderungen an der Melodie selbst (Länge, Lautstärke, Datei) oder am Paket, das sie abspielt.
- Änderungen an Stille-Schwelle, `silence_ms` und Lärmpegel (PROJ-57).
- Änderungen an Gateway und Agent.
- Echo-Unterdrückung oder Filtern der Melodie aus dem Audio, das an das Gateway geht.

## Akzeptanzkriterien

### Schritt 1: Ursache bestätigen (eigener Build, vor dem Fix)
- [ ] AK-1: Angenommen eine Aufnahme, wenn das Gerät darin zum ersten Mal Sprache erkennt, dann schreibt es eine Log-Zeile mit der Zeit seit Aufnahmebeginn (ms), dem Pegel dieses Frames und der Stille-Schwelle der Aufnahme.
- [ ] AK-2: Angenommen eine Aufnahme ohne erkannte Sprache, wenn sie still endet (Wartezeit ohne Sprache), dann bleibt das Log wie heute (keine Zeile aus AK-1).
- [ ] AK-3 (Live-Test vor dem Fix): Angenommen ein Gerät mit dem Build aus Schritt 1, wenn der Nutzer das Wake-Word sagt und danach mehrmals schweigt, dann zeigt das Log, ob die erste Sprache innerhalb der Melodie liegt und die Aufnahme etwa `silence_ms` nach dem Ende der Melodie endet. Bestätigt sich das nicht, wird Schritt 2 nicht gebaut und die Spec angepasst.

### Schritt 2: Fix
- [ ] AK-4: Angenommen eine Aufnahme nach dem Wake-Word, wenn die Melodie noch läuft, dann zählt kein Frame als Sprache (keine Stille-Regel, kein Start der 15 s aus PROJ-169), das Gerät schickt das Audio aber weiter an das Gateway.
- [ ] AK-5: Angenommen die Melodie ist zu Ende, wenn danach die Nachlaufzeit (Vorgabe 200 ms) vergangen ist, dann zählt Sprache wieder wie heute.
- [ ] AK-6: Angenommen das Gerät kann das Ende der Melodie nicht feststellen (z. B. der Lautsprecher meldet nie „fertig“), wenn seit Aufnahmebeginn die Obergrenze (Vorgabe 2 s) vergangen ist, dann zählt Sprache trotzdem wieder.
- [ ] AK-7: Angenommen nach dem Wake-Word wird nicht gesprochen, wenn ab dem Ende der Sperre (AK-5 bzw. AK-6) 4 s ohne Sprache vergehen, dann endet die Sitzung still wie heute (Wartezeit aus PROJ-169 läuft ab dem Ende der Sperre, nicht ab Aufnahmebeginn).
- [ ] AK-8: Angenommen der Nutzer beginnt während der Melodie zu sprechen und spricht danach weiter, wenn die Sperre endet, dann zählt die Sprache ab diesem Zeitpunkt, und die Aufnahme endet wie heute am Satzende; der Anfang des Satzes ist im Audio an das Gateway enthalten.
- [ ] AK-9: Angenommen eine Folgefrage nach einer Antwort, wenn das Mikrofon wieder einschaltet, dann gilt keine Sperre (Verhalten wie heute).
- [ ] AK-10: Angenommen eine Gerätekonfiguration ohne Angaben zu Nachlaufzeit und Obergrenze, wenn die Firmware gebaut wird, dann gelten 200 ms und 2 s; sind Werte angegeben, gelten diese. Das Startlog zeigt beide Werte.
- [ ] AK-11: Angenommen die Beispielkonfiguration und die Geräte-README, wenn sie gelesen werden, dann beschreiben sie beide Werte mit ihren Vorgaben und dass die Sperre nur nach dem Wake-Word gilt.
- [ ] AK-12: Angenommen die Sperre endet, wenn das passiert, dann schreibt das Gerät eine Log-Zeile mit dem Grund (Melodie zu Ende oder Obergrenze) und der Zeit seit Aufnahmebeginn.
- [ ] AK-13 (Live-Test nach Deploy): Angenommen beide Voice PE mit der neuen Firmware, wenn der Nutzer nach dem Wake-Word schweigt, dann endet die Sitzung erst etwa 4 s nach dem Ende der Melodie still, und es gibt keine Aufnahme von etwa 1 s ohne Sprache mehr.
- [ ] AK-14 (Live-Test nach Deploy): Angenommen beide Voice PE mit der neuen Firmware, wenn der Nutzer direkt nach der Melodie einen kurzen Satz sagt, dann wird er erkannt und beantwortet wie bisher; ebenso das Nachlernen am Gerät (PROJ-103).

## Edge Cases
- EC-1: Der Nutzer sagt ein sehr kurzes Wort (z. B. „Stopp“) ganz innerhalb der Melodie und dann nichts mehr. Es zählt nicht als Sprache, die Sitzung endet nach 4 s still. Hingenommen; das Wake-Word lässt sich wiederholen.
- EC-2: Die Melodie ist stumm geschaltet oder spielt gar nicht. Die Sperre endet über die Erkennung „Melodie zu Ende“ sofort bzw. spätestens nach der Obergrenze (AK-6).
- EC-3: Wake-Word während einer laufenden Sitzung (Neustart). Die neue Aufnahme bekommt wieder eine Sperre, weil wieder eine Melodie spielt.
- EC-4: Der Lautsprecher-Zustand ist laut Komponente unzuverlässig (`is_running()`, `[VERSION]`-Marker), und die Melodie spielt über die Ansage-Pipeline des Pakets. Lässt sich das Ende der Melodie nicht zuverlässig feststellen, gilt nur die feste Sperrzeit (siehe Product Decisions); dann sagt die Umsetzung das ausdrücklich in `design.md`.
- EC-5: Dauerlärm (PROJ-57): Er zählt erst nach der Sperre als Sprache; die 15 s Höchstdauer laufen dann ab dort. Die Aufnahme endet also spätestens Sperre + 15 s nach ihrem Beginn.

## Technische Anforderungen
- Änderung nur in der Firmware-Komponente unter `devices/ha-voice-pe/`; Gateway und Agent bleiben unverändert.
- Die Gerätedateien `espHome-*.yaml` sind gitignored; Werte darin werden lokal angepasst.
- Zwei Builds: Schritt 1 (nur Log) und Schritt 2 (Fix), dazwischen der Live-Test AK-3.

## Offene Fragen
- Keine.

## Product Decisions
- Sprache zählt nach dem Wake-Word erst, wenn der Lautsprecher mit der Melodie fertig ist, plus 200 ms Nachlaufzeit, höchstens aber 2 s ab Aufnahmebeginn: passt für jede Melodie und jede Startverzögerung, die Obergrenze verhindert eine hängende Sperre. Rückfall, falls das Ende der Melodie nicht zuverlässig lesbar ist: feste Sperrzeit ab Aufnahmebeginn, Vorgabe aus dem in AK-3 gemessenen Melodie-Ende plus Nachlaufzeit, einstellbar (2026-12-22).
- Audio wird während der Sperre weiter an das Gateway geschickt: Wer in die Melodie hineinspricht, verliert den Satzanfang nicht (2026-12-22).
- Nur nach dem Wake-Word, nicht vor der Folgefrage: Dort spielt keine Melodie, und der Befund trat nur nach dem Wake-Word auf (2026-12-22).
- Ursache zuerst mit einer eigenen Log-Zeile am Gerät bestätigen, dann den Fix bauen: Kein Fix gegen eine falsche Ursache; die Log-Zeile bleibt dauerhaft für spätere Fehlersuche (2026-12-22).
- Nachlaufzeit und Obergrenze in der Gerätekonfiguration einstellbar, wie die Werte aus PROJ-169 (2026-12-22).
- Lokal gebaut statt über die Software Factory: Die Factory kann die Firmware weder kompilieren noch am Gerät prüfen, und Gerätedateien und Flashen liegen ohnehin beim Menschen (wie PROJ-169, 2026-12-22).
