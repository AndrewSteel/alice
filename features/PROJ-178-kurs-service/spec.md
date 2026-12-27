# PROJ-178: Kurs-Service

**Erstellt:** 2026-12-27
**Phase:** 4.5

<!-- Der Status steht nur in features/INDEX.md. Diese Datei schreibt nur der Mensch (/write-spec, /refine). -->

## Abhängigkeiten
- Benötigt: keine
- Wird benötigt von: PROJ-174 (Finanz-API): bewertet Depots mit aktuellen Kursen und Kursen zum Jahresende

## Ausgangslage
Der n8n-Workflow `FinanceWebAppAPI` fragt Kurse direkt bei der Component-API der ING ab. Sie ist frei erreichbar, aber nicht offiziell dokumentiert und kann sich jederzeit ändern. Antwortet sie nicht, fehlen Werte oder die ganze Abfrage schlägt fehl. Der Kurs-Service kapselt die Kursermittlung in einer eigenen Anwendung mit neutraler Schnittstelle, damit sich der Anbieter anpassen oder austauschen lässt, ohne dass Aufrufer etwas merken.

Geprüftes Verhalten der ING-Schnittstelle (2026-12-27, Basis `https://component-api.wertpapiere.ing.de/api/v1`):
- **Aktueller Kurs:** `/instrument-header?isinOrSearchTerm=<ISIN>&isKnownIsin=true&includeAvailableExchanges=false` → 200 mit `name`, `isin`, `price`, `currencySign` (z. B. `EUR`), `changeAbsolute`, `changePercent`, `priceChangeDate` (ISO 8601 mit Zeitzone), `exchangeName`. Unbekannte ISIN → 404.
- **Tageskurse:** `/charts/shm/<ISIN>?timeRange=Maximum` → 200 mit `instruments[0].data` als Liste `[Unix-Zeit in Millisekunden, Kurs]`, aufsteigend, je Handelstag ein Wert (Zeitpunkt = Tagesbeginn in Europe/Berlin). Eine Abfrage enthält alle Jahre. Handelsplatz und Währung stehen nur verschlüsselt in `instruments[0].identifier` (`1,<…>,<exchangeId>,<currencyId>`); mit `includeAvailableExchanges=true` nennt die erste Schnittstelle zu jeder `currencyId` das Währungskürzel (`exchanges[].currencyId`, `exchanges[].currencySymbol`, 814 = EUR).
- Einzelne Reihen haben Lücken von mehreren Monaten.
- **Handelsplätze (geprüft 2026-12-27):** `/components/exchanges/<ISIN>` → 200 mit `items[]` je Handelsplatz: `exchangeCode`, `exchangeName`, `quotationId` (`<…>.<exchangeId>.<currencyId>`), `currencyIsoCode`, `sortOrder`, `isDefault`. `/charts/shm/<ISIN>?timeRange=Maximum&exchangeId=<…>&currencyId=<…>` liefert die Reihe dieses Handelsplatzes, ohne die beiden Parameter die des Standard-Handelsplatzes.

**Befund aus dem Live-Test (2026-12-27):** Die Kursreihe des Standard-Handelsplatzes kann über ein Jahresende hinweg fehlen, obwohl andere Handelsplätze Kurse haben. Bei einem Wertpapier mit Bestand fehlte deshalb der Schlusskurs 2025; in PROJ-174 blieben dadurch die Gesamtergebnisse 2025 und 2026 leer. Die Kurse der Handelsplätze einer Währung lagen in der Stichprobe höchstens etwa 3 % auseinander, meist deutlich unter 1 %.

## User Stories
- Als Dienst in Alice (zuerst die Finanz-API) möchte ich zu mehreren ISINs auf einmal aktuelle Kurse abrufen, ohne den Anbieter zu kennen.
- Als Dienst in Alice möchte ich den Schlusskurs eines Wertpapiers zu einem Stichtag abrufen, damit sich Depotwerte zum Jahresende berechnen lassen.
- Als Haushaltsmitglied möchte ich auch bei einem Ausfall des Anbieters den letzten bekannten Kurs mit seinem Zeitpunkt sehen.
- Als Betreiber möchte ich den Anbieter an einer Stelle anpassen oder ersetzen können, damit eine Änderung bei der ING nicht die Finanz-App umbaut.

