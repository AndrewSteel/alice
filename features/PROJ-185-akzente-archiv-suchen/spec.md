# PROJ-185: Akzente bei allen Archiv-Suchen gleichsetzen

**Erstellt:** 2026-12-31
**Phase:** 4.6

<!-- Der Status steht nur in features/INDEX.md. Diese Datei schreibt nur der Mensch (/write-spec, /refine). -->

## Ausgangslage
- Die Bildsuche mit Ort „Mogan“ findet 0 Treffer, mit „Mogán“ 5 (Messung 2026-12-30). Betroffen sind 14 Städte (351 Bilder) und 18 Stadtteile (151 Bilder).
- Textsuche und Filter bei Bildern, Dokumenten und Mails setzen nur Umlaute, ß und é/è teilweise gleich.
- Die Dokumentliste ohne Suchtext, die strukturierten Abfragen und die Wiki-Suche setzen gar nichts gleich. PROJ-151 AK-15 ist damit nicht erfüllt.

## Abhängigkeiten
- Benötigt: PROJ-119 (Strukturierte Dokumentdaten) — Daten der strukturierten Abfragen
- Benötigt: PROJ-127 (RAG-Index) — Suchindex für Dokumente, Mails und Bilder
- Benötigt: PROJ-128 (Such-Tools als Service) — Suchen und strukturierte Abfragen
- Benötigt: PROJ-131 (Wiki-Ansicht) und PROJ-132 (Wiki-Tool) — Wiki-Suche
- Benötigt: PROJ-151 (Antwortqualität des Chats) — bisherige Gleichsetzung von Akzenten und Umlauten

## Schreibweisen-Regel
1. Buchstaben mit Akzent gelten als gleich mit dem Grundbuchstaben (á = a, ñ = n, ç = c, auch ø = o, ł = l), in beide Richtungen.
2. ä, ö, ü gelten als gleich mit ae, oe, ue **und** mit a, o, u. ß = ss, æ = ae, œ = oe.
3. „ue“ und „u“ gelten untereinander nicht als gleich (ebenso ae/a, oe/o).
4. Groß- und Kleinschreibung spielt wie bisher keine Rolle.

| Gesucht | Gefunden |
|---|---|
| Müller | Müller, Mueller, Muller |
| Mueller | Müller, Mueller |
| Muller | Müller, Muller |
| Mogan oder Mogán | Mogan, Mogán |
| Strasse oder Straße | Strasse, Straße |

## User Stories
- Als Haushaltsmitglied möchte ich Fotos eines Ortes finden, auch wenn ich seinen Namen ohne Akzent schreibe oder spreche, damit ich die genaue Schreibweise nicht kennen muss.
- Als Haushaltsmitglied möchte ich Dokumente und Mails eines Absenders unabhängig von der Schreibweise seines Namens finden, damit mir keine entgehen.
- Als Haushaltsmitglied möchte ich, dass Summen über Buchungen und Rechnungen alle Schreibweisen eines Namens enthalten, damit sie stimmen.
- Als Haushaltsmitglied möchte ich Wiki-Seiten im Chat und in der WebApp ohne Akzente finden, damit ich schnell tippen kann.

## Außerhalb des Umfangs
- Titelfilter in ETL-Status und Chatliste
- Tippfehler-Toleranz und ähnlich klingende Namen
- Umschrift nicht-lateinischer Schriften (z. B. Pinyin)
- Zusammenlegen von Schreibweisen in gruppierten Auswertungen: „Müller“ und „Mueller“ bleiben zwei Gruppen
- Insel und Region bei Bildern (PROJ-186)
- Änderungen an Quell-Markdowns; neue LLM-Läufe

## Akzeptanzkriterien

