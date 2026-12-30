# PROJ-183: Hinweis „Antwort unvollständig“ nur, wenn wirklich etwas fehlt

**Erstellt:** 2026-12-30
**Phase:** 4.6

<!-- Der Status steht nur in features/INDEX.md. Diese Datei schreibt nur der Mensch (/write-spec, /refine). -->

Alice hängt an richtige und vollständige Antworten den Satz „Diese Antwort ist unvollständig, weil ein Abfrageergebnis zu groß war“. Beobachtet wurde das bei Fragen zu Dokumenten, zum Wiki und zu Wertpapieren.

Befund im Code (Stand 2026-12-30):
- `alice-agent` schneidet jedes Werkzeugergebnis über `TOOL_RESULT_MAX_CHARS` (12.000 Zeichen) mitten im JSON ab und hängt dann immer den festen Hinweis an. Ob der Antwort etwas fehlt oder das Modell danach erfolgreich nachgefragt hat, spielt keine Rolle.
- `search_documents` liefert je Treffer bis zu 3 ungekürzte Textausschnitte. Messung: 5 Treffer 4.000 bis 10.200 Zeichen, 20 Treffer 41.200 Zeichen, davon rund 60 % Ausschnitte. `search_emails` ist genauso aufgebaut.
- `wiki_read_page` begrenzt den Seitentext auf 8.000 Zeichen. Die Listen der Seitenlinks und Rückverweise (je bis zu 50 Einträge) zählen dabei nicht mit.
- Die Listen der `query_*`-Werkzeuge haben bis zu 100 Einträge ohne Größengrenze. Bei Rechnungen kommen alle Positionen dazu.

Dieses Feature sorgt dafür, dass die eigenen Archiv- und Wiki-Werkzeuge das Limit selbst einhalten: Sie kürzen zuerst Nebensächliches und lassen nur ganze Einträge weg. Der Hinweis erscheint nur noch, wenn Einträge fehlen, und nennt dann Zahlen.

**Begriffe:** *Limit* = `TOOL_RESULT_MAX_CHARS`, gemessen am Ergebnis, wie es an das Modell geht. *Eintrag* = ein Treffer, eine Buchung, eine Rechnung, eine Wiki-Seite in der Trefferliste oder eine Gruppe einer Auswertung.

## Abhängigkeiten
- Benötigt: PROJ-128 (Such-Tools als Service): Suchen, `query_*`, `get_source_details`
- Benötigt: PROJ-132 (Wiki-Tool): `wiki_search`, `wiki_read_page`
- Ändert: PROJ-134 (Agent-Kern), AK-13: Kürzung und fester Hinweis
- Beachtet: PROJ-151 (Quellenmarken an den Treffern), PROJ-160 (Empfänger in Mail-Treffern), PROJ-150 (Home Assistant über MCP, AK-14 gilt weiter)
- Verwandt: PROJ-184 (Trefferkacheln erst zum Ergebnis)

## User Stories
- Als Haushaltsmitglied möchte ich auf Übersichtsfragen wie „Welche Notenblätter haben wir?“ alle gefundenen Treffer genannt bekommen, auch wenn es viele sind.
- Als Haushaltsmitglied möchte ich den Hinweis auf eine unvollständige Antwort nur sehen, wenn wirklich etwas fehlt, damit ich ihm vertrauen kann.
- Als Haushaltsmitglied möchte ich erfahren, wie viel fehlt und wie ich an den Rest komme.
- Als Admin möchte ich, dass auch künftige Werkzeuge das Limit einhalten, damit der Fehler nicht mit jedem neuen Werkzeug zurückkommt.

## Außerhalb des Umfangs
- Die Trefferkacheln der WebApp ändern: wann sie erscheinen und welche (PROJ-184).
- Den Wert von `TOOL_RESULT_MAX_CHARS` ändern. Er bleibt 12.000.
- Ergebnisse von Home Assistant und anderen MCP-Servern umformen. Sie werden weiter abgeschnitten.
- Kalender, Listen, Timer, Gedächtnis und die HA-Steuerung umbauen. Für sie gilt weiter die Kürzung in `alice-agent`.
- Der Hinweis bei Kontext-Überlauf des Modells (PROJ-134 AK-14).
- Suche, Rangfolge und Standardanzahl der Treffer ändern.
- Automatisches Nachladen fehlender Einträge und Blättern in Ergebnissen.

## Akzeptanzkriterien

