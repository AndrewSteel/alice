# PROJ-173: Finanzdaten im ETL

**Erstellt:** 2026-12-24
**Phase:** 4.5

<!-- Der Status steht nur in features/INDEX.md. Diese Datei schreibt nur der Mensch (/write-spec, /refine). -->

## Abhängigkeiten
- Ändert: PROJ-118 (Klassifizierung + Feldextraktion) — der Dokumenttyp `SecuritySettlement` bekommt zusätzliche Felder, einen weiteren Transaktionstyp und eine Rechenprobe
- Ändert: PROJ-119 (Strukturierte Dokumentdaten) — die Stufe `database` legt aus `SecuritySettlement` zusätzlich die Finanzdaten (Depot, Instrument, Transaktion, Gebühren) an
- Benötigt: PROJ-115 (Quelle-der-Wahrheit-Repo + Quellen-Register) — Stufen, Hand-Korrektur-Schutz, Rücksetzen von Stufen, Löschung von Quellen
- Benötigt: PROJ-117 (Text-Extraktion) — Quell-Markdown mit Inhaltsteil der Abrechnungs-PDFs
- Benötigt: PROJ-123 und PROJ-124 (Mail-Import, Mail-Anhänge als Quelldokumente) — Abrechnungen, die als Mail-Anhang eintreffen
- Grundlage für: PROJ-174 (Finanz-API als Service), PROJ-175 (Finanz-Seite in der WebApp), PROJ-176 (Prüfbedarf in der ETL-Status-Ansicht) — zeigt `amount_mismatch` und `cancellation_unmatched` an
- Ersetzt am Ende (PROJ-142): n8n-Workflow `InstrumentPDFUpload` und die Datenbank der Finanz-App. Bis dahin läuft die alte Finanz-App unverändert parallel; dieses Feature ändert sie nicht.

## Überblick
Die Finanz-App (Depotdaten) wird in Alice integriert. PROJ-173 ist der erste Schritt: der **ETL-Teil**. Wertpapierabrechnungen der Bank (Kauf, Verkauf, Wiederanlage, Dividende bzw. Ausschüttung, Storno), die als Quellen schon im Alice-ETL liegen und als `SecuritySettlement` klassifiziert werden, liefern künftig alle Daten, die die Finanz-App braucht. Die Quell-Markdown bleibt die Wahrheit (von Hand korrigierbar); aus ihr entstehen in PostgreSQL abfragbare **Finanzdaten**: Depots, Wertpapiere (Instrumente), Transaktionen und Gebühren.

Es entsteht keine zweite Pipeline und kein zweiter LLM-Durchlauf: Die bestehende Extraktion für `SecuritySettlement` wird um die fehlenden Felder erweitert, die bestehende Datenbank-Stufe legt die Finanzdaten an. Der manuelle PDF-Upload mit Bestätigungsschritt der alten Finanz-App entfällt; Abrechnungen kommen über die überwachten NAS-Ordner und Mail-Anhänge. Die Bestandsdaten der alten Finanz-Datenbank werden nicht übernommen, sondern aus den Quellen neu aufgebaut; die alte Datenbank dient nur als Vergleich im Live-Test.

Das Feature hat keine Oberfläche und keine API. Lesen der Finanzdaten (Bestand, FIFO, Kurse) ist PROJ-174, die Anzeige PROJ-175. Getestet wird mit Wegwerf-Postgres, temporärem Git-Repo (PROJ-115) und gemocktem LLM.

## User Stories
- Als Haushaltsmitglied möchte ich, dass meine Wertpapierabrechnungen (Kauf, Verkauf, Wiederanlage, Dividende) automatisch als Depotdaten erfasst werden, ohne dass ich eine PDF hochladen und bestätigen muss, damit die Depotauswertung immer aktuell ist.
- Als Haushaltsmitglied möchte ich, dass zu jeder Transaktion Handelstag, Wertstellung, Stückzahl, Kurs, Bruttobetrag, Handelsplatz und alle Gebühren erfasst sind, damit Bestand, Einstandswert und Kosten später stimmen.
- Als Haushaltsmitglied möchte ich, dass dieselbe Abrechnung, die ich als Mail-Anhang und im NAS-Ordner habe, nicht doppelt zählt, damit Bestände nicht verfälscht werden.
- Als Admin möchte ich einen falsch gelesenen Wert in der Quell-Markdown korrigieren und danach den korrigierten Wert in den Finanzdaten sehen, damit Fehlextraktionen behebbar sind, ohne eine Datenbank anzufassen.
- Als Admin möchte ich Abrechnungen markiert sehen, deren Zahlen nicht zusammenpassen, damit ich sie gezielt prüfen kann.
- Als Haushaltsmitglied möchte ich, dass eine stornierte Order automatisch nicht mehr im Bestand zählt, damit ich Stornos nicht mehr von Hand nachtragen muss.
- Als Admin möchte ich die Finanzdaten komplett aus den Quellen neu aufbauen können, damit ich der alten Finanz-Datenbank nicht mehr trauen muss.

## Fachliches Modell

### Was verarbeitet wird
- Nur Quellen der Art `document` mit Typ `SecuritySettlement`. Andere Dokumenttypen erzeugen keine Finanzdaten.
- Zeitlich wie PROJ-119: laufend innerhalb der Abfragefrist, kein Nachtlauf; Aktualitätsziel ≤ 15 min bis in die Finanzdaten.
- Abgedeckte Aktionen (`transaction_type`): `buy` (Kauf), `sell` (Verkauf), `reinvest` (Wiederanlage), `dividend` (Dividende, Ertragsausschüttung, auch Fondsausschüttung), `cancellation` (Storno), `advance_lump_sum` (Vorabpauschale nach § 18 InvStG). `reinvest`, `cancellation` und `advance_lump_sum` sind neu.
- **Vorabpauschale ist keine Dividende:** Eine Abrechnung mit der Überschrift „Vorabpauschale“ ist immer `advance_lump_sum`, auch wenn der Betrag 0 ist. Sie wird als eigene Transaktion gespeichert; sie ist weder Ertrag noch Bestandsänderung (wie Auswertungen sie behandeln, regelt PROJ-174).
- **Storno erkennen:** Eine Abrechnung mit der Zeile „Storno der Ordernummer …“ ist immer `cancellation`, auch wenn darunter „Wertpapierabrechnung Verkauf“ bzw. „Kauf“ steht.
- **Ausschüttungen sind Dividenden:** Die Extraktion setzt für jede Ausschüttung `dividend`, den bisherigen Wert `distribution` erzeugt sie nicht mehr. Steht `distribution` noch in einem Frontmatter (ältere Klassifizierung oder Hand-Korrektur), behandeln die Finanzdaten ihn als `dividend`.
- Jede Abrechnung (Order, Ausschüttung, Wiederanlage, Storno, Vorabpauschale) betrifft genau ein Wertpapier; ein Dokument ergibt höchstens eine Transaktion. Der Depotauszug zum Jahresende, der alle Wertpapiere auflistet, ist keine Abrechnung und erzeugt keine Finanzdaten.

### Zusätzliche Felder der Extraktion (`fields` von `SecuritySettlement`, PROJ-118)
Zu den bestehenden Feldern (`bank`, `depot_number`, `transaction_date`, `security_name`, `isin`, `transaction_type`, `quantity`, `price`, `settlement_amount`, `currency`) kommen hinzu. Namen sind Vorschläge, die Factory legt sie im Design fest:

