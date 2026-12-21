# PROJ-160: Empfängerliste in der Mailsuche kürzen

**Erstellt:** 2026-12-20
**Phase:** 4.4

<!-- Der Status steht nur in features/INDEX.md. Diese Datei schreibt nur der Mensch (/write-spec, /refine). -->

Im Live-Test zu PROJ-156 (AK-24/25, 2026-12-18) endete eine Archivantwort mit „Diese Antwort ist unvollständig …“. Ursache: `search_emails` in `alice-search-tools` hängt an jeden Mail-Treffer die vollständige Empfängerliste (`to`, Name und Adresse je Empfänger), unabhängig davon, ob nach Empfängern gesucht wurde. Bei Rundmails (z. B. Chor-Verteiler mit 2.900 bis 4.500 Zeichen Empfängerliste je Mail) waren fünf Treffer zusammen 22.301 Zeichen groß. `alice-agent` kürzte das Tool-Ergebnis auf `TOOL_RESULT_MAX_CHARS` (12.000 Zeichen), und die Antwort wurde unvollständig.

Befund im Code (Stand 2026-12-20): Der Filter `recipient` sucht in To- und CC-Namen und -Adressen. Im Treffer steht aber nur die To-Liste, vollständig. CC steht gar nicht im Treffer. `get_source_details` liefert To und CC einer Mail vollständig aus der Quell-Markdown.

Dieses Feature ersetzt die vollständige Empfängerliste im Suchtreffer durch eine kurze Zusammenfassung: Anzahl, Vorschau und, bei Empfängerfilter, die passenden Empfänger. Die volle Liste gibt es weiter über `get_source_details`.

## Abhängigkeiten
- Benötigt: PROJ-128 (Such-Tools als Service): `search_emails` und `get_source_details` in `alice-search-tools`
- Betrifft: PROJ-134 (Agent-Kern): Tool-Beschreibung von `search_emails` in `alice-agent`
- Befund aus: PROJ-156 (Lebenszeichen im Chat-Stream), Live-Test AK-24/25

## User Stories
- Als Haushaltsmitglied möchte ich auf eine Frage nach Mails eine vollständige Antwort bekommen, auch wenn unter den Treffern Rundmails mit vielen Empfängern sind.
- Als Haushaltsmitglied möchte ich weiterhin erfahren, an wen eine Mail ging („an dich und Anna“, „an den ganzen Chor-Verteiler, 120 Empfänger“).
- Als Haushaltsmitglied möchte ich bei der Frage „Welche Mails gingen an Anna?“ sehen, dass Anna wirklich unter den Empfängern ist, auch bei einer Rundmail.

## Außerhalb des Umfangs
- `TOOL_RESULT_MAX_CHARS` ändern. Der Wert bleibt 12.000.
- Die Kürzung von Tool-Ergebnissen in `alice-agent` ändern (Hinweis „unvollständig“).
- `get_source_details` ändern. Die volle To- und CC-Liste bleibt dort, ebenso die Anzeige im Wiki-Quellpanel der WebApp.
- Andere Felder im Mail-Treffer kürzen (Fundstellen, Zusammenfassung).
- Die Dokumentsuche (`search_documents`, Feld `recipient` ist dort ein einzelner Text) und die strukturierten Abfragen.
- Eine allgemeine CC-Liste im Suchtreffer.
- Den Filter `recipient` selbst ändern (er sucht weiter in To und CC).

## Akzeptanzkriterien

### Treffer ohne Empfängerfilter
- [ ] AK-1: Angenommen eine Mailsuche ohne `recipient`, wenn Treffer zurückkommen, dann enthält kein Treffer die vollständige Empfängerliste. Stattdessen enthält jeder Treffer die Anzahl der To-Empfänger (z. B. `to_count`) und eine Vorschau der ersten 3 To-Empfänger mit Name und Adresse (z. B. `to_preview`).
- [ ] AK-2: Angenommen eine Mail mit höchstens 3 To-Empfängern, wenn sie als Treffer zurückkommt, dann enthält die Vorschau alle Empfänger, und die Anzahl stimmt mit der Vorschau überein.
- [ ] AK-3: Angenommen eine Mail mit mehr als 3 To-Empfängern, wenn sie als Treffer zurückkommt, dann sagt der Treffer, dass die vollständige Liste über `get_source_details` abrufbar ist.
- [ ] AK-4: Angenommen eine Mail ohne To-Empfänger (z. B. nur BCC), wenn sie als Treffer zurückkommt, dann ist die Anzahl 0 und die Vorschau leer, und die Suche bricht nicht ab.

### Treffer mit Empfängerfilter
- [ ] AK-5: Angenommen eine Mailsuche mit `recipient`, wenn Treffer zurückkommen, dann enthält jeder Treffer Anzahl und Vorschau wie in AK-1 und zusätzlich die Empfänger, auf die der Filter passt (z. B. `to_matched`), mit Name und Adresse. Die vollständige Liste steht auch hier nicht im Treffer.
- [ ] AK-6: Angenommen der Filter passt auf einen CC-Empfänger, wenn die Mail als Treffer zurückkommt, dann steht dieser Empfänger in den passenden Empfängern mit dem Hinweis, dass er in CC steht. Anzahl und Vorschau zählen weiter nur To-Empfänger.
- [ ] AK-7: Angenommen der Filter passt auf mehr als 10 Empfänger einer Mail (z. B. `recipient` = ein Domainteil), wenn die Mail als Treffer zurückkommt, dann stehen höchstens 10 passende Empfänger im Treffer, zusammen mit der Gesamtzahl der passenden Empfänger.
- [ ] AK-8: Angenommen der Filter passt wie heute auf Name oder Adresse (Teilstring, Groß-/Kleinschreibung egal), wenn er angewendet wird, dann findet die Suche dieselben Mails wie vor diesem Feature. Nur der Inhalt der Treffer ändert sich.

