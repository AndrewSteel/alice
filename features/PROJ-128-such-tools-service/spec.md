# PROJ-128: Such-Tools als Service

**Erstellt:** 2026-12-01
**Phase:** 4.3

<!-- Der Status steht nur in features/INDEX.md. Diese Datei schreibt nur der Mensch (/write-spec, /refine). -->

## Abhängigkeiten
- Benötigt: PROJ-127 (RAG-Index aus der Quell-Markdown) — neue Collections für Dokumente, Mails, Bilder mit Kopf- und Volltext-Chunks, Seitenangabe, Metadaten zum Filtern
- Benötigt: PROJ-119 (Strukturierte Dokumentdaten) — Dokument-, Detail-Zeilen, Buchungen (mit Dubletten-Merker), Rechnungspositionen in PostgreSQL
- Benötigt: PROJ-115 (Quelle der Wahrheit + Register) — Quell-Markdown nach Quell-`id` lesen, Stufenzustände (Rückstand `rag`), `deleted`
- Benötigt: PROJ-123 / PROJ-124 (Mail-Import, Mail-Anhänge) — Mail-Markdown mit vollständigem Mailtext, Anhänge als Quellen mit `parents`
- Benötigt: PROJ-125 (Bilder in der Quelle der Wahrheit) — Bild-Markdown mit Beschreibung, Ort, Aufnahmezeit
- Benötigt: PROJ-126 (Vorschaubilder aus dem neuen ETL) — Vorschaubild (400×400 JPEG) je Quell-`id`
- Benötigt: PROJ-121 (Rollenmodell Haushalt) — Archivzugriff nur für `admin` und `haushalt`
- Ändert: `alice-chat-stream` — die Tool-Schleife ruft die neuen Tools statt der n8n-Workflows `alice-tool-search` und `alice-mail-tools`; Vision-Panel der WebApp
- Grundlage für: PROJ-132 (Wiki-Tool, folgt Quellenlinks über die Quell-`id`), PROJ-133 (Spike, Prototypen mit den produktiven Tools), PROJ-134 (Agent-Kern), PROJ-142 (Abschaltung der alten Workflows, Collections und des alten Thumbnailers)

## Überblick
PROJ-128 stellt dem Chat die Werkzeuge bereit, mit denen Alice im Archiv des Haushalts sucht und liest, als eigenen Dienst ohne n8n:

1. **Dokumentsuche** und **Mailsuche** über den neuen RAG-Index (Stichwort + Vektor, Filter, ein Treffer je Quelle mit Fundstellen und Seite)
2. **Bildsuche** über Inhalt, Ort und Aufnahmezeit
3. **Details** zu einer Quelle (Dokument, Mail, Bild) über ihre Quell-`id`, gelesen aus der Quell-Markdown und PostgreSQL, ohne IMAP
4. **Strukturierte Abfragen** auf PostgreSQL: Buchungen, Kontoauszüge, Rechnungen mit Positionen, Verträge, Wertpapierabrechnungen, Dokumentlisten und -zählungen, jeweils als Liste oder exakt berechnete Auswertung (Summe, Anzahl, Durchschnitt, gruppiert)
5. **Auslieferung der Vorschaubilder** nach Quell-`id` für die WebApp

Mit dem Deploy stellt der heutige Chat (`alice-chat-stream`) auf diese Tools um. Die n8n-Workflows `alice-tool-search` und `alice-mail-tools` werden nicht mehr aufgerufen, bleiben aber bis PROJ-142 importiert. Das Vision-Panel zeigt die neuen Treffer in unveränderter Optik über die Quell-`id`.

Getestet wird mit Wegwerf-Postgres/Redis/Weaviate (Schemas aus PROJ-119/127 mit Testdaten), temporärem Repo mit Test-Markdowns, Test-Vorschaubildern und einem gemockten LLM für die Chat-Anbindung.

## User Stories
- Als Haushaltsmitglied möchte ich Alice nach Dokumenten fragen und Treffer mit Seitenangabe bekommen, damit ich weiß, wo die Information steht.
- Als Haushaltsmitglied möchte ich exakte Zahlen hören („Was haben wir 2024 an Strom bezahlt?“, „Wie viele Rechnungen von Vodafone gab es letztes Jahr?“), berechnet aus den Daten und nicht geschätzt vom LLM.
- Als Haushaltsmitglied möchte ich nach Mails fragen und mir eine Mail vorlesen bzw. zeigen lassen, auch wenn der Mailserver gerade nicht erreichbar ist.
- Als Haushaltsmitglied möchte ich Fotos nach Inhalt, Ort und Zeit finden („Bilder aus Rimini im Sommer 2024“), wie bisher als Kachel-Raster.
- Als Haushaltsmitglied möchte ich zu einem Treffer Details abfragen und bei langen Dokumenten gezielt eine Seite lesen lassen.
- Als Haushaltsmitglied möchte ich keine Spam-Mails in den Ergebnissen, außer ich frage ausdrücklich danach.
- Als Haushaltsmitglied möchte ich, dass Alice sagt, wenn die Suche gerade nicht funktioniert oder der Index noch unvollständig ist, statt zu behaupten, es gäbe nichts.
- Als Gast möchte ich keine Inhalte aus Dokumenten, Mails oder Bildern erhalten (Datenschutz des Haushalts).

## Fachliches Modell