| Feld | Inhalt |
|---|---|
| `account_holder` | Depotinhaber |
| `wkn` | WKN des Wertpapiers |
| `order_number` | Auftragsnummer inkl. Teilausführung, falls auf der Abrechnung angegeben; beim Storno die eigene (neue) Auftragsnummer des Stornos |
| `cancelled_order_number` | Nur bei `cancellation`: die stornierte Auftragsnummer aus der Zeile „Storno der Ordernummer …“ |
| `value_date` | Valuta / Wertstellung |
| `exchange` | Handelsplatz bzw. Ausführungsplatz |
| `price_currency` | Währung des Kurses |
| `gross_amount`, `gross_currency` | Bruttobetrag (Kurswert, Brutto der Ausschüttung bzw. Vorabpauschale gesamt), immer in der Abrechnungswährung der Bank (in der Praxis EUR); bei Fremdwährung der umgerechnete Betrag, nie der Fremdwährungsbetrag |
| `exchange_rate`, `exchange_rate_currency` | Umrechnungskurs zum Devisenkurs, nur bei Fremdwährung |
| `dividend_per_unit`, `dividend_currency` | Ausschüttung je Stück bei `dividend`, Vorabpauschale je Stück bei `advance_lump_sum` |
| `dividend_per_unit_exempt`, `dividend_exempt_currency` | Ausschüttung bzw. Vorabpauschale je Stück nach Teilfreistellung („Ausschüttung mit Teilfreist. per Stück“, „Vorabpauschale mit Teilfreist. per St.“), nur wenn angegeben |
| `fees` | Liste der Gebühren: Art (`commission` = Courtage, `exchange_fee` = Handelsplatzgebühr, `brokerage` = Provision; unbekannte Gebühren mit ihrer Originalbezeichnung), Betrag, Währung. Keine Steuern |
| `taxes` | Liste der Steuern: Art (`capital_gains_tax` = Kapitalertragsteuer, `solidarity_surcharge` = Solidaritätszuschlag, `church_tax` = Kirchensteuer, `foreign_withholding_tax` = ausländische Quellensteuer; unbekannte Steuern mit ihrer Originalbezeichnung ohne Steuersatz), Steuersatz in Prozent (falls angegeben, sonst `null`), Betrag, Währung |

- Regeln wie in PROJ-118: Daten `YYYY-MM-DD`, Beträge und Mengen als Zahl ohne Rundung, nicht Gefundenes bleibt `null`, nichts wird geraten; ungültige ISIN wird nicht gespeichert.
- Die Feldzuordnung der Abrechnungsbezeichnungen (z. B. „Nominale“ → Stückzahl, „Kurswert“/„Brutto“ → Bruttobetrag, „Zahltag“/„Ausführungstag“ → Handelstag, „Courtage“/„Handelsplatzgebühr“/„Provision“ → Gebührenarten) steht im Prompt für `SecuritySettlement`.
- Bei Abrechnungen in Fremdwährung ist der Bruttobetrag der in Euro umgerechnete Betrag, der Kurs bleibt in der Originalwährung, der Devisenkurs wird mit Währung erfasst. Ältere Abrechnungen zeigen erst „Brutto USD …“ und darunter „Umg. z. Dev.-Kurs (…) EUR …“: Bruttobetrag ist die EUR-Zeile, die Ausschüttung je Stück bleibt in der Originalwährung.
- **Vorzeichen:** Gebühren und Steuern stehen immer mit dem Betrag aus der PDF, also positiv, egal ob Kauf, Verkauf, Ausschüttung oder Vorabpauschale; die Richtung ergibt sich aus der Aktion. Nur eine ausdrücklich als Erstattung ausgewiesene Steuer ist negativ. Auch der Endbetrag (`settlement_amount`) steht ohne Vorzeichen wie in der PDF.
- **Betrag der Vorabpauschale (ohne LLM):** Bei `advance_lump_sum` ist `gross_amount` immer der gedruckte Betrag zur Bezeichnung „Vorabpauschale gem. § 18 InvStG“ (steht auf der Seite mit den Steuerangaben; Betrag in derselben Zeile oder den folgenden Zeilen, Währung davor oder dahinter). Er wird fest aus dem Text gelesen und ersetzt den Wert des LLM. Nie gilt der Auszahlungsbetrag („Gesamtbetrag zu Ihren Gunsten“) und nie das Produkt aus Stückzahl und Betrag je Stück. Fehlt die Zeile und ist die Vorabpauschale je Stück 0, ist `gross_amount` 0; fehlt sie sonst, bleibt der Wert des LLM und `amount_mismatch` wird ohne Differenz gesetzt.
- **Nur einbehaltene Steuern (ohne LLM):** Eine Steuer steht nur dann in `taxes`, wenn sie im Abrechnungsteil, also vor dem Endbetrag bzw. Gesamtbetrag, als eigene Position mit Bezeichnung und genau diesem Betrag gedruckt ist. Alle anderen Steuern aus der Antwort des LLM werden verworfen, insbesondere aus dem steuerpflichtigen Ertrag errechnete und solche aus den Steuerangaben hinter dem Endbetrag. Eine gedruckte Steuer wird nie verworfen, auch wenn der Endbetrag nicht aufgeht; dann greift die Endbetrag-Probe.

### Rechenprobe (ohne LLM)
- Nach der Extraktion prüft eine feste Rechenprobe: Stückzahl × Kurs (bei Fremdwährung geteilt durch den Devisenkurs) ≈ Bruttobetrag, mit konfigurierbarer relativer Toleranz (Standard 1 %). Bei `dividend` entfällt die Probe gegen den Kurs; stattdessen gilt Stückzahl × Ausschüttung je Stück (bei Fremdwährung geteilt durch den Devisenkurs) ≈ Bruttobetrag, soweit beides vorhanden ist.
- **Vorabpauschale:** Stückzahl × Vorabpauschale je Stück ist nur die Obergrenze, weil die Bank für unter dem Jahr gekaufte Stücke je Monat vor dem Kauf ein Zwölftel abzieht. Der Merker wird gesetzt, wenn der Bruttobetrag die Obergrenze um mehr als die Toleranz übersteigt oder 0 ist, obwohl die Obergrenze gerundet mindestens 0,01 EUR beträgt; Differenz ist Bruttobetrag − Obergrenze.
- **Währung des Bruttobetrags:** Steht `gross_currency` nicht in der Abrechnungswährung (EUR), wird `amount_mismatch` gesetzt.
- **Endbetrag-Probe:** Zusätzlich gilt bei `buy`: Bruttobetrag + Gebühren + Steuern ≈ Endbetrag; bei `sell` und `dividend`: Bruttobetrag − Gebühren − Steuern ≈ Endbetrag; bei `advance_lump_sum`: Steuern ≈ Endbetrag (die Vorabpauschale selbst wird nicht ausgezahlt). Erstattete Steuern gehen mit ihrem negativen Betrag ein. Bei `reinvest` und `cancellation` entfällt die Endbetrag-Probe. Gleiche Toleranz, bei Beträgen unter 1 EUR eine absolute Toleranz von 0,01 EUR.
- Bei Abweichung bleibt die Abrechnung gespeichert und bekommt im Frontmatter `amount_mismatch: true` mit `amount_difference` (analog `balance_mismatch` bei Kontoauszügen; schlagen mehrere Proben fehl, die größte Differenz). Sie ist kein Fehler und blockiert die Finanzdaten nicht.
- Fehlen für die Probe benötigte Werte, wird sie nicht durchgeführt und kein Merker gesetzt.