### Größe des Ergebnisses
- [ ] AK-9: Angenommen 5 Rundmails mit je 150 To-Empfängern (je rund 4.500 Zeichen Empfängerliste), wenn eine Mailsuche ohne `recipient` alle 5 liefert, dann ist das serialisierte Tool-Ergebnis kleiner als `TOOL_RESULT_MAX_CHARS` (12.000 Zeichen), und `alice-agent` kürzt es nicht.
- [ ] AK-10: Angenommen dieselben 5 Rundmails und ein `recipient`, der auf genau einen Empfänger je Mail passt, wenn die Suche alle 5 liefert, dann ist das Tool-Ergebnis ebenfalls kleiner als 12.000 Zeichen.

### Volle Liste und Anbindung
- [ ] AK-11: Angenommen eine Rundmail aus einem Suchtreffer, wenn `get_source_details` mit ihrer Quell-`id` aufgerufen wird, dann liefert es wie bisher die vollständige To- und CC-Liste.
- [ ] AK-12: Angenommen `alice-agent` bietet dem LLM `search_emails` an, wenn die Tool-Beschreibung gelesen wird, dann sagt sie, dass Treffer nur Anzahl und Vorschau der Empfänger enthalten und dass die vollständige Liste über `get_source_details` kommt.
- [ ] AK-13: Angenommen die bestehenden Tests von `alice-search-tools` und `alice-agent`, wenn sie laufen, dann sind sie grün. Tests, die die alte vollständige Liste im Treffer erwarten, werden auf das neue Format angepasst.

### Live-Tests nach Deploy
- [ ] AK-14 (Live-Test nach Deploy): Angenommen die WebApp, wenn eine Frage gestellt wird, deren Treffer Chor-Rundmails enthalten (wie im Befund aus PROJ-156 AK-24/25), dann ist die Antwort vollständig, ohne den Hinweis „Diese Antwort ist unvollständig“, und im Log von `alice-agent` ist das Tool-Ergebnis nicht gekürzt.
- [ ] AK-15 (Live-Test nach Deploy): Angenommen die WebApp, wenn „An wen ging die letzte Mail vom Chor?“ gefragt wird, dann nennt Alice die Anzahl der Empfänger bzw. einzelne Namen und erfindet keine Empfänger.
- [ ] AK-16 (Live-Test nach Deploy): Angenommen der DMS-Testkatalog aus `alice-agent-eval`, wenn er nach dem Deploy läuft, dann liegen Inhalt und Quelle nicht unter den Zielen aus PROJ-151 (Inhalt ≥ 90 %, Quelle ≥ 80 %, 0 erfundene Antworten).

## Edge Cases
- EC-1: Ein Empfänger hat nur eine Adresse und keinen Namen (oder umgekehrt). In Vorschau und passenden Empfängern steht, was da ist. Das fehlende Feld ist leer, wie heute.
- EC-2: Ein Empfänger steht in To und in CC. Für die Anzahl zählt er in To. In den passenden Empfängern steht er einmal, als To-Empfänger.
- EC-3: Namen- und Adressliste einer Mail sind unterschiedlich lang (unvollständige Kopfzeilen). Die Anzahl ist die Länge der längeren Liste, wie heute bei der Paarbildung.
- EC-4: Der Treffer stammt aus der Liste ohne Suchbegriff (neueste Mails, Zählung). Es gilt dasselbe Format wie bei der Suche mit Suchbegriff.
- EC-5: Der Filter `recipient` passt auf keinen einzelnen Empfänger im Treffer, obwohl die Suche die Mail gefunden hat (z. B. weil die Wörter des Filters über Name und Adresse verteilt sind). Dann sind die passenden Empfänger leer, und der Treffer bleibt in der Ergebnisliste.
- EC-6: Spam-Treffer (`category=spam`). Es gilt dasselbe Format.

## Technische Anforderungen
- Kein neuer Container, keine neue Umgebungsvariable.
- Testbar mit Wegwerf-Weaviate und Test-Mails mit vielen Empfängern.

## Offene Fragen
- Keine.

## Product Decisions
- Ohne Empfängerfilter enthält der Treffer Anzahl und Vorschau der ersten 3 To-Empfänger statt der vollständigen Liste. Das reicht für „an dich und Anna“ und für „an 120 Leute“ und braucht nur wenige hundert Zeichen. Die vollständige Liste gibt es über `get_source_details`. (2026-12-20)
- Auch mit Empfängerfilter enthält der Treffer keine vollständige Liste, sondern zusätzlich die passenden Empfänger. Der Grund: „Mails an Anna“ findet auch Rundmails mit Anna, und die vollständige Liste würde das Ergebnis wieder über 12.000 Zeichen treiben. Das weicht vom Roadmap-Eintrag („volle Liste bei Empfängersuche“) ab. (2026-12-20)
- Die passenden Empfänger enthalten auch CC-Treffer mit Hinweis `cc`, weil der Filter schon heute in CC sucht und Alice sonst nicht sieht, warum die Mail gefunden wurde. Anzahl und Vorschau zählen nur To. (2026-12-20)
- Höchstens 10 passende Empfänger je Treffer, mit Gesamtzahl. So bleibt das Ergebnis auch bei sehr breiten Filtern (Domainteil) klein. (2026-12-20)
- `TOOL_RESULT_MAX_CHARS` bleibt bei 12.000. Das Problem ist das Format des Treffers, nicht die Grenze. (2026-12-18, Roadmap-Eintrag)