### Zugriff
- Alle Tools dieses Features (Suche, Details, strukturierte Abfragen, Vorschaubilder) stehen nur den Rollen `admin` und `haushalt` zur Verfügung (PROJ-121). Die Rolle wird bei jedem Aufruf frisch aus der Nutzertabelle gelesen, nicht aus dem JWT. Schlägt die Prüfung fehl (DB-Fehler, Nutzer inaktiv), wird der Zugriff verweigert.
- `guest`: Die Archiv-Tools werden dem LLM gar nicht angeboten. Ein direkter Aufruf liefert `access_denied` ohne Inhalte, wie heute. Vorschaubilder antworten mit „verboten“.
- Alle Postfächer und alle Dokumente sind für `admin`/`haushalt` gleich sichtbar; es gibt keine Filterung je Postfach oder Dokumenttyp.

### Kennungen
- Jeder Treffer und jedes Detail trägt die **Quell-`id`** (PROJ-115) und die Art (`document`, `email`, `image`). Weaviate-Kennungen werden nicht nach außen gegeben.
- Das Detail-Tool öffnet jede Quelle über ihre Quell-`id`. Dieselbe Kennung verwendet später das Wiki-Tool (PROJ-132) für Quellenlinks.

### Dokumentsuche
- Hybride Suche (Stichwort + Vektor) über die Dokument-Collection aus PROJ-127. Die Gewichtung ist konfigurierbar und kein Parameter für das LLM.
- **Ein Treffer je Quelle:** Chunks werden je Quelle zusammengefasst. Ein Treffer enthält Quell-`id`, Titel, Typ, `document_date`, Absender, Empfänger, Tags, Zusammenfassung, Merker „Klassifizierung unsicher“, bei Mail-Anhängen die Quell-`id` der Mail (`parents`) und bis zu 3 passende Textstellen (Anzahl konfigurierbar), jede mit Seite bzw. Folie bzw. Blatt, sofern vorhanden.
- **Filter:** Typ (`Invoice`, `BankStatement`, `SecuritySettlement`, `Contract`, `Document` oder alle), Zeitraum (`document_date`), Absender, Empfänger (Teilstring), Tags.
- **Sortierung:** Relevanz (Standard) oder Datum absteigend.
- `limit` zählt Quellen (1–100, Standard 5). Gibt es mehr passende Quellen, steht `more_available` im Ergebnis.
- **Ohne Suchbegriff** (nur Filter): Liste nach Datum absteigend und die **exakte Gesamtzahl** passender Quellen.
- Anhänge von Mails der Kategorie `spam` sind standardmäßig ausgeschlossen (siehe Mailsuche).

### Mailsuche
- Hybride Suche über die Mail-Collection. Ein Treffer je Mail mit Quell-`id`, Betreff (Titel), Absender (Name, Adresse), Empfänger, Datum, Kategorie, Zusammenfassung, Merker „hat Anhänge“ und bis zu 3 Textstellen.
- **Filter:** Zeitraum, Absender, Empfänger (Teilstring auf Name oder Adresse), Kategorie, „hat Anhänge“.
- **Spam:** Mails der Kategorie `spam` sind ausgeschlossen, außer der Kategorie-Filter enthält ausdrücklich `spam`. `promotion` und `social` sind normal enthalten. Mails ohne Kategorie (noch nicht kategorisiert) sind enthalten.
- Sortierung, `limit`, `more_available`, Gesamtzahl ohne Suchbegriff: wie bei der Dokumentsuche (Datum = Mail-Datum).

### Bildsuche
- Dieselben Suchen wie die alte Bildsuche: Inhalt über Beschreibung und „Text im Bild“ (Stichwort + Vektor), Ort als Teilstring auf Stadt, Ortsteil und Land (wird nicht übersetzt, gleicht nicht gegen die Beschreibung ab), Zeitraum über `taken`, Sortierung nach Relevanz oder Aufnahmezeit.
- Ohne Inhaltskriterium wird immer nach Aufnahmezeit absteigend sortiert, mit exakter Gesamtzahl.
- Ein Treffer je Bild mit Quell-`id`, Titel, Beschreibung (gekürzt), `taken`, Ort, Kamera.
- Ohne `limit` gilt die Standardanzahl aus den Nutzereinstellungen (System-Standard 5), wie heute. Obergrenze 100, `more_available` wie oben.
- Bilder ohne Aufnahmezeit oder Ort bleiben über den Inhalt auffindbar; bei Sortierung nach Zeit stehen sie am Ende.

### Details
- Eingabe: Quell-`id`, optional eine Seite oder ein Seitenbereich (z. B. 7 oder 7–9).
- **Kopf (immer):** Art, Titel, Metadaten aus dem Frontmatter, Zusammenfassung, Fundorte; zusätzlich
  - **Dokument:** die strukturierten Daten aus PostgreSQL (Detail-Zeile je Typ, z. B. Beträge, Vertragslaufzeit; bei Kontoauszügen Zeitraum, Salden und Anzahl Buchungen; bei Rechnungen die Positionen); bei Mail-Anhängen die Quell-`id` und der Betreff der Mail
  - **Mail:** Absender, Empfänger (An, Cc), Datum, Kategorie, Anhänge mit Dateiname, Typ und Quell-`id` (sofern PROJ-124 sie vergeben hat)
  - **Bild:** Aufnahmezeit, Ort, Kamera, GPS
  - die Liste der vorhandenen Seiten bzw. Folien bzw. Blätter