### Suchen (`search_documents`, `search_emails`, `search_images`, `wiki_search`)
- [ ] AK-1: Angenommen das ungekürzte Ergebnis passt ins Limit, wenn eine Suche läuft, dann ist das Ergebnis inhaltlich dasselbe wie vor diesem Feature.
- [ ] AK-2: Angenommen 20 passende Dokumente mit je 3 Ausschnitten und zusammen rund 41.000 Zeichen, wenn `search_documents` mit `limit=20` läuft, dann bekommt das Modell alle 20 Treffer mit Titel, Typ, Datum, Absender und `source_id`, das Ergebnis passt ins Limit, und die Antwort enthält keinen Hinweis.
- [ ] AK-3: Angenommen 20 passende Mails mit langen Ausschnitten, wenn `search_emails` mit `limit=20` läuft, dann gilt AK-2 entsprechend mit Betreff, Datum, Absender und `source_id`.
- [ ] AK-4: Angenommen ein Suchergebnis ist zu groß, wenn es gekürzt wird, dann in dieser Reihenfolge: (1) Textausschnitte, (2) Zusammenfassungen bzw. Beschreibungen, (3) ganze Treffer, die schwächsten zuerst (bei Sortierung nach Datum die ältesten). Ein späterer Schritt greift nur, wenn der vorige nicht reicht.
- [ ] AK-5: Angenommen Ausschnitte werden gekürzt, wenn das Ergebnis Treffer verschiedener Ränge enthält, dann hat kein Treffer weniger Ausschnitttext zur Verfügung als ein schlechter platzierter, und gekürzte Texte sind als gekürzt erkennbar (z. B. „…“).
- [ ] AK-6: Angenommen 50 Treffer von `wiki_search`, die zusammen zu groß sind, wenn das Ergebnis gekürzt wird, dann werden zuerst Ausschnitte und Aliase gekürzt, und Seiten-ID, Typ und Titel bleiben je Treffer erhalten.

### Wiki-Seite und Quelldetails
- [ ] AK-7: Angenommen eine Wiki-Seite mit rund 8.000 Zeichen Text und je 50 Seitenlinks und Rückverweisen, wenn `wiki_read_page` sie liest, dann passt das Ergebnis ins Limit, der Seitentext ist so vollständig wie vor diesem Feature, nur die Link-Listen sind gekürzt, das Ergebnis sagt dies, und die Antwort enthält keinen Hinweis.
- [ ] AK-8: Angenommen ein Dokument mit langem Text und umfangreichen Zusatzdaten (z. B. Rechnung mit 200 Positionen), wenn `get_source_details` läuft, dann passt das Ergebnis ins Limit, nennt bei gekürzten Positionen gelieferte und gesamte Anzahl und meldet nicht gelieferte Seiten wie bisher zum Nachladen.
- [ ] AK-9: Angenommen eine Wiki-Seite oder ein Dokumenttext ist länger als die bestehende Obergrenze von 8.000 Zeichen, wenn das Werkzeug wie bisher sauber gekürzt liefert und das Nachladen anbietet, dann erscheint kein fester Hinweis.

### Strukturierte Abfragen (`query_*`)
- [ ] AK-10: Angenommen 100 passende Buchungen, von denen nur ein Teil ins Limit passt, wenn `query_bookings` mit `mode=list` und `limit=100` läuft, dann enthält das Ergebnis nur ganze Einträge in der bisherigen Reihenfolge und nennt gezeigte und gefundene Anzahl. Gleiches gilt für `query_statements`, `query_invoices`, `query_contracts`, `query_securities` und `query_documents`.
- [ ] AK-11: Angenommen Rechnungen mit sehr vielen Positionen, wenn `query_invoices` zu groß wird, dann werden zuerst Positionen gekürzt (mit Gesamtzahl je Rechnung) und erst danach ganze Rechnungen weggelassen. Wurde nach einer Position gesucht (`item`), bleiben passende Positionen vor den übrigen erhalten.
- [ ] AK-12: Angenommen eine Auswertung (`mode=summary`) mit so vielen Gruppen, dass sie zu groß ist, wenn sie gekürzt wird, dann bleiben die Gesamtsummen über alle Daten unverändert richtig, nur ganze Gruppen entfallen (bei Monat und Jahr die ältesten, sonst die mit der kleinsten Anzahl), und das Ergebnis nennt gezeigte und gesamte Anzahl der Gruppen.