### Finanzdaten (abfragbar in PostgreSQL)
Wie die Tabellen gebaut sind, entscheidet die Factory. Abfragbar sein muss:

- **Depot:** Depotnummer, Bank, Depotinhaber (Text, keine Verknüpfung zu Alice-Nutzern). Ein Depot entsteht je Kombination aus Bank und Depotnummer.
- **Wertpapier (Instrument):** ISIN, WKN, Name. Eines je ISIN. WKN und Name stammen aus der Abrechnung mit dem jüngsten Handelstag.
- **Transaktion:** Verweis auf die Quelle, Depot, Wertpapier, Aktion, Stückzahl, Kurs mit Währung, Handelstag, Wertstellung, Handelsplatz, Bruttobetrag mit Währung, Endbetrag, Devisenkurs mit Währung, Ausschüttung bzw. Vorabpauschale je Stück mit Währung, dieselbe nach Teilfreistellung, Auftragsnummer, stornierte Auftragsnummer (bei Storno), Dubletten-Merker mit Verweis aufs Original, Storno-Merker mit Verweis auf Storno bzw. Original, `cancellation_unmatched`, `amount_mismatch` mit Differenz.
- Alle Merker (`amount_mismatch`, `cancellation_unmatched`, Dublette, storniert) sind je Transaktion abfragbar und zählbar, damit PROJ-176 sie anzeigen kann.
- **Gebühr:** Verweis auf die Transaktion, Art, Betrag, Währung.
- **Steuer:** Verweis auf die Transaktion, Art, Steuersatz, Betrag, Währung; getrennt von den Gebühren abfragbar.
- Typen wie in PROJ-119: Daten als Datum, Beträge und Mengen als exakte Dezimalzahl, `null` bleibt `null`. Die Finanzdaten bilden das Frontmatter 1:1 ab: keine Berechnung von Beständen, FIFO oder Kursen (PROJ-174).

**Pflichtfelder für eine Transaktion:** Aktion, Depotnummer, ISIN, Handelstag, Stückzahl, Bruttobetrag. Fehlt eines, entsteht keine Transaktion; die Quelle bleibt in den dokumentbezogenen Tabellen (PROJ-119) erhalten und der Grund steht im Frontmatter bzw. Log.

### Synchronisation
- Je Quelle wird der Stand der Transaktion mit allen Gebühren und Steuern in einer Transaktion vollständig aus dem aktuellen Frontmatter ersetzt. Es gibt nie einen halb aktualisierten Stand.
- Depots und Wertpapiere entstehen bei Bedarf und werden entfernt, sobald keine Transaktion mehr auf sie verweist.
- **Gelöschte Quelle** (`deleted`): ihre Transaktion und Gebühren verschwinden aus den Finanzdaten. Kehrt sie zurück, entsteht sie neu.
- **Typwechsel** weg von `SecuritySettlement` (z. B. durch Hand-Korrektur): die Finanzdaten dieser Quelle werden entfernt, ein Wechsel hin zu `SecuritySettlement` legt sie an.
- **Hand-Korrektur** der Felder in der Quell-Markdown setzt die Datenbank-Stufe zurück (PROJ-115/119); `manual`-geschützte Felder werden nie überschrieben.

### Dubletten
- Eine Transaktion wird als **mögliche Dublette** markiert, wenn eine *andere* Quelle mit gleicher Auftragsnummer, gleichem Depot, gleicher ISIN und gleicher Aktion früher erfasst wurde. Die Markierung verweist auf die Transaktion, die als Original gilt (früheste Erfassung).
- Ohne Auftragsnummer wird nie markiert, damit echte Teilausführungen nicht verschwinden. Zwei Teilausführungen desselben Auftrags haben unterschiedliche Auftragsnummern bzw. Teilnummern und sind keine Dubletten.
- Stornos werden nur untereinander auf Dubletten geprüft (gleiche Auftragsnummer, Depot, ISIN, beide `cancellation`), nie gegen das Original.
- Die Transaktion bleibt gespeichert (Finanzdaten bleiben 1:1 zu den Quellen); Auswertungen schließen markierte Transaktionen aus. Wird das Original gelöscht, wird die Markierung neu bestimmt.

### Storno
- Eine Storno-Abrechnung (`cancellation`) hebt die Abrechnung auf, die sie storniert. Die Bank vergibt dem Storno eine **eigene neue Auftragsnummer** und nennt die stornierte in der Zeile „Storno der Ordernummer …“ (`cancelled_order_number`). **Original** ist die Transaktion einer anderen Quelle, deren Auftragsnummer der stornierten Auftragsnummer des Stornos entspricht, mit gleichem Depot und gleicher ISIN, die selbst kein Storno ist; gibt es dafür mehrere (Dubletten), ist es die nicht als Dublette markierte.
- Original und Storno bleiben in den Finanzdaten gespeichert. Beide sind als **storniert** markiert und verweisen aufeinander; Auswertungen schließen beide aus.
- Eine Korrekturabrechnung nach dem Storno (neue Abrechnung für denselben Vorgang, in der Praxis mit der nächsten Auftragsnummer nach der des Stornos) ist eine normale neue Transaktion und wird nicht als storniert markiert. Hat sie dieselbe Auftragsnummer wie das Original, gilt sie trotzdem nicht als Dublette des stornierten Originals.
- **Kein Original gefunden** (Storno ohne stornierte Auftragsnummer, Original fehlt noch oder ist gelöscht): Der Storno wird gespeichert und bekommt den Merker `cancellation_unmatched`. Er zählt in Auswertungen nicht mit. Trifft das Original später ein, wird die Zuordnung neu bestimmt und der Merker entfällt.
- Die Reihenfolge des Eintreffens spielt keine Rolle: Storno und Original werden einander zugeordnet, egal welche Quelle zuerst verarbeitet wird. Wird eine der beiden gelöscht oder per Hand-Korrektur geändert, wird die Zuordnung neu bestimmt.
- Ein Storno storniert höchstens ein Original. Bei zwei Stornos für dasselbe Original wird nur der früher erfasste zugeordnet, der zweite bekommt `cancellation_unmatched`.

### Bestand der Abrechnungen neu aufbauen
- Nach der Überarbeitung vom 2026-12-28 (Betrag der Vorabpauschale, einbehaltene Steuern) ist der gezielte Neuaufbau erneut Teil der Deploy-Schritte.
- Bereits klassifizierte `SecuritySettlement`-Quellen haben die neuen Felder noch nicht. Nach der Überarbeitung vom 2026-12-24 (Steuern, Vorabpauschale, Storno-Bezug, Teilfreistellung, Fremdwährungs-Brutto) ist der gezielte Neuaufbau erneut Teil der Deploy-Schritte. Es gibt einen gezielten Neuaufbau nur für diese Quelle (Stufe `classify` zurücksetzen), ohne alle Dokumente neu zu klassifizieren; er ist Teil der Deploy-Schritte.
- Hand-korrigierte Felder (`manual`) bleiben beim Neuaufbau erhalten.
- Das Frontmatter bereits klassifizierter Abrechnungen ohne die neuen Felder bleibt gültig; Transaktionen daraus entstehen erst nach dem Neuaufbau (Pflichtfelder).