- **Text:** der Inhaltsteil der Quell-Markdown, bis zu einer konfigurierbaren Obergrenze (Standard 8.000 Zeichen). Mit Seitenangabe nur die angeforderten Seiten (ebenfalls bis zur Obergrenze). Wird gekürzt, sagt das Ergebnis es ausdrücklich und nennt die nicht gelieferten Seiten. Kürzungen geschehen an Absatz- bzw. Zeilengrenzen.
- Mails: vollständiger Mailtext aus der Mail-Markdown inklusive zitiertem Verlauf, ohne Verbindung zum Mailserver.
- Der Text wird so geliefert, wie er in der Markdown steht (inklusive Hand-Korrekturen).

### Strukturierte Abfragen (PostgreSQL)
Feste, parametrisierte Abfragen; das LLM schreibt keine SQL. Jede Abfrage liefert wahlweise eine **Liste** (mit Quell-`id` des zugehörigen Dokuments) oder eine **Auswertung**. Summen, Anzahlen und Durchschnitte berechnet die Datenbank exakt; Beträge werden je Währung getrennt ausgewiesen, nie über Währungen hinweg addiert.

| Datenart | Filter (mindestens) | Auswertung gruppierbar nach |
|---|---|---|
| Buchungen | Zeitraum (Buchungsdatum), Richtung (Eingang/Ausgang), Gegenpartei (Teilstring), Verwendungszweck (Teilstring), Betragsspanne, Konto (IBAN oder Bank) | Monat, Jahr, Gegenpartei |
| Kontoauszüge | Zeitraum, Konto (IBAN oder Bank) | Monat, Jahr, Konto |
| Rechnungen (mit Positionen) | Zeitraum (Rechnungsdatum), Absender, Betragsspanne, Text der Position (Teilstring) | Monat, Jahr, Absender |
| Verträge | Vertragsart, Vertragspartner, „läuft zu Datum X“ (Standard heute), Zeitraum Beginn/Ende | Vertragsart, Vertragspartner |
| Wertpapierabrechnungen | Zeitraum, Wertpapier (Name oder ISIN), Art (Kauf/Verkauf/…), Depot | Monat, Jahr, Wertpapier |
| Dokumente allgemein | Typ, Zeitraum (`document_date`), Absender, Empfänger, Tags | Typ, Monat, Jahr, Absender |

- **Dubletten:** Buchungen mit Dubletten-Merker (PROJ-119) sind standardmäßig ausgeschlossen, sodass jede Buchung genau einmal zählt; per Parameter einschließbar.
- **Verträge, Auswertung „monatliche Kosten“:** nur Verträge mit angegebenem Monats- bzw. Jahresbetrag fließen ein; die Anzahl der Verträge ohne Betrag wird mitgeliefert. Monats- und Jahresbeträge werden getrennt summiert, nicht ineinander umgerechnet.
- Listen haben `limit` (1–100, Standard 20) und `more_available`; Auswertungen sind immer vollständig.
- Gelöschte Quellen sind nicht enthalten (PROJ-119 entfernt sie).
- Spam-Anhänge: Dokumente, deren einzige Eltern Mails der Kategorie `spam` sind, sind standardmäßig ausgeschlossen.

### Hinweis auf Rückstand des Index
- Haben Quellen der gesuchten Art noch eine fällige Stufe `rag` (`pending`, `running`, `failed`), meldet jedes Suchergebnis dieser Art den Rückstand mit Anzahl („Index unvollständig, N Quellen ausstehend“). Ohne Rückstand fehlt der Hinweis.
- Strukturierte Abfragen melden analog einen Rückstand der Stufe `database`.
- Die Tool-Beschreibung weist das LLM an, bei Rückstand und leerem oder kleinem Ergebnis den Rückstand zu erwähnen.

### Fehler
- **Weaviate, PostgreSQL oder das Repo nicht erreichbar bzw. Zeitüberschreitung:** Das Tool liefert einen eindeutigen Fehler (z. B. `search_unavailable` mit verständlicher Meldung), nie eine leere Trefferliste. Die Tool-Beschreibung weist das LLM an, dem Nutzer zu sagen, dass die Suche gerade nicht verfügbar ist.
- **Nur PostgreSQL ausgefallen:** Suche und Details liefern trotzdem, ohne strukturierte Daten, mit Hinweis im Ergebnis. Strukturierte Abfragen liefern den Fehler.
- **Unbekannte oder gelöschte Quell-`id`** (z. B. eine alte Weaviate-UUID aus einem älteren Gespräch): eindeutiger Fehler „nicht gefunden“ bzw. „gelöscht“, keine Inhalte.
- **Quell-Markdown gesperrt** (ungültiges YAML, PROJ-115): Details liefern den Stand aus Register und Index, mit Hinweis.
- **Ungültige Parameter** (Datum nicht parsebar, `limit` außerhalb 1–100, unbekannter Typ): verständlicher Fehler, der Parameter und Wert nennt, damit das LLM korrigieren kann. `limit` außerhalb der Spanne wird nicht still verändert.
- Kein Tool schreibt in die Quell-Markdown, in den Index oder in die strukturierten Daten.

