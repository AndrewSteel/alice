# PROJ-174: Finanz-API als Service

**Erstellt:** 2026-12-27
**Phase:** 4.5

<!-- Der Status steht nur in features/INDEX.md. Diese Datei schreibt nur der Mensch (/write-spec, /refine). -->

## Abhängigkeiten
- Benötigt: PROJ-173 (Finanzdaten im ETL): Depots, Wertpapiere, Transaktionen, Gebühren, Steuern
- Benötigt: PROJ-178 (Kurs-Service): aktuelle Kurse und Schlusskurse zum Jahresende
- Benötigt: PROJ-121 (Rollenmodell): `admin` und `haushalt` sehen alles, `guest` nichts
- Wird benötigt von: PROJ-175 (Finanz-Seite in der WebApp), PROJ-179 (Zugänge nachtragen)

## Ausgangslage
Der n8n-Workflow `FinanceWebAppAPI` liefert der alten Finanz-App Depots, Wertpapiere, Bestände und Transaktionen aus der alten Datenbank `db-finance`. Dieses Feature baut die Abfragen als Dienst auf den Finanzdaten aus PROJ-173 neu und behebt dabei folgende Mängel:
- Es gibt keine Anmeldung.
- Kaufgebühren fehlen im Einstandswert, Steuern werden gar nicht berücksichtigt.
- Fehlt zu einem Verkauf der Kauf, gilt der gesamte Erlös als Gewinn.
- Es gibt keine Depotsummen und keine Jahreswerte.
- Ohne Kurs schlägt die Zusammenfassung eines Wertpapiers ganz fehl.

Der alte Workflow bleibt unverändert und läuft parallel, bis PROJ-175 die alte App ersetzt.

## User Stories
- Als Haushaltsmitglied möchte ich alle Depots des Haushalts mit Wert, Einstand und Ergebnis auf einen Blick sehen.
- Als Haushaltsmitglied möchte ich zu jedem Wertpapier Bestand, Einstandswert, Buchgewinn, realisierten Gewinn, Ausschüttungen, Gebühren und Steuern sehen, damit ich weiß, was es gebracht hat.
- Als Haushaltsmitglied möchte ich diese Werte auch je Kalenderjahr sehen, einschließlich des Depotwerts zum Jahresende.
- Als Haushaltsmitglied möchte ich alle Transaktionen eines Wertpapiers mit Gebühren, Steuern und Quelldokument sehen, auch stornierte und doppelte, damit ich nachvollziehen kann, was zählt.
- Als Haushaltsmitglied möchte ich erkennen, wenn Werte unvollständig oder Kurse veraltet sind, damit ich falschen Summen nicht vertraue.
- Als Betreiber möchte ich, dass Finanzdaten nur nach Anmeldung abrufbar sind.

## Außerhalb des Umfangs
- Finanz-Seite in der WebApp und Abschalten der alten App (PROJ-175)
- Zugänge oder andere Transaktionen nachtragen, ändern oder löschen (PROJ-179); die API ist rein lesend
- Rechte pro Depot, Verknüpfung des Depotinhabers mit Alice-Nutzern
- Prozentuale Rendite je Jahr, Verlaufsdiagramme, Export, Filter nach Zeitraum
- Nachbilden der Steuerbescheinigung (Verlusttöpfe, Freistellungsauftrag, Teilfreistellung)
- Umrechnung fremder Währungen, Aktiensplits, Übertrag des Einstands zwischen Depots
- Kontostände und andere Geldanlagen
- Abfragen durch den Agenten oder per Sprache
- Änderungen an ETL und Finanzdaten; Korrektur der offenen `amount_mismatch`

## Rechenregeln

**Welche Transaktionen zählen:** nur aktive, also keine Dubletten, stornierten Transaktionen und Stornos. Alle Beträge sind EUR.

**Bestand und Einstand (FIFO):** je Depot und Wertpapier getrennt, geordnet nach Handelstag. Am selben Tag kommen Zugänge vor Verkäufen, sonst gilt die Reihenfolge der Erfassung.

| Aktion | Wirkung |
|---|---|
| `buy`, `reinvest` | Zugang mit Einstand = Bruttobetrag + Gebühren |
| `sell` | Abgang der ältesten Zugänge |
| `dividend` | nur Ausschüttung |
| `advance_lump_sum` | nur ihre Steuern und Gebühren zählen; keine Wirkung auf Bestand, Einstand und Ausschüttungen |