### Bilder, Dokumente, Mails
- [ ] AK-1: Angenommen je ein Bild mit Stadt „Mogán“ und „Mogan“, wenn mit Ort „Mogan“ oder „Mogán“ gesucht wird, dann liefern beide Suchen beide Bilder und dieselbe Gesamtzahl. Dasselbe gilt für Stadtteil und Land.
- [ ] AK-2: Angenommen ein Ort mit mehreren verschiedenen Akzenten (z. B. „Écija de São Tomé“), wenn er ganz ohne Akzente gesucht wird, dann wird das Bild gefunden.
- [ ] AK-3: Angenommen Dokumente mit den Absendern „Müller“, „Mueller“ und „Muller“, wenn nach jeder der drei Schreibweisen gefiltert wird, dann entsprechen die Treffer der Tabelle oben, mit und ohne Suchtext. Dasselbe gilt für Empfänger und Tags.
- [ ] AK-4: Angenommen Mails mit denselben drei Schreibweisen, wenn nach Absender oder Empfänger (An/CC) gefiltert wird, dann entsprechen die Treffer der Tabelle, auch bei weitergeleiteten Mails (PROJ-151 AK-16).
- [ ] AK-5: Angenommen der Empfängerfilter findet eine Mail über eine andere Schreibweise, wenn das Ergebnis geliefert wird, dann steht dieser Empfänger in der Liste der passenden Empfänger (PROJ-160).
- [ ] AK-6: Angenommen je ein Dokument, eine Mail und ein Bild, deren Text „Peñíscola“ enthält, wenn mit Suchtext „Peniscola“ gesucht wird, dann werden alle drei über den Wortvergleich gefunden, nicht nur über die Bedeutungsähnlichkeit. Umgekehrt gilt dasselbe.
- [ ] AK-7: Angenommen zwei sonst gleiche Texte mit „schön“ und „schon“, wenn nach „schön“ gesucht wird, dann steht der Treffer mit „schön“ vorn.

### Strukturierte Abfragen
- [ ] AK-8: Angenommen Daten in verschiedenen Schreibweisen, wenn Buchungen (Gegenpartei, Zweck, Bank), Kontoauszüge (Bank), Rechnungen (Absender, Position), Verträge (Art, Partner), Wertpapiere (Name, Bank) oder Dokumente (Absender, Empfänger, Tags) gefiltert werden, dann gilt die Schreibweisen-Regel für jeden dieser Filter.
- [ ] AK-9: Angenommen Rechnungen von „Müller“ (100 €) und „Mueller“ (50 €), wenn die Summe für „Müller“ oder „Mueller“ abgefragt wird, dann ist sie jeweils 150 € bei Anzahl 2, und die Belege nennen beide Dokumente.

### Wiki
- [ ] AK-10: Angenommen eine Wiki-Seite mit „Mogán“ im Titel, Alias oder Text, wenn im Chat-Tool oder in der WebApp nach „Mogan“ gesucht wird, dann wird sie gefunden, auch als Teil einer Suche mit mehreren Wörtern.
- [ ] AK-11: Angenommen ein Wiki-Treffer in anderer Schreibweise, wenn der Ausschnitt in der WebApp erscheint, dann zeigt er die Fundstelle in Originalschreibweise und hebt genau sie hervor.
- [ ] AK-12: Angenommen zwei Wiki-Seiten auf gleicher Rangstufe, wenn eine die getippte Schreibweise enthält, dann steht sie vorn.

### Anzeige, Rechte, Bestand
- [ ] AK-13: Angenommen ein Treffer über eine andere Schreibweise, wenn er ausgegeben wird, dann stehen alle Texte und Namen in Originalschreibweise.
- [ ] AK-14: Angenommen ein Gast, wenn er sucht, dann hat er wie bisher keinen Zugriff. Gelöschte Quellen und Spam bleiben ausgeschlossen wie bisher.
- [ ] AK-15: Angenommen ein Bestand von vor dem Deploy, wenn die Umstellung durchgelaufen ist, dann gelten AK-1 bis AK-12 auch für ihn, und die Zahl der Quellen im Index ist unverändert.
- [ ] AK-16: Angenommen die Umstellung läuft, wenn gesucht wird, dann liefert die Suche mindestens die Treffer von vorher und keinen Fehler.
- [ ] AK-17: Angenommen die Umstellung wird abgebrochen oder der Dienst neu gestartet, wenn sie erneut läuft, dann endet sie vollständig, ohne fehlende oder doppelte Einträge.
- [ ] AK-18: Angenommen die Umstellung läuft, wenn sie Daten verarbeitet, dann ruft sie das LLM nicht auf und verändert keine Quell-Markdown.
- [ ] AK-19: Angenommen eine neue Quelle nach dem Deploy, wenn sie den ETL durchlaufen hat, dann ist sie ohne weiteren Schritt nach der Schreibweisen-Regel auffindbar, auch wenn die Umstellung des Bestands noch läuft.