### Anbindung an den Chat
- `alice-chat-stream` bietet dem LLM die neuen Tools an und ruft sie direkt beim neuen Dienst auf. Aufrufe von `alice-tool-search` und `alice-mail-tools` entfallen; deren Konfiguration wird aus dem Chat-Dienst entfernt.
- Die übrigen Tools (`home_assistant`, `remember`, `recall`, Kalender, Listen, Timer) bleiben unverändert.
- Die Tool-Beschreibungen übernehmen die bewährten Regeln der heutigen Beschreibungen: Suchbegriffe des Nutzers unverändert übernehmen, ohne Inhaltskriterium leer lassen, Rückfrage vor `limit` = 100, `more_available` in der Antwort erwähnen, `recency` bei rein zeitlichen Anfragen. Für Fragen nach Beträgen, Summen und Anzahlen verweisen sie auf die strukturierten Abfragen.
- Die Tool-Ergebnisse werden wie bisher kompakt in der Gesprächshistorie gespeichert.
- Alices Antworten folgen weiter der Spracheinstellung des Nutzers; Tool-Ergebnisse sind Daten und werden nicht übersetzt.

### WebApp: Vision-Panel und Vorschaubilder
- Treffer der Dokument-, Mail- und Bildsuche erscheinen wie heute im Vision-Panel (Karten-Raster, Umdrehen, Zusammenfassung). Optik und Bedienung bleiben unverändert; die Karten nutzen die Quell-`id`.
- Neu: Ein Dokumenttreffer mit Seitenangabe zeigt auf der Karte die Seite der besten Fundstelle (z. B. „S. 7“, Text über i18n).
- **Vorschaubild-Auslieferung nach Quell-`id`:** nur mit gültiger Anmeldung und Rolle `admin`/`haushalt`. Fehlt das Vorschaubild (noch nicht erzeugt oder `failed_permanent`), wird ein neutraler Platzhalter angezeigt; die Oberfläche bricht nicht.
- **Alte Gespräche:** Treffer mit alten Weaviate-UUIDs zeigen weiter die alten Vorschaubilder über die bestehende Route, solange der alte Thumbnailer läuft (bis PROJ-142); danach den Platzhalter.

## Außerhalb des Umfangs
- „Original öffnen“ bzw. Herunterladen von PDF, Foto oder `.eml` aus der WebApp (eigenes Feature bei Bedarf)
- Wiki-Suche und Wiki-Lesen (PROJ-132); kombinierte Suche über Wiki und RAG (Agent, PROJ-134)
- Kombinierte Suche über Dokumente und Mails in einem Tool
- Neuer Agent, mehrschrittige Planung, Anzeige von Agent-Schritten (PROJ-133–135)
- Text-to-SQL bzw. freie SQL durch das LLM
- Reranking mit eigenem Modell, Query-Expansion durch das LLM
- Änderungen am Index, an den Collections oder an den strukturierten Daten (PROJ-119/127)
- Abschalten oder Löschen der Workflows `alice-tool-search` und `alice-mail-tools`, der alten Collections, des Containers `alice-dms-thumbnailer`, seiner nginx-Route und der alten Vorschaubild-Ablage (PROJ-142)
- Live-Abruf von Mails per IMAP; schreibende Mail-Aktionen
- Umschalter alt/neu je Tool; Warten auf vollständigen Index vor dem Deploy
- Suche in `audio` und `video`
- Neugestaltung des Vision-Panels

## Akzeptanzkriterien

### Zugriff
- [ ] AK-1: Angenommen ein Nutzer mit Rolle `guest`, wenn der Chat die Tool-Liste für das LLM zusammenstellt, dann enthält sie keines der Archiv-Tools (Suche, Details, strukturierte Abfragen).
- [ ] AK-2: Angenommen ein Nutzer mit Rolle `guest`, wenn ein Archiv-Tool direkt aufgerufen wird, dann ist das Ergebnis `access_denied` ohne Inhalte.
- [ ] AK-3: Angenommen ein Nutzer, dessen JWT `haushalt` sagt, der in der Nutzertabelle aber `guest` ist, wenn er sucht, dann wird der Zugriff verweigert.
- [ ] AK-4: Angenommen die Rollenabfrage schlägt fehl (DB nicht erreichbar), wenn ein Archiv-Tool aufgerufen wird, dann wird der Zugriff verweigert.
- [ ] AK-5: Angenommen ein vorhandenes Vorschaubild, wenn es ohne Anmeldung bzw. als `guest` abgerufen wird, dann antwortet die Auslieferung mit „nicht angemeldet“ bzw. „verboten“, und als `haushalt` liefert sie das JPEG.

### Dokumentsuche
- [ ] AK-6: Angenommen ein Testdokument, dessen Begriff „Kündigungsfrist“ nur auf Seite 7 steht, wenn nach „Kündigungsfrist“ gesucht wird, dann enthält der Treffer die Quell-`id`, Titel, Typ, Datum, Zusammenfassung und eine Textstelle mit Seite 7.
- [ ] AK-7: Angenommen ein Dokument mit 10 passenden Chunks, wenn gesucht wird, dann erscheint es genau einmal mit höchstens 3 Textstellen (Standard).
- [ ] AK-8: Angenommen 12 passende Dokumente und `limit` = 5, wenn gesucht wird, dann enthält das Ergebnis 5 Quellen und `more_available` = true.
- [ ] AK-9: Angenommen 7 Rechnungen eines Absenders im Jahr 2024 und weitere Dokumente, wenn ohne Suchbegriff mit Typ `Invoice`, Absender und Zeitraum 2024 gesucht wird, dann ist die Liste nach Datum absteigend sortiert und die Gesamtzahl exakt 7.
- [ ] AK-10: Angenommen Dokumente unterschiedlicher Typen, Absender, Empfänger und Tags, wenn jeweils nach einem dieser Filter gesucht wird, dann enthalten die Treffer nur passende Dokumente.
- [ ] AK-11: Angenommen `sort_mode` = Datum, wenn gesucht wird, dann sind die Treffer nach `document_date` absteigend sortiert; Dokumente ohne Datum stehen am Ende.
- [ ] AK-12: Angenommen ein Mail-Anhang (Dokument mit `parents`), wenn er gefunden wird, dann trägt der Treffer die Quell-`id` der Mail.
- [ ] AK-13: Angenommen eine gelöschte Quelle, deren Chunks noch im Test-Index stehen, wenn gesucht wird, dann taucht sie nicht in den Treffern auf.