**Werte:**

| Wert | Berechnung |
|---|---|
| Einstandswert | Einstand der noch vorhandenen Stücke |
| Aktueller Wert | Bestand × aktueller Kurs |
| Buchgewinn | aktueller Wert − Einstandswert; in Prozent bezogen auf den Einstandswert |
| Realisierter Gewinn | je Verkauf: Bruttobetrag − Gebühren − Einstand der verkauften Stücke |
| Ausschüttungen | Summe der Bruttobeträge |
| Gebühren | Summe aller Gebühren, nur zur Information. Gebühren von Käufen, Wiederanlagen und Verkäufen sind schon eingerechnet; Gebühren von Ausschüttungen und Vorabpauschalen mindern das Gesamtergebnis |
| Steuern | Summe aller Steuern, Erstattungen (negativ gespeichert) mindern sie |
| Gesamtergebnis vor Steuern | Buchgewinn + realisierter Gewinn + Ausschüttungen − Gebühren von Ausschüttungen und Vorabpauschalen |
| Gesamtergebnis nach Steuern | Gesamtergebnis vor Steuern − Steuern |

**Unvollständige Position:** Übersteigt ein Verkauf den vorhandenen Bestand, ist der Bestand danach 0, nie negativ. Bruttobetrag und Gebühren zählen beim realisierten Gewinn nur im Verhältnis gedeckte zu verkaufter Stückzahl. Die Position trägt `incomplete` und die Summe der ungedeckten Stücke; Depot, Gesamtsumme und das Jahr des Verkaufs samt allen Folgejahren tragen `incomplete`.

**Fehlender Kurs:** Als fehlend gilt „kein Kurs“, ein Kurs in anderer Währung als EUR und ein nicht erreichbarer Kurs-Service. Bei Bestand > 0 sind dann aktueller Wert, Buchgewinn und Gesamtergebnis der Position leer (`null`), nie 0. Depotsummen für aktuellen Wert, Buchgewinn und dessen Prozentwert rechnen nur mit den bewerteten Positionen und nennen die Anzahl der nicht bewerteten; das Gesamtergebnis der Summe ist leer. Bei Bestand 0 wird kein Kurs gebraucht, der aktuelle Wert ist 0.

**Jahreswerte** (Zuordnung nach dem Handelstag):

| Wert | Berechnung |
|---|---|
| Käufe, Wiederanlagen | je Summe aus Bruttobetrag + Gebühren |
| Verkäufe | Summe aus Bruttobetrag − Gebühren, auch für ungedeckte Stücke |
| Realisierter Gewinn, Ausschüttungen, Gebühren, Steuern | wie oben, nur Transaktionen des Jahres; der Einstand folgt aus der gesamten Historie |
| Realisiertes Ergebnis | realisierter Gewinn + Ausschüttungen − Gebühren von Ausschüttungen und Vorabpauschalen, vor und nach Steuern |
| Depotwert und Einstandswert am Jahresende | Bestand am 31.12. × Schlusskurs bzw. Einstand dieses Bestands; im laufenden Jahr der aktuelle Stand, als vorläufig markiert |
| Gesamtergebnis des Jahres | realisiertes Ergebnis + Buchgewinn am Jahresende − Buchgewinn am Ende des Vorjahres, vor und nach Steuern |

Ohne unvollständige Positionen entspricht das Gesamtergebnis: Wert am Jahresende − Wert am Vorjahresende − Käufe − Wiederanlagen + Verkäufe + Ausschüttungen − Gebühren von Ausschüttungen und Vorabpauschalen.

Fehlt zu einem Bestand am Jahresende der Schlusskurs, gilt „Fehlender Kurs“ sinngemäß; das Gesamtergebnis dieses und des folgenden Jahres ist leer.

**Genauigkeit:** gerechnet wird mit exakten Dezimalzahlen, gerundet erst in der Ausgabe: Geldbeträge und Prozentwerte auf 2 Nachkommastellen, Stückzahlen und Kurse ungerundet.

## Inhalt der Abfragen
Pfade (unter `/api/finance/`) und Feldnamen legt die Factory in `design.md` fest.

