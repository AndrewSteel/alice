# PROJ-170: Stoppwörter in der Sprachsitzung

**Erstellt:** 2026-12-23
**Phase:** 4.4

<!-- Der Status steht nur in features/INDEX.md. Diese Datei schreibt nur der Mensch (/write-spec, /refine). -->

## Ausgangslage

Am Voice PE beenden „Stopp“, „halt“ usw. die Sprachsitzung heute nicht. Im Live-Test zu PROJ-103 AK-28 (2026-12-22) gingen „ausschalten“ und „Stopp!“ in der Folgefrage als Anfrage an den Agenten, Alice antwortete darauf, und die Sitzung endete erst durch die Zeitüberschreitung bei Stille.

Die vorhandene Liste `interrupt-phrases.yaml` gilt nur für das Dazwischenreden in der WebApp. Sie passt nicht für die Sprachsitzung: Sie enthält Satzanfänge wie „ich habe eine frage“ oder „das stimmt nicht“, die in der Folgefrage echte Anfragen einleiten, und vergleicht Teiltexte („Halt die Heizung auf 20 Grad“ würde passen).

Während Denken und Ausgabe ist das Mikrofon am Gerät aus (seit PROJ-42 bewusst ohne Barge-in, auch das Wake-Word hört dann nichts). Stoppwörter in diesen Phasen brauchen eine neue Firmware mit Echo-Unterdrückung und sind ein eigenes Feature (PROJ-172).

## Abhängigkeiten
- Benötigt: PROJ-42 (HA-Voice-Integration, Wyoming-Sitzung mit Folgefrage)
- Verwandt: PROJ-85 (Timer-Bestätigung beendet die Sitzung, hat Vorrang, siehe AK-5)
- Verwandt: PROJ-157 (Halluzinationsfilter in der Folgefrage, gleiches Vergleichsverfahren)
- Verwandt: PROJ-172 (Stoppwörter während Denken und Ausgabe, Firmware)

## User Stories
- Als Haushaltsmitglied möchte ich eine Sprachsitzung mit „Stopp“ oder „Ruhe“ beenden, damit Alice nicht auf das Stoppwort antwortet und das Gerät sofort wieder in Bereitschaft geht.
- Als Haushaltsmitglied möchte ich, dass Sätze, die nur mit einem solchen Wort beginnen („Halt die Heizung auf 20 Grad“), weiterhin als Anfrage bearbeitet werden.
- Als Admin möchte ich die Liste der Stoppwörter ohne Codeänderung anpassen können.

## Außerhalb des Umfangs
- Stoppwörter während Denken und Ausgabe am Voice PE (Mikrofon ist dann aus; eigenes Feature PROJ-172, Firmware).
- Bestätigung oder Ansage nach einem Stoppwort (z. B. „Okay“) (2026-12-23).
- Abbruch eines laufenden Einlernens (Einlernen per Sprache, Nachlernen am Gerät aus PROJ-103) per Stoppwort; dort bleibt alles wie heute.
- Änderungen am Dazwischenreden in der WebApp und an `interrupt-phrases.yaml`.
- Änderungen an der Timer-Bestätigung (PROJ-85) und am Halluzinationsfilter (PROJ-157).
- Sprecherprüfung für Stoppwörter.
- Änderungen an der Firmware.