### Mailsuche
- [ ] AK-14: Angenommen Testmails, wenn nach einem Begriff aus dem Mailtext gesucht wird, dann enthält der Treffer Quell-`id`, Betreff, Absender (Name, Adresse), Empfänger, Datum, Kategorie, Zusammenfassung, „hat Anhänge“ und Textstellen; jede Mail erscheint höchstens einmal.
- [ ] AK-15: Angenommen eine passende Mail der Kategorie `spam` und eine der Kategorie `promotion`, wenn ohne Kategorie-Filter gesucht wird, dann erscheint nur die `promotion`-Mail; mit Kategorie-Filter `spam` erscheint die Spam-Mail.
- [ ] AK-16: Angenommen eine Spam-Mail mit PDF-Anhang, wenn in der Dokumentsuche bzw. in einer strukturierten Abfrage ohne ausdrücklichen Einschluss gesucht wird, dann erscheint der Anhang nicht.
- [ ] AK-17: Angenommen Mails mit und ohne Anhänge sowie verschiedenen Absendern, Empfängern und Daten, wenn nach Zeitraum, Absender, Empfänger, Kategorie oder „hat Anhänge“ gefiltert wird, dann enthält das Ergebnis nur passende Mails.
- [ ] AK-18: Angenommen eine Mail ohne Kategorie (noch nicht kategorisiert), wenn ohne Kategorie-Filter gesucht wird, dann ist sie enthalten.

### Bildsuche
- [ ] AK-19: Angenommen Testbilder mit Ort Rimini (Stadt) bzw. einem Ortsteil „Rimini …“ und andere Orte, wenn mit Ort „Rimini“ gesucht wird, dann erscheinen genau die Bilder, bei denen Stadt, Ortsteil oder Land „Rimini“ enthält.
- [ ] AK-20: Angenommen Bilder mit Beschreibung „Sonnenuntergang am Strand“, wenn nach „Sonnenuntergang“ gesucht wird, dann sind sie unter den Treffern; Bilder ohne Ort oder Aufnahmezeit sind über den Inhalt auffindbar.
- [ ] AK-21: Angenommen Ort und Zeitraum Sommer 2024 ohne Inhaltskriterium, wenn gesucht wird, dann sind die Treffer nach Aufnahmezeit absteigend sortiert, und die Gesamtzahl ist exakt.
- [ ] AK-22: Angenommen ein Nutzer mit eingestellter Standardanzahl 8 für Bilder, wenn ohne `limit` gesucht wird, dann enthält das Ergebnis höchstens 8 Bilder; ohne Einstellung höchstens 5.
- [ ] AK-23: Angenommen ein Bild mit Text nur im Abschnitt „Text im Bild“, wenn nach diesem Text gesucht wird, dann wird das Bild gefunden.

### Details
- [ ] AK-24: Angenommen eine Rechnung mit Positionen, wenn Details über die Quell-`id` abgefragt werden, dann enthält das Ergebnis Kopf (Metadaten, Zusammenfassung, Fundorte), die strukturierten Rechnungsdaten mit Positionen aus PostgreSQL, die Seitenliste und den Text.
- [ ] AK-25: Angenommen ein Dokument mit 120.000 Zeichen und 40 Seiten, wenn Details ohne Seitenangabe abgefragt werden, dann enthält der Text höchstens die konfigurierte Obergrenze (Standard 8.000 Zeichen), endet an einer Absatz- oder Zeilengrenze, und das Ergebnis meldet die Kürzung und die nicht gelieferten Seiten.
- [ ] AK-26: Angenommen dasselbe Dokument, wenn Details mit Seitenbereich 7–9 abgefragt werden, dann enthält der Text genau die Seiten 7 bis 9 (bis zur Obergrenze) und den Kopf.
- [ ] AK-27: Angenommen eine Mail mit zwei Anhängen, wenn Details abgefragt werden, dann enthält das Ergebnis den vollständigen Mailtext aus der Mail-Markdown (bis zur Obergrenze, inklusive Zitat), Absender, Empfänger, Datum, Kategorie und beide Anhänge mit Dateiname, Typ und Quell-`id`; es wird keine Verbindung zu einem Mailserver aufgebaut.
- [ ] AK-28: Angenommen ein Mail-Anhang, wenn Details abgefragt werden, dann enthält das Ergebnis Quell-`id` und Betreff der Mail.
- [ ] AK-29: Angenommen ein Bild, wenn Details abgefragt werden, dann enthält das Ergebnis Titel, Beschreibung, „Text im Bild“, Aufnahmezeit, Ort, Kamera und GPS.
- [ ] AK-30: Angenommen eine Hand-Korrektur im Inhaltsteil einer Quell-Markdown, wenn Details abgefragt werden, dann enthält der Text die korrigierte Fassung.
- [ ] AK-31: Angenommen eine unbekannte Kennung (z. B. eine alte Weaviate-UUID) bzw. eine gelöschte Quelle, wenn Details abgefragt werden, dann ist das Ergebnis der Fehler „nicht gefunden“ bzw. „gelöscht“ ohne Inhalte.