## Außerhalb des Umfangs
- Weitere Anbieter, Umschalten oder automatisches Ausweichen zwischen Anbietern
- Umrechnung von Währungen
- Kursreihen und Verlaufsdiagramme, Kurse innerhalb eines Tages
- Regelmäßiges Abrufen im Hintergrund; abgefragt wird nur bei Bedarf
- Bereinigung um Aktiensplits
- Ausweichen auf andere Handelsplätze bei aktuellen Kursen, Durchschnitt mehrerer Handelsplätze, Auswahl des Handelsplatzes durch den Aufrufer
- Weitere Daten der ING zu einem Wertpapier (Ausschüttungen, Kosten, Zusammensetzung, Dokumente)
- Zugriff aus der WebApp oder von außen, Nutzung durch den Agenten
- Änderungen an `FinanceWebAppAPI` (läuft bis PROJ-175 weiter)

## Schnittstelle (fachlich)
Pfade und Feldnamen legt die Factory in `design.md` fest. Die Schnittstelle enthält keine Bezeichnungen oder Kennungen, die nur bei der ING gelten; der Name der Quelle ist ein Wert.

**Aktuelle Kurse:** Eingabe 1 bis 100 ISINs. Ausgabe je ISIN entweder ein Kurs oder „kein Kurs“ mit Grund.

| Angabe | Bedeutung |
|---|---|
| Kurs, Währung | Zahl und dreistelliges Währungskürzel |
| Zeitpunkt | wann der Kurs laut Anbieter entstand, mit Zeitzone |
| Tagesänderung | absolut und in Prozent; leer, wenn nicht geliefert |
| Name | Bezeichnung des Anbieters; leer, wenn nicht geliefert |
| Quelle | Name des Anbieters |
| veraltet | `true`, wenn der Anbieter gerade nicht lieferte und der letzte bekannte Kurs ausgegeben wird |

**Schlusskurse:** Eingabe 1 bis 100 ISINs und 1 bis 50 Stichtage vor heute. Ausgabe je ISIN und Stichtag Kurs, Währung, tatsächlicher Kurstag und Quelle, oder „kein Kurs“ mit Grund.

**Handelsplatz beim Schlusskurs:** Es gilt der Standard-Handelsplatz des Anbieters. Hat er für einen Stichtag keinen Kurs nach AK-10, gelten die übrigen Handelsplätze mit derselben Währung: Es gewinnt der jüngste Kurstag am oder vor dem Stichtag (höchstens 10 Kalendertage alt), bei Gleichstand der in der Reihenfolge des Anbieters vordere. Die Ausgabe ändert sich dadurch nicht.

**Gründe für „kein Kurs“:** `unknown_isin` (Anbieter kennt sie nicht), `no_price` (bekannt, aber kein passender Kurs), `provider_unavailable` (Anbieter lieferte keine brauchbare Antwort und es gibt keinen gespeicherten Kurs).

## Akzeptanzkriterien

### Aktuelle Kurse
- [ ] AK-1: Angenommen der Anbieter liefert Kurse, wenn aktuelle Kurse für mehrere ISINs abgefragt werden, dann enthält die Antwort zu jeder angefragten ISIN genau einen Eintrag mit allen Angaben laut Tabelle, `veraltet` ist `false`.
- [ ] AK-2: Angenommen ein Kurs wurde vor weniger als 15 Minuten vom Anbieter geholt, wenn er erneut abgefragt wird, dann kommt er aus dem Speicher und der Anbieter wird nicht aufgerufen; danach wird er neu geholt.
- [ ] AK-3: Angenommen ein früher geholter Kurs älter als 15 Minuten und ein Anbieter, der nicht antwortet, einen Fehler 5xx oder 429 oder eine unlesbare Antwort liefert, wenn der Kurs abgefragt wird, dann kommt der letzte bekannte Kurs mit seinem ursprünglichen Zeitpunkt und `veraltet` = `true`.
- [ ] AK-4: Angenommen AK-3, wenn der Dienst vorher neu gestartet wurde, dann ist das Ergebnis gleich.
- [ ] AK-5: Angenommen ein Anbieterfehler und kein früherer Kurs, wenn der Kurs abgefragt wird, dann lautet das Ergebnis „kein Kurs“ mit `provider_unavailable`, nie Kurs 0.
- [ ] AK-6: Angenommen eine gültige, dem Anbieter unbekannte ISIN (404), wenn sie zusammen mit bekannten abgefragt wird, dann bekommt sie „kein Kurs“ mit `unknown_isin`, und die übrigen haben ihre Kurse.
- [ ] AK-7: Angenommen der Anbieter liefert einen fehlenden, negativen oder auf 0 stehenden Kurs oder keine Währung, wenn der Kurs abgefragt wird, dann wird der Wert verworfen: mit früherem Kurs wie AK-3, sonst „kein Kurs“ mit `no_price`.
- [ ] AK-8: Angenommen der Anbieter liefert einen Kurs in einer anderen Währung als EUR, wenn er abgefragt wird, dann kommen Kurs und Währung unverändert zurück.