## Akzeptanzkriterien
- [ ] AK-1: Angenommen eine Sprachsitzung am Voice PE nach mindestens einer Antwort, wenn der erkannte Text der Folgefrage „Stopp!“ lautet, dann geht keine Anfrage an den Agenten, es wird nichts gesprochen und die Sitzung endet (Gerät zurück auf Wake-Word).
- [ ] AK-2: Angenommen eine neue Sprachsitzung, wenn der erkannte Text im ersten Turn nach dem Wake-Word nur ein Stoppwort ist (z. B. „Halt.“) und kein Timer zu bestätigen ist, dann endet die Sitzung wie in AK-1.
- [ ] AK-3: Angenommen der erkannte Text beginnt mit einem Stoppwort oder enthält eines, ist aber nicht als Ganzes ein Eintrag der Liste (z. B. „Halt die Heizung auf 20 Grad“, „Stopp den Timer in der Küche“), wenn der Turn verarbeitet wird, dann geht er wie heute an den Agenten.
- [ ] AK-4: Angenommen ein Eintrag der Liste, wenn der erkannte Text sich nur durch Groß-/Kleinschreibung, Satzzeichen, Leerzeichen oder die Schreibweise der Umlaute (ä/ae, ö/oe, ü/ue, ß/ss) unterscheidet (z. B. „Hör auf!“, „hoer auf“, „Das war's.“ für „das wars“), dann zählt er als Stoppwort.
- [ ] AK-5: Angenommen am Gerät klingelt ein abgelaufener Timer, wenn der Nutzer „Stopp“ sagt, dann läuft die Timer-Bestätigung wie heute (Melodie stoppt, Ablauf-Ansage) und das Stoppwort löst nichts zusätzlich aus.
- [ ] AK-6: Angenommen ein laufendes Einlernen per Sprache oder ein Nachlernen am Gerät (PROJ-103), wenn der Nutzer dabei ein Stoppwort sagt, dann verhält sich das Einlernen wie heute (keine Behandlung als Stoppwort).
- [ ] AK-7: Angenommen ein Stoppwort wurde erkannt, wenn die Sitzung endet, dann steht im Gateway-Log genau eine Zeile mit Sitzung, Gerät, Turn-Nummer und erkanntem Text, aus der hervorgeht, dass die Sitzung durch ein Stoppwort endete.
- [ ] AK-8: Angenommen die Stoppwort-Liste ist eine Konfigurationsdatei des Gateways, wenn ein Eintrag hinzugefügt oder entfernt und der Dienst neu gestartet wird, dann gilt die geänderte Liste ohne Codeänderung.
- [ ] AK-9: Angenommen eine frische Installation, wenn die Beispieldatei der Liste verwendet wird, dann enthält sie: stopp, stop, halt, ruhe, abbrechen, schluss, ende, sei still, hör auf, das reicht, das wars; „ausschalten“ ist nicht enthalten.
- [ ] AK-10: Angenommen die Liste fehlt oder ist leer, wenn der Dienst startet, dann startet er trotzdem, schreibt eine Warnung ins Log und behandelt keinen Text als Stoppwort.
- [ ] AK-11: Angenommen ein Stoppwort wird erkannt, wenn der Sprecher nicht erkannt wurde (Gast), dann endet die Sitzung genauso wie bei einem erkannten Sprecher.
- [ ] AK-12: Angenommen ein Chat oder Dazwischenreden in der WebApp, wenn dort „Stopp“ gesagt oder geschrieben wird, dann verhält sich die WebApp wie heute.
- [ ] AK-13 (Live-Test nach Deploy): Angenommen ein Voice PE, wenn der Nutzer nach einer Antwort in der Folgefrage „Stopp“ sagt, dann antwortet Alice nicht, der Ring geht sofort aus, und das Gateway-Log zeigt die Zeile aus AK-7.
- [ ] AK-14 (Live-Test nach Deploy): Angenommen ein Voice PE, wenn der Nutzer in der Folgefrage „Halt, ich meinte das Licht im Büro“ sagt, dann bearbeitet Alice die Anfrage.

## Edge Cases
- EC-1: Whisper erkennt ein Stoppwort im Fernsehton während der Folgefrage. Die Sitzung endet still; das ist hingenommen, weil Ende ohne Antwort harmlos ist.
- EC-2: Whisper hängt an das Stoppwort etwas an („Stopp. Danke.“). Dann ist es kein Stoppwort im Sinne der Liste und geht an den Agenten wie heute (PROJ-157 regelt das Ende über „Danke“).
- EC-3: Ein Stoppwort ist zugleich eine Halluzination der Liste aus PROJ-157. Ergebnis ist in beiden Fällen ein stilles Ende; welche Log-Zeile erscheint, ist egal, solange genau eine Ende-Zeile geschrieben wird.
- EC-4: Der Nutzer sagt „Stopp“, während der Timer am Gerät klingelt, aber ein anderes Gerät hat den Timer gerade bestätigt. Die Behandlung aus PROJ-85 (Bestätigung ohne Text) hat weiter Vorrang (AK-5).
- EC-5: Die Liste enthält einen Eintrag doppelt oder in zwei Schreibweisen. Das hat keine Auswirkung.

## Technische Anforderungen
- Änderung nur im `alice-speech-gateway` (Wyoming-Sitzung); Firmware, Agent und WebApp bleiben unverändert.
- Eine Liste für alle Sprachen, wie die Halluzinationsliste aus PROJ-157.

## Offene Fragen
- Keine.

## Product Decisions
- Aufteilung: PROJ-170 deckt nur die Turns ab, in denen das Mikrofon an ist (erster Turn und Folgefrage, nur Gateway); Denken und Ausgabe kommen als PROJ-172 (Firmware, Echo-Unterdrückung, groß). Beide sind unabhängig test- und deploybar, und der Schaden im Alltag entsteht vor allem in der Folgefrage (2026-12-23).
- Bei einem Stoppwort endet die Sitzung still, ohne Agent und ohne Ansage, wie bei Timer-Bestätigung und verworfener Halluzination. Nach „Stopp“ will man Ruhe, eine Ansage kostet einen TTS-Aufruf (2026-12-23).
- Eigene Liste statt `interrupt-phrases.yaml`: Die Barge-in-Liste enthält Satzanfänge, die in der Folgefrage echte Anfragen sind (2026-12-23).
- Vergleich über den ganzen Text nach Normalisierung statt Teiltext: „Halt die Heizung …“ und „Stopp den Timer …“ müssen Anfragen bleiben (2026-12-23).
- „ausschalten“ ist kein Stoppwort: Es kann die Antwort auf eine Nachfrage des Agenten sein („Soll ich das Licht dimmen oder ausschalten?“) und würde dann verschluckt (2026-12-23).
- Gilt in jedem Turn einschließlich des ersten; die Timer-Bestätigung (PROJ-85) hat Vorrang, laufendes Einlernen bleibt unberührt (2026-12-23).
- Keine Sprecherprüfung: Ein ungewolltes stilles Ende ist harmlos, und kurze Wörter wie „Stopp“ werden ohnehin nicht zuverlässig erkannt (PROJ-103, Grenze unter 2 s) (2026-12-23).
- Bau über die Software Factory, anders als PROJ-169 und PROJ-171: Firmware und Gerät sind nicht betroffen, der Gateway lässt sich mit Mocks testen; nur AK-13 und AK-14 prüft der Mensch am Gerät (2026-12-23).