### Strukturierte Abfragen
- [ ] AK-32: Angenommen Buchungen aus zwei Auszügen desselben Kontos, darunter eine als mögliche Dublette markierte, wenn die Summe der Ausgänge an eine Gegenpartei im Jahr 2024 abgefragt wird, dann zählt jede Buchung genau einmal, und die Summe stimmt exakt (Dezimal, nicht gerundet); mit Parameter „Dubletten einschließen“ ist die Dublette enthalten.
- [ ] AK-33: Angenommen Buchungen über mehrere Monate, wenn eine Auswertung gruppiert nach Monat abgefragt wird, dann liefert jede Gruppe Summe, Anzahl und Durchschnitt, die mit den Testdaten exakt übereinstimmen.
- [ ] AK-34: Angenommen Buchungen in EUR und USD, wenn eine Summe abgefragt wird, dann werden die Summen je Währung getrennt ausgewiesen.
- [ ] AK-35: Angenommen Buchungen mit Ein- und Ausgängen, wenn nach Richtung, Gegenpartei (Teilstring), Verwendungszweck (Teilstring), Betragsspanne oder Konto gefiltert wird, dann enthält die Liste nur passende Buchungen, jeweils mit Quell-`id` des Auszugs.
- [ ] AK-36: Angenommen Kontoauszüge zweier Konten, wenn Auszüge eines Kontos für einen Zeitraum abgefragt werden, dann enthält das Ergebnis Zeitraum, Anfangs- und Endsaldo je Auszug.
- [ ] AK-37: Angenommen Rechnungen mit Positionen, wenn Rechnungen mit einer Position, die „Druckerpatronen“ enthält, abgefragt werden, dann enthält die Liste genau diese Rechnungen mit Betrag und Quell-`id`.
- [ ] AK-38: Angenommen Verträge, davon einer mit Ende in der Vergangenheit und einer ohne Monatsbetrag, wenn die monatlichen Kosten der heute laufenden Verträge abgefragt werden, dann ist der abgelaufene nicht enthalten, die Summe exakt, und die Anzahl der Verträge ohne Betrag wird mitgeliefert.
- [ ] AK-39: Angenommen Wertpapierabrechnungen, wenn Käufe eines Wertpapiers (ISIN) in einem Zeitraum abgefragt werden, dann enthält das Ergebnis nur diese mit Menge, Kurs und Betrag.
- [ ] AK-40: Angenommen Dokumente verschiedener Typen und Absender, wenn die Anzahl der Rechnungen eines Absenders 2024 abgefragt wird, dann ist sie exakt.
- [ ] AK-41: Angenommen eine Liste mit mehr Einträgen als `limit`, wenn sie abgefragt wird, dann enthält sie `limit` Einträge und `more_available` = true; eine Auswertung derselben Daten berücksichtigt alle Einträge.

### Rückstand und Fehler
- [ ] AK-42: Angenommen 3 Dokumente mit Stufe `rag` auf `pending`, wenn Dokumente gesucht werden, dann meldet das Ergebnis den Rückstand mit Anzahl 3; ohne fällige `rag`-Quellen fehlt der Hinweis. Analog für Mails und Bilder.
- [ ] AK-43: Angenommen Dokumente mit Stufe `database` auf `pending`, wenn eine strukturierte Abfrage läuft, dann meldet das Ergebnis den Rückstand mit Anzahl.
- [ ] AK-44: Angenommen Weaviate ist nicht erreichbar bzw. antwortet nicht innerhalb der Zeitgrenze, wenn gesucht wird, dann liefert das Tool einen eindeutigen Fehler (nicht verfügbar) und keine leere Trefferliste.
- [ ] AK-45: Angenommen PostgreSQL ist nicht erreichbar (Rollenprüfung erfolgreich gemockt bzw. aus anderer Quelle), wenn Details zu einer Rechnung abgefragt werden, dann enthält das Ergebnis Kopf und Text ohne strukturierte Daten mit Hinweis; eine strukturierte Abfrage liefert einen eindeutigen Fehler.
- [ ] AK-46: Angenommen ungültige Parameter (Datum „31.13.2024“, `limit` = 500, unbekannter Typ), wenn ein Tool aufgerufen wird, dann ist das Ergebnis ein Fehler, der Parameter und Wert nennt.
- [ ] AK-47: Angenommen eine gesperrte Quell-Markdown (ungültiges YAML), wenn Details abgefragt werden, dann liefert das Ergebnis den Stand aus Register und Index mit Hinweis, ohne Fehlerabbruch.
- [ ] AK-48: Angenommen beliebige Tool-Aufrufe in einem Testlauf, wenn man danach Repo, Index und Datenbank prüft, dann hat sich nichts verändert (keine Commits, keine geänderten Objekte oder Zeilen).