### Schlusskurse
- [ ] AK-9: Angenommen am Stichtag gab es einen Kurs, wenn der Schlusskurs abgefragt wird, dann kommt der Kurs dieses Tages.
- [ ] AK-10: Angenommen am Stichtag gab es keinen Kurs (z. B. 31.12. ohne Handel), aber einen an einem der 10 Kalendertage davor, wenn der Schlusskurs abgefragt wird, dann kommt der jüngste davon mit seinem Kurstag. Ein Kurs nach dem Stichtag wird nie verwendet.
- [ ] AK-11: Angenommen der jüngste Kurs vor dem Stichtag ist an allen Handelsplätzen derselben Währung mehr als 10 Kalendertage alt oder ihre Reihen beginnen später, wenn der Schlusskurs abgefragt wird, dann lautet das Ergebnis „kein Kurs“ mit `no_price`.
- [ ] AK-12: Angenommen ein Schlusskurs wurde einmal ermittelt, wenn er erneut abgefragt wird, auch nach einem Neustart, dann kommt er aus dem Speicher ohne Aufruf des Anbieters.
- [ ] AK-13: Angenommen mehrere Stichtage für eine ISIN sind noch nicht gespeichert, wenn sie zusammen abgefragt werden, dann holt der Dienst die Kursreihe dieser ISIN je Handelsplatz höchstens einmal.
- [ ] AK-14: Angenommen für einen Stichtag ergab die Abfrage `no_price` oder `unknown_isin`, wenn er innerhalb von 24 Stunden erneut abgefragt wird, dann wird der Anbieter nicht noch einmal aufgerufen; `provider_unavailable` wird nicht so lange gemerkt (siehe AK-17).
- [ ] AK-15: Angenommen die Währung einer Kursreihe lässt sich nicht bestimmen, wenn ein Schlusskurs abgefragt wird, dann lautet das Ergebnis „kein Kurs“ mit `no_price`; EUR wird nicht unterstellt.

### Schlusskurse: Ausweichen auf andere Handelsplätze
- [ ] AK-28: Angenommen der Standard-Handelsplatz hat zum Stichtag keinen Kurs nach AK-10, ein anderer mit derselben Währung schon, wenn der Schlusskurs abgefragt wird, dann kommt der Kurs des anderen mit dessen Kurstag; er wird wie in AK-12 dauerhaft gespeichert, und im Log steht eine Zeile mit ISIN, Stichtag und Handelsplatz.
- [ ] AK-29: Angenommen der Standard-Handelsplatz hat einen Kurs nach AK-10, auch wenn er einige Tage älter ist als der eines anderen, wenn der Schlusskurs abgefragt wird, dann gilt der des Standard-Handelsplatzes. Haben alle angefragten Stichtage dort einen Kurs, werden keine anderen Handelsplätze abgerufen.
- [ ] AK-30: Angenommen mehrere andere Handelsplätze haben Kurse, wenn ausgewichen wird, dann gilt der jüngste Kurstag am oder vor dem Stichtag, bei gleichem Kurstag der in der Reihenfolge des Anbieters vordere.
- [ ] AK-31: Angenommen nur ein Handelsplatz mit anderer Währung hat einen Kurs, wenn der Schlusskurs abgefragt wird, dann lautet das Ergebnis „kein Kurs“ mit `no_price`.
- [ ] AK-32: Angenommen mehrere Stichtage einer ISIN, von denen der Standard-Handelsplatz nur einige abdeckt, wenn sie zusammen abgefragt werden, dann wird jeder Stichtag für sich entschieden, und die abgedeckten behalten den Kurs des Standard-Handelsplatzes.
- [ ] AK-33: Angenommen ein Handelsplatz liefert beim Ausweichen einen Fehler oder antwortet nicht, wenn ein anderer einen Kurs hat, dann gilt dieser. Findet sich keiner, lautet das Ergebnis `provider_unavailable` statt `no_price` und wird nicht 24 Stunden gemerkt.
- [ ] AK-34: Angenommen ein Ersatz-Anbieter im Test, der mehrere Handelsplätze kennt, und einer, der nur eine Kursreihe hat, wenn AK-28 bis AK-31 bzw. AK-9 bis AK-11 geprüft werden, dann gelten sie ohne Änderung an Schnittstelle, Speicher oder Ablaufsteuerung.