1. **Depotübersicht:** je Depot Kennung, Bank, Depotnummer, Inhaber und alle Werte; dazu die Gesamtsumme über alle Depots.
2. **Positionen eines Depots:** je Wertpapier ISIN, WKN, Name, Bestand, Kurs mit Zeitpunkt, Tagesänderung und Merker „veraltet“, alle Werte und der Merker „geschlossen“ (Bestand 0).
3. **Ein Wertpapier in einem Depot:** Angaben wie in 2 und alle Transaktionen, neueste zuerst: Aktion, Handelstag, Wertstellung, Stückzahl, Kurs mit Währung, Bruttobetrag, Devisenkurs, Ausschüttung je Stück, Handelsplatz, Auftragsnummer, Gebühren und Steuern einzeln und als Summe, Quell-ID des Dokuments, Merker für Dublette, storniert, Storno ohne Original (jeweils mit Verweis auf die Gegenstück-Transaktion, soweit vorhanden) und `amount_mismatch` mit Differenz, sowie ob die Transaktion in den Werten zählt.
4. **Jahreswerte:** für alle Depots zusammen, für ein Depot oder für ein Wertpapier in einem Depot.

„Alle Werte“ sind die Werte der Rechenregeln, `incomplete` mit ungedeckter Stückzahl (Position) bzw. Anzahl betroffener Positionen (Summen), die Anzahl nicht bewerteter Positionen und die Anzahl der Transaktionen mit `amount_mismatch`.

## Akzeptanzkriterien

### Bestand, Einstand und Gewinn
- [ ] AK-1: Angenommen Käufe von 50 Stück (Brutto 5.000,00, Gebühren 20,00) und 30 Stück (Brutto 3.300,00, Gebühren 15,50), wenn die Position abgefragt wird, dann ist der Bestand 80 und der Einstandswert 8.335,50.
- [ ] AK-2: Angenommen Käufe von 10 Stück für 1.000 und später 10 Stück für 1.200, je 10 Gebühren, und ein Verkauf von 15 Stück für 1.800 mit 12 Gebühren, wenn die Position abgefragt wird, dann ist der realisierte Gewinn 173,00 (1.788 − 1.010 − 605), der Bestand 5 und der Einstandswert 605,00.
- [ ] AK-3: Angenommen AK-2 und ein aktueller Kurs von 130 EUR, wenn die Position abgefragt wird, dann ist der aktuelle Wert 650,00, der Buchgewinn 45,00 und 7,44 %, die Gebühren 32,00 und das Gesamtergebnis vor Steuern 218,00.
- [ ] AK-4: Angenommen AK-3 und zusätzlich eine Ausschüttung von 40 mit 10 Steuern und eine Steuererstattung von −3 beim Verkauf, wenn die Position abgefragt wird, dann sind die Ausschüttungen 40,00, die Steuern 7,00 und das Gesamtergebnis 258,00 vor und 251,00 nach Steuern.
- [ ] AK-5: Angenommen eine Wiederanlage, wenn die Position abgefragt wird, dann erhöht sie Bestand und Einstandswert wie ein Kauf und zählt nicht als Ausschüttung.
- [ ] AK-6: Angenommen eine Vorabpauschale mit Betrag und Steuern, wenn die Position abgefragt wird, dann ändern sich nur Steuern und Gesamtergebnis nach Steuern.
- [ ] AK-7: Angenommen eine Dublette, ein stornierter Kauf mit seinem Storno und ein Storno ohne Original, wenn Positionen, Depotübersicht und Jahreswerte abgefragt werden, dann wirkt keine dieser Transaktionen auf einen Wert der Rechenregeln.
- [ ] AK-8: Angenommen dasselbe Wertpapier in zwei Depots, wenn beide abgefragt werden, dann verbraucht ein Verkauf in einem Depot nur Zugänge dieses Depots.
- [ ] AK-9: Angenommen Kauf und Verkauf am selben Handelstag, der Verkauf zuerst erfasst, wenn die Position abgefragt wird, dann ist der Verkauf durch den Kauf gedeckt und die Position nicht unvollständig.