### Chat-Anbindung
- [ ] AK-49: Angenommen ein gemocktes LLM, das die Dokumentsuche, die Mailsuche, die Bildsuche, die Details und eine strukturierte Abfrage aufruft, wenn ein Nutzer `haushalt` chattet, dann ruft `alice-chat-stream` den neuen Dienst auf und keinen n8n-Webhook; das Tool-Ergebnis erreicht das LLM.
- [ ] AK-50: Angenommen der Chat-Dienst nach dem Feature, wenn man seine Konfiguration und seinen Code prüft, dann gibt es keine Aufrufe und keine Konfiguration für `alice-tool-search` und `alice-mail-tools` mehr; die Workflow-Dateien unter `workflows/` sind unverändert.
- [ ] AK-51: Angenommen das gemockte LLM ruft `home_assistant`, `remember` und `recall` auf, wenn gechattet wird, dann verhalten sie sich unverändert (bestehende Tests grün).
- [ ] AK-52: Angenommen eine Dokument- oder Bildsuche im Chat, wenn das Ergebnis eintrifft, dann sendet der Chat ein `vision_results`-Ereignis mit Quell-`id`, Art, Titel, Zusammenfassung und Metadaten je Treffer (bei Dokumenten mit Seite der besten Fundstelle).
- [ ] AK-53: Angenommen ein Tool-Ergebnis, wenn das Gespräch gespeichert wird, dann steht eine kompakte Fassung des Ergebnisses in der Gesprächshistorie wie bisher.

### WebApp
- [ ] AK-54: Angenommen ein `vision_results`-Ereignis mit neuen Treffern, wenn die WebApp es anzeigt, dann erscheinen die Karten im Vision-Panel wie bisher, mit Vorschaubild über die Quell-`id`.
- [ ] AK-55: Angenommen ein Dokumenttreffer mit Seite 7, wenn die Karte angezeigt wird, dann zeigt sie die Seitenangabe; der Text kommt aus der i18n-Schicht (Deutsch und Englisch).
- [ ] AK-56: Angenommen ein Treffer ohne Vorschaubild, wenn die Karte angezeigt wird, dann erscheint ein neutraler Platzhalter, und es gibt keinen Fehler in der Oberfläche.
- [ ] AK-57: Angenommen ein altes Gespräch mit Treffern, die Weaviate-UUIDs tragen, wenn es geöffnet wird, dann laden die Vorschaubilder weiter über die bestehende alte Route.

### Leistung
- [ ] AK-58: Angenommen ein Testindex mit mindestens 5.000 Chunks und eine konfigurierte Zeitgrenze, wenn 100 Suchen nacheinander laufen, dann liegt das 95. Perzentil unter 1,5 s je Suche, und Aufrufe, die die Zeitgrenze überschreiten, enden mit dem Fehler „nicht verfügbar“.
- [ ] AK-59 (Live-Test nach Deploy): Mit dem produktiven Index liegt das 95. Perzentil bei Suchen ≤ 1,5 s, bei strukturierten Abfragen und Details ≤ 1 s und bei der Vorschaubild-Auslieferung ≤ 200 ms (gemessen ohne LLM).
- [ ] AK-60 (Live-Test nach Deploy): Im Chat beantwortet Alice je eine Frage zu einem Dokumentdetail (mit Seite), zu einer Mail, zu Bildern eines Orts und zu einer Summe über Buchungen eines Jahres korrekt; die Summe stimmt mit einer Kontrollabfrage überein.
- [ ] AK-61 (Live-Test nach Deploy): Die Karten im Vision-Panel zeigen die neuen Vorschaubilder; alte Gespräche zeigen weiter ihre alten Vorschaubilder.

## Edge Cases
- EC-1: Suchbegriff leer, keine Filter → Liste nach Datum absteigend mit Gesamtzahl (AK-9, AK-21).
- EC-2: Quelle hat nur einen Kopf-Chunk (kein Text) → Treffer ohne Textstellen, Details ohne Text und ohne Seitenliste.
- EC-3: Treffer nur im Kopf-Chunk (Zusammenfassung) → Treffer ohne Seitenangabe; die Textstelle ist die Zusammenfassung.
- EC-4: Quelle ohne Seitenmarken → keine Seitenangabe; Seitenparameter im Detail-Tool liefert einen verständlichen Fehler („Quelle hat keine Seiten“).
- EC-5: Angeforderte Seite existiert nicht (Seite 50 bei 40 Seiten) → Fehler mit Nennung der vorhandenen Seiten.
- EC-6: Dokument mit `classify` = `failed_permanent` → in der Suche über Volltext auffindbar, Typ-Metadaten leer; keine strukturierten Daten.
- EC-7: Quelle steht noch im Index, ist im Register aber schon `deleted` → nicht in Treffern, Details „gelöscht“ (AK-13, AK-31).
- EC-8: Mail-Anhang mit mehreren Eltern-Mails, eine davon Spam → nicht ausgeschlossen (nur ausgeschlossen, wenn alle Eltern Spam sind).
- EC-9: Ort-Suche mit Schreibweise in anderer Sprache („Rom“ vs. „Roma“) → Teilstring-Treffer wie heute, keine Übersetzung.
- EC-10: Auswertung ohne passende Daten → Summe 0 bzw. leere Gruppen mit Anzahl 0, kein Fehler; Rückstands-Hinweis falls vorhanden.
- EC-11: Nutzer wechselt während eines Gesprächs von `haushalt` auf `guest` → ab dem nächsten Tool-Aufruf `access_denied`.
- EC-12: Weaviate erreichbar, Repo (NAS) nicht → Suche funktioniert, Details liefern einen eindeutigen Fehler bzw. den Stand aus Index und DB mit Hinweis.
- EC-13: Sehr viele Treffer gleicher Quelle bei hohem `limit` → weiterhin ein Treffer je Quelle (AK-7).