### Zeitverhalten und Schutz des Anbieters
- [ ] AK-16: Angenommen ein Anbieter, der nicht antwortet, wenn 30 ISINs gleichzeitig abgefragt werden, dann antwortet der Dienst nach spätestens 6 Sekunden für alle; der einzelne Aufruf des Anbieters bricht nach 5 Sekunden ab.
- [ ] AK-17: Angenommen ein Aufruf für eine ISIN schlug fehl, wenn sie innerhalb der nächsten 60 Sekunden erneut abgefragt wird, dann antwortet der Dienst sofort nach AK-3 bzw. AK-5, ohne den Anbieter aufzurufen.
- [ ] AK-18: Angenommen mehrere gleichzeitige Anfragen nach derselben, nicht gespeicherten ISIN, wenn sie bearbeitet werden, dann wird der Anbieter für sie nur einmal aufgerufen. Insgesamt laufen höchstens 10 Aufrufe an den Anbieter gleichzeitig.
- [ ] AK-19: Angenommen eine beliebige Abfrage, wenn der Dienst den Anbieter aufruft, dann überträgt er nur die ISIN und Kennungen, die der Anbieter selbst vergeben hat (Handelsplatz, Währung): keine Stückzahlen, Namen, Depotnummern oder Kennungen von Alice.

### Austauschbarkeit
- [ ] AK-20: Angenommen der Quellcode, wenn man nach Adressen und Feldnamen der ING sucht, dann stehen sie nur im Anbieter-Baustein, in seiner Konfiguration und in seinen Tests.
- [ ] AK-21: Angenommen ein Ersatz-Anbieter im Test statt der ING, wenn AK-1, AK-3, AK-9 und AK-11 damit geprüft werden, dann gelten sie, ohne dass Schnittstelle, Speicher oder Ablaufsteuerung geändert wurden.

### Eingaben, Erreichbarkeit und Betrieb
- [ ] AK-22: Angenommen eine formal ungültige ISIN (Aufbau oder Prüfziffer), keine oder mehr als 100 ISINs, ein ungültiger, heutiger oder künftiger Stichtag bzw. mehr als 50 Stichtage, wenn abgefragt wird, dann antwortet der Dienst mit 400 und einem Fehlercode `{"error": "<code>"}`, ohne den Anbieter aufzurufen. Doppelte ISINs werden wie eine behandelt.
- [ ] AK-23: Angenommen die Compose- und nginx-Konfiguration, wenn man sie prüft, dann ist der Dienst nur im internen Docker-Netz erreichbar: kein veröffentlichter Port, keine nginx-Route.
- [ ] AK-24: Angenommen der Anbieter ist nicht erreichbar, wenn der Healthcheck läuft, dann bleibt der Dienst gesund. Im Log steht je Anbieterfehler eine Zeile mit ISIN und Ursache.
- [ ] AK-25: Angenommen `make up` ohne weitere Angaben, wenn es ausgeführt wird, dann läuft der Dienst mit.

### Live-Test nach Deploy
- [ ] AK-26 (Live-Test nach Deploy): Für alle ISINs aus den Finanzdaten (PROJ-173) werden aktuelle Kurse abgefragt; sie stimmen bei drei Stichproben mit der ING-Webseite überein, fehlende sind aufgelistet.
- [ ] AK-27 (Live-Test nach Deploy): Für dieselben ISINs werden die Schlusskurse aller Jahresenden seit 2017 abgefragt; Lücken sind aufgelistet und erklärbar.
- [ ] AK-35 (Live-Test nach Deploy der Erweiterung): AK-27 wird wiederholt. Für jedes Wertpapier mit Bestand an einem Jahresende seit 2017 gibt es einen Schlusskurs; Kurse, die vorher schon vorhanden waren, sind unverändert.