### Unvollständige Positionen
- [ ] AK-10: Angenommen ein Verkauf von 70 Stück ohne jeden Zugang, wenn die Position abgefragt wird, dann ist der Bestand 0, der realisierte Gewinn 0,00, `incomplete` gesetzt und die ungedeckte Stückzahl 70.
- [ ] AK-11: Angenommen ein Zugang von 40 Stück mit Einstand 400 und ein Verkauf von 100 Stück für 1.500 mit 10 Gebühren, wenn die Position abgefragt wird, dann ist der realisierte Gewinn 196,00 (40 % von 1.490 − 400) und die ungedeckte Stückzahl 60.
- [ ] AK-12: Angenommen AK-10 oder AK-11, wenn Depotübersicht und Jahreswerte abgefragt werden, dann tragen das Depot, die Gesamtsumme, das Jahr des Verkaufs und alle Folgejahre `incomplete`, frühere Jahre und andere Depots nicht.

### Kurse
- [ ] AK-13: Angenommen der Kurs-Service liefert zu einem Wertpapier mit Bestand keinen Kurs oder einen Kurs in USD, wenn Positionen und Depotübersicht abgefragt werden, dann sind aktueller Wert, Buchgewinn und Gesamtergebnis der Position `null`, Bestand, Einstandswert und die übrigen Werte vorhanden, und die Summen folgen der Regel „Fehlender Kurs“.
- [ ] AK-14: Angenommen der Kurs-Service ist nicht erreichbar oder antwortet nicht, wenn eine beliebige Abfrage kommt, dann antwortet die API nach spätestens 8 Sekunden mit 200 und behandelt alle Kurse als fehlend.
- [ ] AK-15: Angenommen ein als veraltet gemeldeter Kurs, wenn Positionen abgefragt werden, dann rechnet die API damit und gibt Merker und Zeitpunkt weiter; die Depotübersicht nennt die Anzahl der Positionen mit veraltetem Kurs.
- [ ] AK-16: Angenommen ein Depot mit offenen und geschlossenen Positionen, wenn es abgefragt wird, dann fragt die API den Kurs-Service einmal gesammelt und nur nach Wertpapieren mit Bestand.

### Übersichten und Transaktionen
- [ ] AK-17: Angenommen zwei Depots mit Positionen, wenn die Depotübersicht abgefragt wird, dann ist jede Depotsumme die Summe ihrer Positionen einschließlich geschlossener und die Gesamtsumme die Summe der Depots. Der Prozentwert des Buchgewinns wird aus den Summen berechnet, nicht addiert.
- [ ] AK-18: Angenommen eine vollständig verkaufte Position, wenn das Depot abgefragt wird, dann ist sie enthalten, als geschlossen markiert, und realisierter Gewinn und Ausschüttungen sind vorhanden.
- [ ] AK-19: Angenommen ein Wertpapier mit aktiver, stornierter und doppelter Abrechnung und Vorabpauschale, wenn es einzeln abgefragt wird, dann enthält die Liste alle Transaktionen mit den Angaben aus „Inhalt der Abfragen“, neueste zuerst, und kennzeichnet, welche nicht zählen.
- [ ] AK-20: Angenommen Transaktionen mit `amount_mismatch`, wenn Übersicht, Positionen und Transaktionen abgefragt werden, dann ist die Differenz an der Transaktion und die Anzahl je Position, Depot und Gesamtsumme vorhanden. Gezählt werden auch nicht aktive Transaktionen; auf die Berechnung hat der Merker keine Wirkung.