### Hinweis in der Antwort
- [ ] AK-13: Angenommen es wurden nur Ausschnitte, Zusammenfassungen, Link-Listen, Aliase oder Rechnungspositionen gekürzt, wenn die Antwort fertig ist, dann enthält sie keinen Hinweis.
- [ ] AK-14: Angenommen ein Ergebnis enthält 45 von 100 gefundenen Einträgen, wenn die Antwort in der WebApp fertig ist, dann endet sie mit einem festen, nicht vom Modell geschriebenen Hinweis mit beiden Zahlen und dem Rat, genauer zu fragen, z. B. „Hinweis: Es wurden nur 45 von 100 Einträgen berücksichtigt. Mit einer genaueren Frage, z. B. einem kürzeren Zeitraum, bekommst du den Rest.“
- [ ] AK-15: Angenommen derselbe Fall per Sprache, wenn die Antwort gesprochen wird, dann ist der Hinweis ein kurzer Satz ohne Markdown, z. B. „Das waren 45 von 100 Einträgen.“
- [ ] AK-16: Angenommen die Sprache des Nutzers ist Englisch, wenn ein Hinweis erscheint, dann ist er englisch, in WebApp und Sprache.
- [ ] AK-17: Angenommen es gibt mehr passende Einträge als die angefragte Anzahl (`more_available`), wenn zusätzlich Einträge wegen des Limits fehlen, dann nennt der Hinweis die exakte Gesamtzahl, wenn sie bekannt ist, sonst „mehr als 100“ statt „100“.
- [ ] AK-18: Angenommen ein Ergebnis war unvollständig, wenn dasselbe Werkzeug später in derselben Anfrage ein vollständiges, nicht leeres Ergebnis ohne Fehler liefert, dann erscheint der Hinweis nicht.
- [ ] AK-19: Angenommen ein Ergebnis war unvollständig, wenn danach nur ein anderes Werkzeug ein vollständiges Ergebnis liefert, dann erscheint der Hinweis.
- [ ] AK-20: Angenommen mehrere Werkzeuge haben unvollständige Ergebnisse geliefert, wenn die Antwort fertig ist, dann erscheint genau ein Hinweis, ohne Zahlen.
- [ ] AK-21: Angenommen das Ergebnis eines MCP-Servers (z. B. Verlauf aus Home Assistant) ist zu groß, wenn es abgeschnitten wird, dann erscheint der bisherige feste Hinweis ohne Zahlen. AK-18 gilt auch hier.

### Kacheln
- [ ] AK-22: Angenommen eine Suche findet 100 Bilder und dem Modell werden wegen des Limits weniger übergeben, wenn die Antwort in der WebApp erscheint, dann zeigt sie weiter Kacheln für alle 100 Bilder, und es erscheint kein Hinweis.
- [ ] AK-23: Angenommen bei Dokumenten oder Mails fehlen dem Modell Treffer, wenn die Antwort in der WebApp erscheint, dann sind die Kacheln vollständig wie vor diesem Feature, und der Hinweis nach AK-14 erscheint trotzdem.
- [ ] AK-24: Angenommen eine Bildersuche per Sprache, bei der dem Modell Treffer fehlen, wenn die Antwort gesprochen wird, dann kommt der Hinweis nach AK-15, weil es dort keine Kacheln gibt.

### Künftige Werkzeuge
- [ ] AK-25: Angenommen die Tests laufen, wenn alle in `alice-agent` angemeldeten eigenen Werkzeuge durchgegangen werden, dann ist für jedes entweder nachgewiesen, dass sein größtmögliches Ergebnis das Limit einhält und nur ganze Einträge fehlen, oder es steht mit Begründung in einer ausdrücklichen Ausnahmeliste. Auf der Liste stehen zum Start höchstens Kalender, Listen, Timer, Gedächtnis und HA-Steuerung.
- [ ] AK-26: Angenommen ein neues eigenes Werkzeug wird angemeldet, ohne Nachweis und ohne Eintrag in der Ausnahmeliste, wenn die Tests laufen, dann schlagen sie fehl und nennen das Werkzeug.
- [ ] AK-27: Angenommen die Projektregeln für Backend-Dienste (`.claude/rules/backend.md`), wenn sie gelesen werden, dann steht dort: Eigene Agent-Werkzeuge halten das Limit selbst ein, kürzen zuerst Nebensächliches, lassen nur ganze Einträge weg und nennen gezeigte und gefundene Anzahl.
- [ ] AK-28: Angenommen ein eigenes Werkzeug überschreitet das Limit trotzdem, wenn das Ergebnis an das Modell geht, dann greift weiter die Kürzung in `alice-agent` mit dem Hinweis ohne Zahlen, die Anfrage bricht nicht ab, und das Log nennt Werkzeug und Größe.

### Regression
- [ ] AK-29: Angenommen die bestehenden Tests von `alice-agent`, `alice-search-tools` und `alice-wiki-view`, wenn sie laufen, dann sind sie grün. Angepasst werden nur Tests, die das hier geänderte Verhalten prüfen.