## Außerhalb des Umfangs
- API, Bestandsberechnung, FIFO, Kursabfrage bei der Bank-API — PROJ-174
- Anzeige in der WebApp, Entfernen der alten Finanz-App und des Sidebar-Links — PROJ-175
- Manueller PDF-Upload und Bestätigungsschritt — entfallen ersatzlos
- Einmaliger Import der Bestandsdaten aus der alten Finanz-Datenbank — Neuaufbau aus den Quellen statt Übernahme
- Abschalten der n8n-Workflows und der alten Finanz-Datenbank — PROJ-142
- Verknüpfung des Depotinhabers mit Alice-Nutzern, Rechte pro Depot — PROJ-174 (Rollen: PROJ-121)
- Weitere Depotdokumente (Jahressteuerbescheinigung, Depotauszug zum Jahresende, Zinsen) — bleiben, wie klassifiziert, ohne Finanzdaten. Ein Abgleich der Bestände mit dem Depotauszug zum Jahresende wäre ein eigenes Feature
- Unscharfer Dubletten-Abgleich ohne Auftragsnummer
- Steuerliche Auswertung (z. B. Verrechnung der Vorabpauschale beim Verkauf, Sparer-Pauschbetrag) — die Steuerangaben hinter dem Endbetrag werden nicht erfasst, ausgenommen der Betrag der Vorabpauschale
- Auswertung einbehaltener Steuern je Art und Jahr, auch im Chat — PROJ-180 (dieses Feature liefert Art, Betrag und Handelstag)
- Anzeige der Merker in der ETL-Status-Ansicht — PROJ-176 (dieses Feature liefert sie abfragbar in der Datenbank)

## Akzeptanzkriterien

### Extraktion
- [ ] AK-1: Angenommen je ein synthetischer Abrechnungstext für Kauf, Verkauf, Wiederanlage, Dividende und Storno und ein gemocktes LLM mit passender Antwort, wenn klassifiziert wird, dann enthält `fields` neben den bisherigen Feldern `account_holder`, `wkn`, `order_number`, `value_date`, `exchange`, `price_currency`, `gross_amount`, `gross_currency`, `fees`, `taxes` und je nach Aktion `dividend_per_unit`, `dividend_per_unit_exempt` bzw. `cancelled_order_number`, und `transaction_type` ist `buy`, `sell`, `reinvest`, `dividend` bzw. `cancellation`.
- [ ] AK-2: Angenommen ein Abrechnungstext einer Fondsausschüttung, wenn klassifiziert wird, dann ist `transaction_type` `dividend`, nicht `distribution`.
- [ ] AK-3: Angenommen eine Abrechnung in Fremdwährung (Kurs in USD, Brutto in EUR), wenn extrahiert wird, dann stehen Kurs und `price_currency` in der Originalwährung, Brutto in EUR und `exchange_rate` mit Währung gesetzt.
- [ ] AK-4: Angenommen eine Abrechnung mit Courtage, Handelsplatzgebühr und Provision, wenn extrahiert wird, dann hat `fees` drei Einträge mit den Arten `commission`, `exchange_fee`, `brokerage`, Betrag und Währung; eine unbekannte Gebühr steht mit ihrer Originalbezeichnung als eigener Eintrag.
- [ ] AK-5: Angenommen eine Abrechnung ohne WKN und ohne Auftragsnummer, wenn extrahiert wird, dann sind `wkn` und `order_number` `null`, nichts wird erfunden.
- [ ] AK-6: Angenommen eine Antwort des LLM mit ungültiger ISIN, wenn extrahiert wird, dann wird die ISIN nicht gespeichert und das Feld bleibt `null`.
- [ ] AK-47: Angenommen eine Verkaufs-Abrechnung mit „Kapitalertragsteuer 25,00 % EUR 10,00“, „Solidaritätszuschlag 5,50 % EUR 0,55“ und „Provision EUR 5,00“, wenn extrahiert wird, dann enthält `taxes` zwei Einträge (`capital_gains_tax` mit Satz 25,00 und Betrag 10,00; `solidarity_surcharge` mit Satz 5,50 und Betrag 0,55), `fees` enthält nur die Provision mit Betrag 5,00, und alle Beträge sind positiv.
- [ ] AK-48: Angenommen eine Abrechnung mit einer ausdrücklich als Erstattung ausgewiesenen Kapitalertragsteuer, wenn extrahiert wird, dann steht diese Steuer mit negativem Betrag in `taxes`; eine unbekannte Steuer steht mit ihrer Originalbezeichnung als eigener Eintrag.
- [ ] AK-49: Angenommen eine Ausschüttung im älteren Layout („Brutto USD 120,00“, „Umg. z. Dev.-Kurs (1,200000) EUR 100,00“, „Ausschüttung per Stück 0,12 USD“, „Ausschüttung mit Teilfreist. per Stück 0,084 USD“), wenn extrahiert wird, dann ist `gross_amount` 100,00 mit `gross_currency` EUR, `exchange_rate` 1,2, `dividend_per_unit` 0,12 USD und `dividend_per_unit_exempt` 0,084 USD.
- [ ] AK-50: Angenommen ein Abrechnungstext mit der Überschrift „Vorabpauschale“ (Nominale, „Vorabpauschale per Stück“, „Vorabpauschale mit Teilfreist. per St.“, „Vorabpauschale gem. § 18 InvStG“), wenn extrahiert wird, dann ist `transaction_type` `advance_lump_sum` (nicht `dividend`), `dividend_per_unit` und `dividend_per_unit_exempt` sind gesetzt und `gross_amount` ist der Gesamtbetrag der Vorabpauschale; bei einer Vorabpauschale von 0 ist `gross_amount` 0.
- [ ] AK-51: Angenommen ein Abrechnungstext mit „Storno der Ordernummer X“, darunter „Wertpapierabrechnung Verkauf“ und „Ordernummer N“, wenn extrahiert wird, dann ist `transaction_type` `cancellation`, `order_number` N und `cancelled_order_number` X.
- [ ] AK-59: Angenommen eine Vorabpauschale über 100 Stück zu 1,20 EUR je Stück mit „Gesamtbetrag zu Ihren Gunsten EUR 0,00“ und „Vorabpauschale gem. § 18 InvStG 120,00 EUR“, wenn das LLM als Bruttobetrag 0 liefert, dann ist `gross_amount` 120,00 und kein `amount_mismatch` gesetzt.
- [ ] AK-60: Angenommen AK-59, aber mit gedrucktem Betrag 90,00 EUR, wenn das LLM 120,00 liefert, dann ist `gross_amount` 90,00 und kein `amount_mismatch` gesetzt.
- [ ] AK-61: Angenommen die Schreibweisen „225,00 EUR“ und „EUR“ mit dem Betrag in der nächsten Zeile sowie Beträge mit Tausenderpunkt, wenn extrahiert wird, dann ist `gross_amount` jeweils der gedruckte Betrag; bei gedrucktem 0,00 ist er 0.
- [ ] AK-62: Angenommen eine Vorabpauschale ohne die Zeile „Vorabpauschale gem. § 18 InvStG“, wenn die Vorabpauschale je Stück 0 ist, dann ist `gross_amount` 0 ohne Merker; ist sie größer als 0, bleibt der Wert des LLM und `amount_mismatch` ist ohne Differenz gesetzt.
- [ ] AK-63: Angenommen ein Verkauf mit Brutto 1.000,00, Provision 5,00, Endbetrag 995,00 und dahinter Steuerangaben („KapSt-pflichtiger Kapitalertrag 400,00 EUR“, „Mit Sparer-Pauschbetrag verrechnet 400,00 EUR“), wenn das LLM trotzdem Kapitalertragsteuer 100,00 und Solidaritätszuschlag 5,50 liefert, dann ist `taxes` leer und kein `amount_mismatch` gesetzt.
- [ ] AK-64: Angenommen eine Abrechnung mit gedruckter Kapitalertragsteuer 10,00 und Solidaritätszuschlag 0,55 vor dem Endbetrag, wenn der Endbetrag nicht dazu passt, dann bleiben beide Steuern erhalten und `amount_mismatch` ist gesetzt.
- [ ] AK-65: Angenommen gedruckte Kapitalertragsteuer, Solidaritätszuschlag, Kirchensteuer und Quellensteuer vor dem Endbetrag (Betrag in derselben oder einer folgenden Zeile), wenn klassifiziert und eingetragen wird, dann gibt es je Steuer eine Zeile mit eigener Art und dem gedruckten Betrag, sodass sich die Summe je Art und Kalenderjahr des Handelstags abfragen lässt.
- [ ] AK-7: Angenommen Dokumente der Typen `Invoice`, `BankStatement`, `Contract` und `Document`, wenn extrahiert wird, dann enthalten ihre `fields` keines der neuen Wertpapier-Felder.