### Jahreswerte
- [ ] AK-21: Angenommen Transaktionen in 2023 und 2025, wenn die Jahreswerte 2026 abgefragt werden, dann enthält die Antwort lückenlos 2023 bis 2026; ein Jahr ohne Transaktionen hat Bewegungswerte 0,00 und trotzdem Depotwert und Einstandswert.
- [ ] AK-22: Angenommen ein Kauf 2023 für 1.000 inkl. Gebühren, Schlusskurswert 1.100 Ende 2023, Verkauf der Hälfte 2024 für 600 nach Gebühren und Schlusskurswert 650 Ende 2024, wenn die Jahreswerte abgefragt werden, dann ist das realisierte Ergebnis 0,00 (2023) und 100,00 (2024) und das Gesamtergebnis vor Steuern 100,00 (2023) und 150,00 (2024).
- [ ] AK-23: Angenommen alle Kurse sind vorhanden, wenn die Jahreswerte mit den Gesamtwerten verglichen werden, dann ergibt die Summe aller Jahre bei realisiertem Gewinn, Ausschüttungen, Gebühren, Steuern und Gesamtergebnis (vor und nach Steuern) den Gesamtwert, für Wertpapier, Depot und alle Depots, abgesehen von höchstens 0,01 Rundung je Jahr.
- [ ] AK-24: Angenommen das laufende Jahr, wenn die Jahreswerte abgefragt werden, dann entsprechen Depotwert und Einstandswert den aktuellen Werten und das Jahr ist als vorläufig markiert.
- [ ] AK-25: Angenommen zu einem Bestand fehlt der Schlusskurs Ende 2023, wenn die Jahreswerte abgefragt werden, dann rechnet der Depotwert 2023 mit den übrigen Positionen, nennt eine nicht bewertete, und das Gesamtergebnis 2023 und 2024 ist `null`; realisiertes Ergebnis und die übrigen Werte sind vorhanden.
- [ ] AK-26: Angenommen ein Handelstag im Dezember und eine Wertstellung im Januar, wenn die Jahreswerte abgefragt werden, dann zählt die Transaktion zum Jahr des Handelstags.

### Anmeldung und Fehler
- [ ] AK-27: Angenommen ein fehlendes, abgelaufenes oder falsch signiertes JWT, wenn eine beliebige Abfrage kommt, dann antwortet die API mit 401 ohne Daten.
- [ ] AK-28: Angenommen ein gültiges JWT, wenn `guest` abfragt, dann antwortet die API mit 403 `forbidden`; `admin` und `haushalt` bekommen dieselben, vollständigen Daten aller Depots.
- [ ] AK-29: Angenommen ein unbekanntes Depot, ein im Depot nie vorhandenes Wertpapier bzw. eine ungültige Kennung, wenn abgefragt wird, dann antwortet die API mit 404 `depot_not_found`, 404 `instrument_not_found` bzw. 400 `invalid_id`.
- [ ] AK-30: Angenommen ein Fehler, wenn die API antwortet, dann hat die Antwort die Form `{"error": "<code>"}` ohne Anzeigetext, Datenbankmeldung oder Stacktrace.
- [ ] AK-31: Angenommen erfolgreiche und fehlgeschlagene Aufrufe, wenn man die Logs des Dienstes durchsucht, dann enthalten sie weder Beträge noch Inhaber, Depotnummern oder Tokens.
- [ ] AK-32: Angenommen die API, wenn andere Methoden als GET (und OPTIONS) verwendet werden, dann werden sie abgewiesen; der Dienst schreibt nie in die Datenbank.

### Betrieb
- [ ] AK-33: Angenommen die nginx-Konfiguration, wenn `/api/finance/` aufgerufen wird, dann führt der Aufruf zum neuen Dienst, mit CORS wie bei den übrigen API-Locations. Die Webhooks der alten Finanz-App bleiben unverändert erreichbar.
- [ ] AK-34: Angenommen `make up` ohne weitere Angaben, wenn es ausgeführt wird, dann läuft der neue Dienst mit.
- [ ] AK-35: Angenommen 5 Depots, 100 Wertpapiere, 2.000 Transaktionen über 10 Jahre und ein Kurs-Service, der sofort antwortet, wenn Depotübersicht oder Jahreswerte aller Depots abgefragt werden, dann antwortet die API in unter 1 Sekunde.

### Live-Test nach Deploy
- [ ] AK-36 (Live-Test nach Deploy): Bestand und Einstandswert aller vollständigen Positionen, zu denen eine Bestandsseite der Bank vorliegt, stimmen mit ihr überein (Einstandswert auf 0,05 EUR). Dabei gelten nur Transaktionen bis zum Datum der Seite; Abweichungen sind erklärt.
- [ ] AK-37 (Live-Test nach Deploy): Die bekannte Position mit Verkauf ohne Zugang trägt `incomplete`; keine Position hat einen negativen Bestand.
- [ ] AK-38 (Live-Test nach Deploy): Die Depotwerte zum Jahresende sind für alle Jahre vorhanden oder ihre Lücken erklärt; eine Stichprobe stimmt mit dem Depotauszug der Bank überein.
- [ ] AK-39 (Live-Test nach Deploy): Ein Aufruf ohne Anmeldung über die produktive Adresse wird mit 401 abgewiesen.