## Edge Cases
- EC-1: Wochenende oder Feiertag → der Anbieter liefert den letzten Handelskurs; er ist nicht `veraltet`, sein Zeitpunkt zeigt das Alter.
- EC-2: Der Speicher (Datenbank) ist nicht erreichbar → aktuelle Kurse kommen weiter direkt vom Anbieter; was nur im Speicher läge, ist `provider_unavailable`. Kein Fehler 500.
- EC-3: Der Anbieter ändert sein Antwortformat → wie eine unlesbare Antwort (AK-3, AK-5), Ursache im Log.
- EC-4: Eine früher bekannte ISIN wird dem Anbieter unbekannt (Fondsschließung, 404) → der letzte bekannte Kurs kommt mit `veraltet` = `true`.
- EC-5: Ein Teil der ISINs scheitert → die übrigen werden normal beantwortet, die Antwort ist 200.
- EC-6: Zeitumstellung und Zeitzone → ein Kurstag ist der Kalendertag in Europe/Berlin.
- EC-7: Das Ausweichen dauert länger als die Frist aus AK-16 → der Aufrufer bekommt `provider_unavailable`, die Abrufe laufen zu Ende, und die nächste Anfrage kommt aus dem Speicher.
- EC-8: Die Liste der Handelsplätze ist nicht abrufbar oder leer → vorhandene Kurse des Standard-Handelsplatzes gelten; für die übrigen Stichtage gilt AK-33 (Fehler) bzw. `no_price` (leer).
- EC-9: Vor dem Deploy der Erweiterung gespeichertes `no_price` → wird spätestens nach 24 Stunden (AK-14) neu ermittelt, ohne Eingriff in die Datenbank.

## Technische Anforderungen
- Eigener Dienst mit eigenem Container (Wunsch des Nutzers), Python nach `docs/stack.md`.
- Die Erweiterung vom 2026-12-27 (AK-28 bis AK-35) kommt ohne Schemaänderung und ohne Änderung der Schnittstelle aus.
- Keine neue Datenbank-Software; dauerhaft gespeicherte Kurse in einer vorhandenen.
- Kurse als exakte Dezimalzahlen verarbeiten.
- Tests ausschließlich gegen einen nachgestellten Anbieter, nie gegen die echte Schnittstelle.

## Offene Fragen
- Keine

## Product Decisions
- **Eigene Anwendung mit neutraler Schnittstelle:** Die ING-Schnittstelle ist nicht dokumentiert; Anpassung oder Austausch bleibt auf einen Baustein begrenzt (2026-12-27)
- **Eigenes Feature statt Teil von PROJ-174:** unabhängig testbar und deploybar (2026-12-27)
- **Nur ING, keine Umschaltung:** Ein zweiter Anbieter wird erst gebaut, wenn er gebraucht wird (2026-12-27)
- **Nur intern, ohne Anmeldung:** Kurse sind öffentlich; die WebApp bekommt sie über die Finanz-API (2026-12-27)
- **15 Minuten Zwischenspeicher, letzter Kurs dauerhaft:** schnelle Seite, wenige Anfragen, Werte auch bei Ausfall; der Zeitpunkt wird immer mitgeliefert (2026-12-27)
- **„Kein Kurs“ statt 0:** Eine 0 würde als Totalverlust in Summen eingehen (2026-12-27)
- **Schlusskurs höchstens 10 Tage alt:** überbrückt Feiertage zum Jahreswechsel, nicht aber echte Lücken in der Kursreihe (2026-12-27)
- **Erweiterung: Ausweichen auf andere Handelsplätze beim Schlusskurs:** Der Live-Test zeigte Lücken am Standard-Handelsplatz bei einem Wertpapier mit Bestand; geändert AK-11, AK-13, AK-19, neu AK-28 bis AK-35 und EC-7 bis EC-9 (2026-12-27)
- **Standard-Handelsplatz behält Vorrang:** Bisherige Werte bleiben gleich, und es gibt nur zusätzliche Abrufe, wenn ein Kurs fehlt (2026-12-27)
- **Nur dieselbe Währung, kein Durchschnitt:** Das Ergebnis ist ein echter, nachvollziehbarer Kurs (2026-12-27)
- **Aktuelle Kurse unverändert:** Dort gab es im Live-Test keine Lücke (2026-12-27)