### Rechenprobe
- [ ] AK-8: Angenommen Stückzahl × Kurs entspricht dem Bruttobetrag innerhalb der Toleranz, wenn klassifiziert wird, dann ist kein `amount_mismatch` gesetzt.
- [ ] AK-9: Angenommen Stückzahl × Kurs weicht um mehr als die Toleranz vom Bruttobetrag ab, wenn klassifiziert wird, dann ist `amount_mismatch: true` mit `amount_difference` gesetzt, die Klassifizierung endet mit `done` und die Abrechnung wird weiterverarbeitet.
- [ ] AK-10: Angenommen eine Fremdwährungs-Abrechnung, bei der Stückzahl × Kurs ÷ Devisenkurs zum Bruttobetrag passt, wenn klassifiziert wird, dann ist kein Merker gesetzt.
- [ ] AK-11: Angenommen eine Dividende, bei der Stückzahl × Ausschüttung je Stück zum Bruttobetrag passt, wenn klassifiziert wird, dann ist kein Merker gesetzt; bei Abweichung ist `amount_mismatch` gesetzt.
- [ ] AK-12: Angenommen es fehlt ein für die Probe benötigter Wert (z. B. kein Kurs), wenn klassifiziert wird, dann wird nicht geprüft und es ist kein Merker gesetzt.
- [ ] AK-52: Angenommen eine Abrechnung mit `gross_currency` USD, wenn klassifiziert wird, dann ist `amount_mismatch` gesetzt.
- [ ] AK-53: Angenommen ein Verkauf mit Bruttobetrag 1.000,00, Steuern 10,00 und 0,55, Provision 5,00 und Endbetrag 984,45, wenn klassifiziert wird, dann ist kein Merker gesetzt; ist eine Steuer mit falschem Vorzeichen eingetragen, ist `amount_mismatch` mit Differenz gesetzt. Für einen Kauf (Brutto + Gebühren + Steuern) und eine Dividende (Brutto − Gebühren − Steuern) gilt dasselbe.
- [ ] AK-54: Angenommen eine Vorabpauschale ohne Steuern mit Endbetrag 0 bzw. mit Steuern, die dem Endbetrag entsprechen, wenn klassifiziert wird, dann ist kein Merker gesetzt.
- [ ] AK-66: Angenommen eine Vorabpauschale mit Obergrenze 120,00, wenn der Bruttobetrag 120,00 oder 10,00 ist, dann ist kein Merker gesetzt; bei 150,00 ist `amount_mismatch` mit Differenz 30,00 gesetzt, bei 0 mit Differenz −120,00.
- [ ] AK-67: Angenommen 4 Stück zu 0,001 EUR Vorabpauschale je Stück und gedruckter Betrag 0,00, wenn geprüft wird, dann ist kein Merker gesetzt.
- [ ] AK-55: Angenommen ein Storno oder eine Wiederanlage, deren Endbetrag nicht zu Brutto, Gebühren und Steuern passt, wenn klassifiziert wird, dann wird die Endbetrag-Probe nicht durchgeführt und kein Merker deswegen gesetzt.
- [ ] AK-13: Angenommen die Toleranz ist per Konfiguration auf 5 % gestellt, wenn eine Abweichung von 3 % geprüft wird, dann ist kein Merker gesetzt.

### Finanzdaten
- [ ] AK-14: Angenommen eine klassifizierte Kauf-Abrechnung mit allen Pflichtfeldern, wenn die Datenbank-Stufe läuft, dann gibt es je eine Zeile für Depot, Wertpapier und Transaktion mit allen Werten laut Fachlichem Modell und je eine Gebühren-Zeile pro Eintrag in `fees`; Beträge sind exakte Dezimalzahlen, Daten als Datum.
- [ ] AK-15: Angenommen zwei Abrechnungen für dasselbe Depot und dieselbe ISIN, wenn beide eingetragen sind, dann gibt es ein Depot, ein Wertpapier und zwei Transaktionen.
- [ ] AK-16: Angenommen zwei Abrechnungen derselben ISIN mit unterschiedlichem Wertpapiernamen, wenn beide eingetragen sind, dann trägt das Wertpapier WKN und Namen der Abrechnung mit dem jüngsten Handelstag.
- [ ] AK-17: Angenommen eine Abrechnung ohne ISIN, ohne Depotnummer, ohne Handelstag, ohne Stückzahl oder ohne Bruttobetrag, wenn die Datenbank-Stufe läuft, dann entsteht keine Transaktion, die Stufe endet mit `done` und der Grund ist im Log erkennbar.
- [ ] AK-18: Angenommen eine Dividenden- und eine Wiederanlage-Abrechnung, wenn eingetragen, dann ist jeweils eine Transaktion mit der richtigen Aktion vorhanden; bei der Dividende ist die Ausschüttung je Stück gesetzt.
- [ ] AK-19: Angenommen eine Abrechnung mit `transaction_type: distribution` im Frontmatter, wenn eingetragen, dann hat die Transaktion die Aktion `dividend`.
- [ ] AK-20: Angenommen ein Wert wird in der Quell-Markdown von Hand korrigiert (z. B. Stückzahl), wenn die Datenbank-Stufe erneut läuft, dann zeigt die Transaktion den korrigierten Wert; ein späterer Neuaufbau überschreibt ihn nicht.
- [ ] AK-21: Angenommen eine Quelle mit Transaktion wird gelöscht (`deleted`), wenn die Datenbank-Stufe läuft, dann sind Transaktion und Gebühren entfernt, und Depot bzw. Wertpapier verschwinden, wenn nichts mehr auf sie verweist; kehrt die Quelle zurück, ist die Transaktion wieder da.
- [ ] AK-22: Angenommen eine Quelle wechselt per Hand-Korrektur von `SecuritySettlement` zu `Document`, wenn die Datenbank-Stufe läuft, dann sind ihre Finanzdaten entfernt; beim Wechsel zurück sind sie wieder angelegt.
- [ ] AK-23: Angenommen ein Fehler mitten im Eintragen (z. B. Datenbank nicht erreichbar), wenn die Stufe abbricht, dann bleibt der vorherige Stand der Quelle vollständig erhalten und die Stufe wird mit Retry/Backoff (PROJ-115) wiederholt.
- [ ] AK-56: Angenommen eine Abrechnung mit zwei Steuern und einer Gebühr, wenn eingetragen, dann gibt es zwei Steuer-Zeilen mit Art, Satz, Betrag und Währung und eine Gebühren-Zeile; Steuern sind getrennt von Gebühren abfragbar.
- [ ] AK-57: Angenommen eine Vorabpauschale mit Betrag 0 und eine mit Betrag > 0, wenn eingetragen, dann gibt es je eine Transaktion mit Aktion `advance_lump_sum`, Vorabpauschale je Stück und Bruttobetrag; keine davon hat die Aktion `dividend`.
- [ ] AK-24: Angenommen `amount_mismatch` im Frontmatter, wenn eingetragen, dann steht der Merker mit Differenz an der Transaktion und ist abfragbar.