### Live-Tests nach Deploy
- [ ] AK-20 (Live-Test nach Deploy): Angenommen der umgestellte Bestand, wenn die Bildsuche mit Ort „Mogan“ und mit „Mogán“ läuft, dann ist die Trefferzahl gleich und größer als 0.
- [ ] AK-21 (Live-Test nach Deploy): Angenommen zehn typische Suchen, vor und nach dem Deploy gemessen, wenn die Zeiten verglichen werden, dann dauern sie im Median höchstens 200 ms länger als vorher. Keine läuft in die Zeitüberschreitung, auch nicht der Mail-Absenderfilter.
- [ ] AK-22 (Live-Test nach Deploy): Angenommen der Chat in der WebApp, wenn der Nutzer „Zeige mir Fotos aus Mogan“ schreibt, dann erscheinen Bilder aus Mogán.

## Edge Cases
- EC-1: Akzent als eigenes Zeichen gespeichert (a + ´, z. B. aus macOS-Dateinamen) → gilt als gleich mit „á“.
- EC-2: Chinesische und andere nicht-lateinische Texte → Suche unverändert, keine Zeichen gehen verloren.
- EC-3: Suchbegriff mit `%`, `_` oder `*` → wird wie bisher behandelt, nicht als neuer Platzhalter.
- EC-4: IBAN, ISIN, Depot- und Rechnungsnummern → Verhalten unverändert.
- EC-5: Mehrere Wörter im Filter („Las Palmas de Gran Canaria“) → wie bisher muss jedes Wort passen, jedes in beliebiger Schreibweise.
- EC-6: Dieselbe Quelle passt über mehrere Schreibweisen → sie erscheint und zählt einmal.
- EC-7: Weaviate oder PostgreSQL nicht erreichbar → Fehlermeldung wie bisher, nie ein leeres Ergebnis.

## Technische Anforderungen
- Suchindex und Datenbank dürfen einmalig neu aufgebaut oder ergänzt werden; kein neuer Container.
- Dieselbe Schreibweisen-Regel gilt in allen betroffenen Diensten, geprüft mit denselben Testfällen.
- Die Deploy-Schritte nennen Start, Fortschrittsanzeige, geschätzte Dauer und Rückweg der Umstellung.

## Offene Fragen
- Keine

## Product Decisions
- Alle Archiv-Suchen einschließlich strukturierter Abfragen und Wiki: Der Nutzer weiß nicht, welche Suche das Modell wählt (2026-12-31)
- Umlaute gelten als gleich mit beiden Schreibweisen (ue und u): „Muller“ kommt in ausländischen Buchungstexten und Mails vor (2026-12-31)
- „ue“ und „u“ untereinander nicht gleich: sonst würde „Neue“ mit „Neu“ gleichgesetzt (2026-12-31)
- „schon“/„schön“ als gleich hingenommen, getippte Schreibweise zuerst: kleiner Nachteil gegenüber fehlenden Treffern (2026-12-31)
- Einmaliger Umbau des Index erlaubt, aber ohne LLM, unterbrechbar und bei laufender Suche: Durchprobieren von Schreibweisen deckt nicht alle Akzente ab (2026-12-31)
- Gruppierte Auswertungen legen Schreibweisen nicht zusammen: Gruppen zeigen die Namen, wie sie in den Dokumenten stehen (2026-12-31)
- Höchstens 200 ms längere Suche im Median: Obergrenze für „nicht spürbar langsamer“ (2026-12-31)