## Technische Anforderungen
- Eigener Dienst ohne n8n, nur im Docker-Netz erreichbar; die Vorschaubild-Auslieferung erhält eine nginx-Route mit JWT-Prüfung. Ob ein neuer Container entsteht oder ein bestehender Dienst erweitert wird, entscheidet `design.md`.
- Nur lesender Zugriff auf Repo, Register, Index und strukturierte Daten; keine LLM-Aufrufe im Dienst.
- Antwortzeiten (ohne LLM, 95. Perzentil): Suche ≤ 1,5 s, strukturierte Abfrage und Details ≤ 1 s, Vorschaubild ≤ 200 ms.
- Konfigurierbar: Gewichtung der hybriden Suche, Textstellen je Treffer (Standard 3), Text-Obergrenze im Detail-Tool (Standard 8.000 Zeichen), Standard-`limit` je Tool, Zeitgrenzen je Backend, Collection-Namen. Neue Variablen nur als Platzhalter in der `.env.example` des Dienstes.
- Ändern sich Tool-Namen, werden die Rollenvorlagen (`tools_allowed`) und die Seeds konsistent angepasst.
- Testbar in der Factory: Wegwerf-Weaviate mit den Schemas aus PROJ-127 (Textvektorisierer oder dessen Fake), Wegwerf-Postgres mit dem Schema aus PROJ-119 und Testdaten, temporäres Repo, Test-Vorschaubilder, gemocktes LLM für `alice-chat-stream`.
- Deploy ohne Warten auf den vollständigen RAG-Bestand.

## Offene Fragen
- [ ] _Keine blockierenden Fragen._

## Product Decisions
- **PostgreSQL-Abfragen gehören zu PROJ-128:** Exakte Zahlen (Summen, Anzahlen) sind genau die Fragen, an denen der heutige Agent scheitert; ein Such-Tool ohne sie wäre unvollständig, und der Agent (PROJ-133/134) findet alle Archiv-Tools an einer Stelle (2026-12-01)
- **Wiki bleibt außen vor, Reihenfolge PROJ-127 → PROJ-128 bleibt:** Das Wiki-Tool (PROJ-132) ist ein zusätzliches Tool und baut auf PROJ-128 auf (Quellenlinks über die Quell-`id`), nicht umgekehrt; deshalb tragen alle Treffer die Quell-`id`, und Details öffnen jede Quelle über sie. Kombination von Wiki und RAG macht der Agent (2026-12-01)
- **Chat stellt mit dem Deploy um:** Die neuen Tools werden bis zum Agenten-Umbau im Alltag erprobt, und der DMS-Testkatalog in PROJ-133 misst produktive Tools. Alte Workflows bleiben importiert bis PROJ-142 (2026-12-01)
- **Details ohne IMAP, aus der Quell-Markdown:** Seit PROJ-123 liegt jede Mail vollständig als Markdown vor; keine Zugangsdaten, keine Abhängigkeit vom Mailserver (2026-12-01)
- **Details als Kopf plus Text mit Obergrenze und Seitenauswahl:** Lange Dokumente würden das Kontextfenster des lokalen LLMs sprengen; Seitenauswahl passt zu den Seitenangaben der Suchtreffer (2026-12-01)
- **Feste, parametrisierte Abfragen statt Text-to-SQL:** sicher, testbar, Summen exakt in der Datenbank; ein lokales 14B-Modell schreibt keine zuverlässige SQL (2026-12-01)
- **Ein Treffer je Quelle mit bis zu 3 Fundstellen; Dokument- und Mailsuche getrennt:** `limit` bleibt berechenbar, das LLM sieht keine Wiederholungen; Mail-Anhänge sind Dokumente mit Verweis auf die Mail, eine kombinierte Suche bringt keinen Mehrwert (2026-12-01)
- **WebApp minimal umgestellt, kein „Original öffnen“:** gleiche Optik, nur Quell-`id`, Platzhalter und Seitenangabe; Auslieferung von NAS-Originalen hat eigene Sicherheitsfragen und wäre ein eigenes Feature (2026-12-01)
- **Kein Warten auf den vollständigen Index, aber Rückstands-Hinweis:** Unvollständige Treffer sind derzeit unschädlich; der Hinweis verhindert, dass Alice „nichts gefunden“ behauptet, wo der Index noch fehlt. Kein Umschalter alt/neu (2026-12-01)
- **Antwortzeit-Ziele und eindeutige Fehler statt leerer Listen:** Der Chat wird auch per Sprache genutzt; ein Ausfall darf nie wie ein leeres Ergebnis aussehen (2026-12-01)
- **Spam standardmäßig ausgeschlossen (auch Spam-Anhänge):** Spam ist für Antworten fast nie gewollt; mit ausdrücklichem Kategorie-Filter bleibt er auffindbar. Übergeben von PROJ-127 (2026-12-01)
- **Rechte wie heute:** Rolle frisch aus der DB, `guest` sieht die Tools nicht, Standardanzahl der Bildsuche aus den Nutzereinstellungen (2026-12-01)