### Dubletten
- [ ] AK-25: Angenommen zwei Quellen A (früher erfasst) und B mit gleicher Auftragsnummer, gleichem Depot, gleicher ISIN und gleicher Aktion, wenn beide eingetragen sind, dann ist die Transaktion in B als mögliche Dublette mit Verweis auf A markiert und A ist nicht markiert.
- [ ] AK-26: Angenommen AK-25, wenn A gelöscht wird, dann ist B nicht mehr markiert.
- [ ] AK-27: Angenommen zwei Abrechnungen ohne Auftragsnummer mit sonst gleichen Werten, wenn eingetragen, dann ist keine als Dublette markiert.
- [ ] AK-28: Angenommen zwei Teilausführungen mit verschiedenen Auftragsnummern bzw. Teilnummern am selben Tag mit gleicher Stückzahl und gleichem Kurs, wenn eingetragen, dann ist keine als Dublette markiert.
- [ ] AK-29: Angenommen gleiche Auftragsnummer in verschiedenen Depots bzw. mit verschiedener ISIN oder Aktion, wenn eingetragen, dann ist keine als Dublette markiert.

### Storno
- [ ] AK-30: Angenommen eine Kauf-Abrechnung A mit Auftragsnummer X und ein Storno S mit eigener Auftragsnummer N und stornierter Auftragsnummer X, gleichem Depot und gleicher ISIN, wenn beide eingetragen sind, dann sind A und S als storniert markiert, verweisen aufeinander und sind in einer Abfrage über nicht stornierte Transaktionen nicht enthalten.
- [ ] AK-31: Angenommen AK-30, wenn zuerst S und danach A eingetragen wird, dann ist das Ergebnis dasselbe, und `cancellation_unmatched` ist an S danach nicht mehr gesetzt.
- [ ] AK-32: Angenommen ein Storno ohne passendes Original bzw. ohne stornierte Auftragsnummer, wenn eingetragen, dann ist er gespeichert, mit `cancellation_unmatched` markiert und in Abfragen über nicht stornierte Transaktionen nicht enthalten.
- [ ] AK-33: Angenommen AK-30, wenn A gelöscht wird, dann ist S mit `cancellation_unmatched` markiert; wird S gelöscht, ist A nicht mehr storniert.
- [ ] AK-34: Angenommen AK-30 und danach eine Korrekturabrechnung K mit Auftragsnummer N+1 bzw. mit Auftragsnummer X, gleichem Depot und gleicher ISIN, wenn K eingetragen ist, dann ist K weder storniert noch als Dublette markiert.
- [ ] AK-35: Angenommen A ist als Dublette in zwei Quellen A1 (Original) und A2 vorhanden und ein Storno S, wenn alle eingetragen sind, dann ist S A1 zugeordnet; A2 bleibt als Dublette markiert und zählt nicht.
- [ ] AK-36: Angenommen zwei Quellen S1 (früher erfasst) und S2 desselben Stornos (gleiche eigene und gleiche stornierte Auftragsnummer), wenn eingetragen, dann ist S1 dem Original zugeordnet und S2 als Dublette von S1 markiert.
- [ ] AK-37: Angenommen eine Hand-Korrektur ändert die stornierte Auftragsnummer von S, wenn eingetragen, dann wird die Zuordnung neu bestimmt (A nicht mehr storniert, S `cancellation_unmatched`, sofern kein anderes Original passt).

### Neuaufbau und Übergang
- [ ] AK-38: Angenommen bereits klassifizierte `SecuritySettlement`-Quellen ohne die neuen Felder und andere klassifizierte Dokumente, wenn der gezielte Neuaufbau für Abrechnungen angestoßen wird, dann steht `classify` nur bei den Abrechnungen wieder auf `pending`, alle übrigen Quellen bleiben unverändert.
- [ ] AK-39: Angenommen ein neu aufgebauter Bestand mit hand-korrigiertem Feld, wenn `classify` erneut läuft, dann bleibt das hand-korrigierte Feld erhalten.
- [ ] AK-40: Angenommen eine alte, bereits klassifizierte Abrechnung ohne die neuen Felder, wenn die Datenbank-Stufe läuft, dann ist sie nicht fehlerhaft: Die dokumentbezogenen Daten (PROJ-119) werden wie bisher eingetragen, eine Transaktion entsteht nicht, solange Pflichtfelder fehlen.
- [ ] AK-41: Angenommen das Neuaufbau-Verfahren der Abrechnungen ist nicht angestoßen, wenn neue Abrechnungen eintreffen, dann entstehen ihre Finanzdaten ohne weiteren Eingriff.