### Live-Tests nach Deploy
- [ ] AK-30 (Live-Test nach Deploy): Angenommen die WebApp, wenn „Welche Notenblätter haben wir?“ gefragt wird, dann nennt Alice die gefundenen Notenblätter, und es erscheint kein Hinweis, sofern alle Treffer ins Limit passen.
- [ ] AK-31 (Live-Test nach Deploy): Angenommen eine stark verlinkte Wiki-Seite, wenn nach ihrem Inhalt gefragt wird, dann ist die Antwort richtig und ohne Hinweis.
- [ ] AK-32 (Live-Test nach Deploy): Angenommen die WebApp, wenn eine Liste von mehr Buchungen verlangt wird, als ins Limit passt, dann erscheint der Hinweis mit Zahlen.
- [ ] AK-33 (Live-Test nach Deploy): Angenommen der DMS-Testkatalog aus `alice-agent-eval`, wenn er läuft, dann liegen Inhalt und Quelle nicht unter den Zielen aus PROJ-151 (Inhalt ≥ 90 %, Quelle ≥ 80 %, 0 erfundene Antworten).

## Edge Cases
- EC-1: Ein Ergebnis ist genau so groß wie das Limit. Es wird nicht gekürzt.
- EC-2: Ein einzelner Eintrag ist allein größer als das Limit. Seine Texte werden gekürzt, er wird nicht weggelassen. Ein Ergebnis mit Treffern ist nie leer.
- EC-3: Die spätere Abfrage desselben Werkzeugs betrifft nur einen Teil (z. B. nur Januar). Der Hinweis entfällt nach AK-18, obwohl etwas fehlen kann. Das ist bewusst so entschieden.
- EC-4: Die spätere Abfrage liefert 0 Treffer oder einen Fehler. Der Hinweis bleibt.
- EC-5: Dasselbe Werkzeug liefert mehrmals unvollständige Ergebnisse. Es zählt das letzte, der Hinweis nennt dessen Zahlen.
- EC-6: Mehrere Aufrufe desselben Werkzeugs in einer Runde. Es gilt die Reihenfolge der Aufrufe.
- EC-7: Texte mit Umlauten, chinesischen Schriftzeichen oder Emojis. Gekürzt wird nie mitten in einem Zeichen, und gezählt wird wie beim Limit.
- EC-8: `alice-agent` ergänzt Treffer um Quellenmarken (PROJ-151). Das Ergebnis passt auch mit den Marken ins Limit.
- EC-9: Meldungen im Ergebnis (`index_backlog`, `wiki_backlog`, `more_available`, Teiltreffer) bleiben bei jeder Kürzung erhalten.
- EC-10: Die Antwort endet wegen Kontext-Überlauf. Es erscheint nur der Überlauf-Hinweis, wie bisher.

## Technische Anforderungen
- Kein neuer Container.
- Keine zusätzlichen Aufrufe des Modells.
- Wird `TOOL_RESULT_MAX_CHARS` geändert, halten auch die Werkzeuge den neuen Wert ein. Es darf keine zweite, davon abweichende Grenze geben.
- Testbar mit Wegwerf-Postgres und Wegwerf-Weaviate, Test-Wiki und gemocktem Modell.

## Offene Fragen
- Keine blockierenden. Nicht geklärt ist, welches Werkzeug den Hinweis bei „Welchen Wochentag haben wir heute?“ (2026-12-23, Sprache) ausgelöst hat. Die Protokollierung nach AK-28 macht einen solchen Fall künftig nachvollziehbar.

## Product Decisions
- Bei vielen Treffern bleiben alle Treffer erhalten, gekürzt werden die Ausschnitte. Übersichtsfragen brauchen die ganze Liste, Details kann Alice je Quelle nachladen. (2026-12-30)
- Gekürzte Ausschnitte gelten nicht als unvollständig. (2026-12-30)
- Alle eigenen Archiv- und Wiki-Werkzeuge werden angepasst, nicht nur die Dokumentsuche. Der falsche Hinweis trat auch bei Wiki und Wertpapieren auf. (2026-12-30)
- Die Regel gilt auch für künftige Werkzeuge und wird durch einen Test über alle angemeldeten eigenen Werkzeuge erzwungen. (2026-12-30)
- Home Assistant und andere MCP-Server bleiben bei der bisherigen Kürzung. Die Form ihrer Ergebnisse liegt nicht in unserer Hand. (2026-12-30)
- Der Hinweis bleibt fester Text vom System, jetzt mit Zahlen. Das Modell behauptete trotz Kürzung teils Vollständigkeit (PROJ-134). (2026-12-30)
- Der Hinweis entfällt, wenn dasselbe Werkzeug danach vollständig liefert. Das Risiko aus EC-3 wird in Kauf genommen, sonst blieben falsche Hinweise bestehen. (2026-12-30)
- Die Kacheln bleiben hier unverändert. Ihre Überarbeitung ist ein eigenes Feature (PROJ-184), weil sie getrennt testbar ist und eine andere Oberfläche betrifft. (2026-12-30)