## Edge Cases
- EC-1: Noch keine Finanzdaten → 200 mit leeren Listen, Summen 0,00, keine Jahre.
- EC-2: PostgreSQL nicht erreichbar → 503 `database_unavailable`.
- EC-3: Einstandswert 0 → Prozentwert ist `null`, kein Fehler durch Division.
- EC-4: Depot nur mit Ausschüttungen und ohne Bestand (altes Depot) → erscheint mit geschlossenen Positionen.
- EC-5: Wertpapier nur mit nicht zählenden Transaktionen (z. B. Kauf und Storno) → erscheint als geschlossene Position mit Werten 0,00.
- EC-6: Kauf nach einem ungedeckten Verkauf → beginnt mit Bestand 0 neu; die fehlenden Stücke werden nicht verrechnet, `incomplete` bleibt.
- EC-7: Der ETL schreibt während einer Abfrage → die Antwort beruht auf einem einheitlichen Datenstand.
- EC-8: Ein Neuaufbau ändert die Kennung eines Depots → alte Kennung ergibt 404 `depot_not_found`.
- EC-9: Ein Zugang ohne Transaktion (z. B. Wertpapiergutschrift ohne Betrag) → für die API nicht erkennbar, der Bestand ist zu niedrig, ohne Merker. Abhilfe mit PROJ-179.
- EC-10: Fehlende Gebühren- oder Steuerzeilen → zählen als 0.
- EC-11: Jahreswechsel → „laufendes Jahr“ richtet sich nach Europe/Berlin.

## Technische Anforderungen
- Python-Dienst nach `docs/stack.md`, JWT-Prüfung mit dem RS256-Public-Key wie bei `alice-session-api` (Signatur und Ablaufzeit).
- Kurse nur über den Kurs-Service (PROJ-178), nie direkt vom Anbieter.
- Keine Schemaänderung an den Finanzdaten; Werte werden bei jeder Abfrage berechnet, nicht gespeichert.
- Datenbankzugriffe nur mit gebundenen Parametern.
- Tests mit Wegwerf-Postgres und nachgestelltem Kurs-Service; Testdaten sind erfunden. Das Repo ist öffentlich: keine echten Depotnummern, Namen oder Bestände.

## Offene Fragen
- Keine

## Product Decisions
- **Keine Rechte pro Depot:** Die Abrechnungen selbst sind für alle Haushaltsmitglieder lesbar (PROJ-121), eine Sperre in der API würde nichts schützen; der Inhaber bleibt Text (2026-12-27)
- **Fehlende Zugänge kennzeichnen statt schätzen:** Ein Einstand von 0 würde den Erlös als Gewinn ausweisen. Das Nachtragen braucht Schreibzugriff und eine Maske und wird ein eigenes Feature, PROJ-179 (2026-12-27)
- **Einstandswert inkl. Kaufgebühren:** wie auf den Bestandsseiten der Bank, damit direkt vergleichbar (2026-12-27)
- **Steuern getrennt, Ergebnis vor und nach Steuern:** Die alte App hat sie ignoriert (2026-12-27)
- **Kurse aus eigener Anwendung (PROJ-178):** Der Anbieter bleibt austauschbar (2026-12-27)
- **Geschlossene Positionen und nicht zählende Transaktionen werden geliefert:** Summen und Bestände bleiben nachvollziehbar, die Seite kann sie ausblenden (2026-12-27)
- **Jahreswerte mit Depotwert zum Jahresende:** vom Nutzer gewünscht; das realisierte und das gesamte Ergebnis bekommen getrennte Namen (2026-12-27)
- **Jahr nach Handelstag:** Pflichtfeld und immer vorhanden, die Wertstellung kann fehlen (2026-12-27)
- **Keine Prozent-Rendite je Jahr:** Bei Käufen während des Jahres braucht sie ein eigenes Verfahren und wird leicht missverstanden (2026-12-27)
- **Alter Workflow läuft weiter:** Die alte Finanz-App nutzt ihn bis PROJ-175 (2026-12-27)