### Live-Tests nach Deploy
- [ ] AK-42 (Live-Test nach Deploy): Angenommen der gezielte Neuaufbau ist durchgelaufen, wenn die Finanzdaten je Depot und Wertpapier mit der alten Finanz-Datenbank verglichen werden, dann stimmen Anzahl der Transaktionen und Summe der Stückzahlen überein; jede Abweichung ist durch eine fehlende oder hand-zu-korrigierende Quelle erklärbar und wird dokumentiert.
- [ ] AK-43 (Live-Test nach Deploy): Angenommen eine neue Abrechnung geht als Mail-Anhang oder im überwachten NAS-Ordner ein, wenn bis zu 15 min vergangen sind, dann ist ihre Transaktion mit Gebühren in den Finanzdaten.
- [ ] AK-44 (Live-Test nach Deploy): Angenommen dieselbe Abrechnung liegt als Mail-Anhang und im NAS-Ordner, wenn beide verarbeitet sind, dann zählt sie genau einmal: Entweder führt das Quellen-Register die identische Datei zu einer Quelle mit zwei Fundorten zusammen (eine Transaktion), oder es sind zwei Quellen und genau eine ist als mögliche Dublette markiert. (Geprüft 2026-12-24: 5 identische Dateien zusammengeführt, keine Doppelzählung.)
- [ ] AK-45 (Live-Test nach Deploy): Angenommen die echten Ausschüttungen in Fremdwährung (USD, JPY) im alten und im neuen Abrechnungs-Layout, wenn sie verarbeitet sind, dann ist `amount_mismatch` nicht gesetzt, der Bruttobetrag ist der EUR-Betrag aus der PDF und der Devisenkurs stimmt mit der PDF überein.
- [ ] AK-46 (Live-Test nach Deploy): Angenommen die bisher von Hand nachgetragenen Stornos im Bestand, wenn der Neuaufbau durchgelaufen ist, dann ist jede Storno-Abrechnung ihrem Original zugeordnet (kein `cancellation_unmatched`), und die Bestände je Depot und Wertpapier stimmen mit der alten Finanz-Datenbank überein (wie AK-42).
- [ ] AK-58 (Live-Test nach Deploy): Angenommen der erneute gezielte Neuaufbau ist durchgelaufen, wenn die Finanzdaten geprüft werden, dann ist keine Vorabpauschale als `dividend` erfasst, jede Vorabpauschale-Abrechnung hat eine Transaktion mit `advance_lump_sum`, die beiden bekannten Stornos sind als `cancellation` erfasst und ihrem Original zugeordnet, und außer ausdrücklichen Erstattungen gibt es keine negativen Gebühren oder Steuern.
- [ ] AK-68 (Live-Test nach Deploy): Angenommen der gezielte Neuaufbau ist durchgelaufen, wenn die Finanzdaten geprüft werden, dann hat keine der acht bekannten Abrechnungen mehr `amount_mismatch`, und bei allen Vorabpauschalen entspricht der Bruttobetrag dem gedruckten Betrag, auch bei den vier bisher unbemerkt falschen.
- [ ] AK-69 (Live-Test nach Deploy): Angenommen AK-68, wenn die Steuern geprüft werden, dann sind alle einbehaltenen Steuern unverändert vorhanden (71 Abrechnungen im Bestand vom 2026-12-28), und der stornierte Verkauf mit den errechneten Steuern hat keine mehr.

## Edge Cases
- EC-1: Abrechnung ohne Handelsplatz, ohne Wertstellung oder ohne Gebühren → Werte `null`, `fees` leer, Transaktion entsteht, wenn die Pflichtfelder vorhanden sind.
- EC-2: Depotauszug zum Jahresende mit allen Wertpapieren → wird nicht als `SecuritySettlement` behandelt und erzeugt keine Finanzdaten; wird er doch so klassifiziert, fehlen Pflichtfelder bzw. es entsteht höchstens eine Transaktion, die der Admin per Hand-Korrektur des Typs entfernt.
- EC-3: Stückzahl mit Nachkommastellen (z. B. Fondsanteile) → exakt übernommen, keine Rundung.
- EC-4: Storno einer Dividende oder Wiederanlage → wie ein Storno einer Order; Zuordnung über die stornierte Auftragsnummer, Depot und ISIN. Hat das Original keine Auftragsnummer (Dividenden in der Regel), bekommt der Storno `cancellation_unmatched` und wird per Hand-Korrektur zugeordnet.
- EC-5: Zwei Banken mit gleicher Depotnummer → zwei Depots, weil die Bank Teil des Schlüssels ist.
- EC-6: Hand-Korrektur ändert die Depotnummer oder ISIN → die Transaktion hängt danach an Depot bzw. Wertpapier der neuen Werte; leer gewordene Depots und Wertpapiere werden entfernt; Dubletten-Markierungen aller betroffenen Abrechnungen werden neu bestimmt.
- EC-7: Hand-Korrektur macht ein Pflichtfeld leer → die Transaktion der Quelle wird entfernt, die Stufe endet mit `done`.
- EC-8: Hand-Korrektur macht ein Feld ungültig (z. B. Text statt Zahl bei Stückzahl) → Verhalten wie PROJ-119: Fehler wird gemeldet und der letzte gültige Stand bleibt.
- EC-9: LLM antwortet nicht oder abgeschnitten → Verhalten wie PROJ-118 (Retry/Backoff), keine halben Felder.
- EC-10: Dieselbe Quelle wird mehrfach nacheinander verarbeitet → Ergebnis identisch, keine doppelten Zeilen.
- EC-11: Original einer Dublette wird per Hand-Korrektur zu einer anderen Auftragsnummer → die Markierung der vermeintlichen Dublette wird neu bestimmt.
- EC-12: Neuaufbau läuft, während neue Abrechnungen eintreffen → beide werden verarbeitet, keine geht verloren.
- EC-13: Von Hand korrigierter Bruttobetrag oder korrigierte Steuern (`manual`) → die festen Regeln überschreiben sie nicht.
- EC-14: Abrechnung ohne erkennbaren Endbetrag → als Abrechnungsteil gilt die erste Seite.
- EC-15: Steuer im Abrechnungsteil mit gedrucktem Betrag 0,00 → sie wird nicht gespeichert.

## Technische Anforderungen
- Kein neuer Container und keine zweite Pipeline: Änderungen in den bestehenden Stufen `classify` und `database` (Dienste aus PROJ-118/119).
- Kein neuer LLM-Aufrufer und kein neuer Gateway-Key: die vorhandene Hintergrund-Stufe von PROJ-118 wird weiterverwendet; Thinking bleibt wie dort ausgeschaltet.
- Keine Änderung an der alten Finanz-App, ihren n8n-Workflows oder ihrer Datenbank; alte und neue Finanzdaten laufen bis PROJ-175 parallel.
- Das Schema kommt in `sql/init-schema.sql` (Schema `alice`, idempotent).
- Testdaten: ausschließlich synthetische, anonymisierte Abrechnungstexte (Bank, Namen, Depot- und Auftragsnummern erfunden). Echte PDFs aus der lokalen Finanz-App-Ablage dürfen nicht ins Repo.
- Das Repo ist öffentlich: keine echten Depotnummern, Namen oder Beträge in Spec, Testdaten oder Doku.
- Für die Bank-Abrechnungsformate (Bezeichnungen wie „Nominale“, „Kurswert“, „Zahltag“) gibt die Spec die Zuordnung oben vor; weitere Formate anderer Banken sind nicht Teil dieses Features.

## Offene Fragen
- Keine

## Product Decisions
- **Integration über `SecuritySettlement` statt eigener Pipeline:** Eine Extraktion, eine Quell-Markdown als Wahrheit, Hand-Korrektur und Neuaufbau wie bei allen Dokumenten; kein zweiter LLM-Lauf je Abrechnung (2026-12-24)
- **Bestandsdaten aus den Quellen neu aufbauen, keine Übernahme aus der alten Finanz-Datenbank:** Alle Abrechnungen liegen als Quellen vor; die alte Datenbank hat keine Quell-Markdown und wäre nicht korrigierbar. Sie dient nur als Vergleich im Live-Test (2026-12-24)
- **Manueller Upload mit Bestätigung entfällt ersatzlos:** Abrechnungen kommen über NAS-Ordner und Mail-Anhänge; Korrektur geschieht in der Quell-Markdown (2026-12-24)
- **Dubletten über die Auftragsnummer markieren, nicht löschen:** Finanzdaten bleiben 1:1 zu den Quellen (wie bei Kontoauszügen in PROJ-119); ohne Auftragsnummer keine Markierung, damit echte Teilausführungen nicht verschwinden (2026-12-24)
- **Rechenprobe mit Merker statt Ablehnung:** Eine Abrechnung mit unplausiblen Zahlen wird gespeichert und markiert, wie `balance_mismatch` bei Kontoauszügen; so geht nichts verloren und der Admin kann gezielt prüfen. Die Anzeige folgt in PROJ-176 (2026-12-24)
- **Neue Aktionen `reinvest` und `cancellation`, Ausschüttungen sind `dividend`:** Die Finanz-App kennt Wiederanlage als eigene Aktion. Fondsausschüttungen wurden bisher nicht einzeln ausgewiesen und sollen künftig als Dividende gelten; `distribution` wird nicht mehr extrahiert und in den Finanzdaten als `dividend` behandelt (2026-12-24)
- **Storno automatisch, Storno hebt Original auf:** Stornos wurden bisher von Hand nachgetragen und sollen jetzt automatisch wirken. Original und Storno bleiben gespeichert, beide als storniert markiert und von Auswertungen ausgeschlossen; Zuordnung über Auftragsnummer, Depot und ISIN; ohne Original `cancellation_unmatched` (2026-12-24)
- **Eine Abrechnung je Wertpapier:** Order, Ausschüttung, Storno und Wiederanlage sind immer einzelne Abrechnungen; der Depotauszug zum Jahresende ist keine Abrechnung (2026-12-24)
- **Anzeige der Merker als eigenes Feature PROJ-176:** Die ETL-Status-Ansicht zeigt heute keine inhaltlichen Merker, auch nicht `balance_mismatch`. Der Admin braucht aber einen Überblick über nicht korrekte Finanzdaten. Der Bereich „Prüfbedarf“ ist eine eigene Oberfläche und wird separat gebaut; PROJ-173 liefert die Merker abfragbar (2026-12-24)
- **Depotinhaber als Text:** Eine Verknüpfung mit Alice-Nutzern und Rechte pro Depot gehören zu PROJ-174 (2026-12-24)
- **Depot-Schlüssel Bank + Depotnummer, Wertpapier-Schlüssel ISIN:** Stammdaten (WKN, Name) kommen aus der jüngsten Abrechnung (2026-12-24)

### Überarbeitung nach den Live-Tests (2026-12-24)
Der Neuaufbau nach dem ersten Deploy hat Lücken der Spec gezeigt; die Factory hatte korrekt nach ihr gebaut.
- **Steuern getrennt von Gebühren:** Kapitalertragsteuer und Solidaritätszuschlag landeten als Gebühren mit negativem Betrag und Steuersatz in der Bezeichnung. Steuern bekommen eine eigene Liste mit festen Arten (Kapitalertragsteuer, Solidaritätszuschlag, Kirchensteuer, ausländische Quellensteuer) und Steuersatz in eigenem Feld; PROJ-174 braucht Kosten und Steuern getrennt.
- **Feste Vorzeichen:** Das LLM setzte Vorzeichen uneinheitlich (30 Steuern und 7 Provisionen negativ). Gebühren und Steuern stehen positiv wie in der PDF, nur ausdrückliche Erstattungen negativ; Endbetrag ohne Vorzeichen, die Richtung ergibt sich aus der Aktion.
- **Fremdwährungs-Brutto immer in EUR:** Im älteren Layout (Ausschüttungen bis etwa 2024-08) stand der USD-Betrag als Brutto, und die Rechenprobe rechnete in dieser Währung, ohne es zu bemerken. Brutto ist immer die EUR-Zeile; ein Brutto in anderer Währung setzt `amount_mismatch` (kein eigener Merker). Käufe und Verkäufe gibt es nur in EUR, Fremdwährung nur bei Ausschüttungen (Nutzer).
- **Teilfreistellung je Stück erfassen:** Die Abrechnungen nennen die Ausschüttung bzw. Vorabpauschale je Stück nach Teilfreistellung; sie wird mit erfasst (Nutzer).
- **Vorabpauschale als eigene Aktion `advance_lump_sum`:** 32 Vorabpauschalen waren als Dividende erfasst (17 mit Betrag 0, 15 mit dem Betrag der Vorabpauschale als Brutto) und hätten Erträge verfälscht. Sie werden als eigene Transaktion gespeichert, auch mit Betrag 0, damit jede Abrechnung 1:1 abgebildet ist und eine spätere Steuer- oder Kostenauswertung möglich bleibt (Nutzer). Vorabpauschale ist damit nicht mehr außerhalb des Umfangs.
- **Storno-Zuordnung über die stornierte Auftragsnummer:** Annahme der Spec war falsch. Der Storno trägt eine eigene neue Auftragsnummer und nennt die stornierte nur in der Zeile „Storno der Ordernummer …“; die Korrekturabrechnung hat die nächste Nummer. Zugeordnet wird über die stornierte Auftragsnummer. Eine Abrechnung mit dieser Zeile ist immer ein Storno (einer von zwei Stornos war als Verkauf erfasst).
- **Endbetrag-Probe:** Zweite Rechenprobe gegen den Endbetrag, gleicher Merker `amount_mismatch`, damit PROJ-176 nichts zusätzlich anzeigen muss; sie hätte Vorzeichenfehler und Fremdwährungs-Brutto sofort erkannt. Bei Storno und Wiederanlage entfällt sie, weil die Richtung des Endbetrags dort nicht aus der Aktion folgt.
- **AK-44 anders erfüllt:** Identische Dateien aus Mail und NAS führt das Quellen-Register zu einer Quelle zusammen; es entsteht nur eine Transaktion. AK-44 lässt beide Wege zu.

### Überarbeitung nach dem Live-Test der Finanz-Seite (2026-12-28)
Die Finanz-Seite (PROJ-175) zeigte acht Betragsabweichungen; der Vergleich aller Abrechnungen mit ihren Texten ergab vier weitere falsche Beträge ohne Merker. Bestand und Gewinn waren nicht betroffen.
- **Betrag der Vorabpauschale fest aus dem Text lesen:** Wegen des Sparer-Pauschbetrags werden 0,00 EUR ausgezahlt; das LLM übernahm diesen Betrag (6 Fälle) oder rechnete Stückzahl × Betrag je Stück (4 Fälle). Der richtige Betrag steht in jeder Abrechnung unter derselben Bezeichnung.
- **Stückzahl × Betrag je Stück nur als Obergrenze:** Bei Käufen unter dem Jahr ist die Vorabpauschale kleiner; die bisherige Probe meldete einen richtigen Betrag als Abweichung.
- **Nur gedruckte Steuern vor dem Endbetrag:** Bei einem Verkauf errechnete das LLM Steuern, die wegen des Pauschbetrags nie einbehalten wurden. Gedruckte Steuern bleiben immer erhalten, damit die Frage nach einbehaltener Kapitalertragsteuer je Jahr richtig beantwortet werden kann (Nutzer).
