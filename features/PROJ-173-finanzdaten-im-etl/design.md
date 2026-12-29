# PROJ-173: Design – Finanzdaten im ETL

## Überblick
Keine neue Pipeline, kein neuer Container, kein neuer LLM-Aufrufer. Zwei bestehende Stufen werden erweitert:

- **`classify` (alice-document-classify, PROJ-118):** `SecuritySettlement` bekommt zusätzliche Felder, die Aktionen `reinvest` und `cancellation` und eine Rechenprobe ohne LLM.
- **`database` (alice-document-database, PROJ-119):** legt aus dem Frontmatter einer Abrechnung zusätzlich Depot, Wertpapier, Transaktion und Gebühren an und bestimmt Dubletten- und Storno-Zuordnung.

Dazu kommt ein SQL-Skript für den gezielten Neuaufbau.

## Felder der Extraktion (`fields` von `SecuritySettlement`)
Neu: `account_holder`, `wkn`, `order_number`, `value_date`, `exchange`, `price_currency`, `gross_amount`, `gross_currency`, `exchange_rate`, `exchange_rate_currency`, `dividend_per_unit`, `dividend_currency`, `fees`.

- `fees` ist eine Liste `{type, amount, currency}`. `type`: `commission` (Courtage), `exchange_fee` (Handelsplatzgebühr), `brokerage` (Provision); alles andere behält die Originalbezeichnung. Einträge ohne Betrag entfallen.
- `transaction_type`: `buy`, `sell`, `reinvest`, `dividend`, `cancellation`. Antwortet das LLM trotzdem `distribution`, wird daraus `dividend`. Der Prompt enthält die Feldzuordnung (Nominale → Stückzahl usw.).
- Die Felder gelten nur für diesen Typ; andere Typen sind unverändert (AK-7).

## Rechenprobe
`normalize.settlement_check`: Stückzahl × Kurs (Fremdwährung: ÷ Devisenkurs) gegen Bruttobetrag, bei `dividend` Stückzahl × Ausschüttung je Stück. Relative Toleranz `CLASSIFY_AMOUNT_TOLERANCE` (Standard 0,01). Abweichung → `amount_mismatch: true` und `amount_difference` (Brutto minus erwartet, auf 2 Stellen); fehlt ein Wert (oder bei Fremdwährung der Devisenkurs), wird nicht geprüft. Die Klassifizierung endet normal mit `done`.

## Datenmodell (`sql/init-schema.sql`, Abschnitt 28)
- `doc_security_settlements` bekommt alle neuen Felder 1:1 (inkl. `amount_mismatch`, `amount_difference`). Das ist die dokumentbezogene Sicht aus PROJ-119 und bleibt auch ohne Pflichtfelder gefüllt (AK-40).
- `fin_depots`: eindeutig über Bank + Depotnummer (Bank NULL zählt als leer). Depotinhaber aus der jüngsten Abrechnung.
- `fin_instruments`: eine Zeile je ISIN; WKN und Name aus der Abrechnung mit jüngstem Handelstag (Gleichstand: später erfasst).
- `fin_transactions`: eine Zeile je Quelle (`document_id` UNIQUE, Löschen der Quelle entfernt sie). Alle Werte laut Spec plus die Merker `duplicate_of`, `cancelled`, `cancelled_by`, `cancels`, `cancellation_unmatched`, `amount_mismatch`, `amount_difference`.
- `fin_fees`: Gebühren je Transaktion.
- View `fin_active_transactions`: alles ohne Dubletten, ohne stornierte und ohne nicht zugeordnete Stornos. Das ist die Grundlage für Auswertungen (PROJ-174).

Pflichtfelder: Aktion, Depotnummer, ISIN, Handelstag, Stückzahl, Bruttobetrag. Fehlt eines, entsteht keine Transaktion, die Stufe endet mit `done`, der Grund steht im Log. `distribution` aus altem Frontmatter wird zu `dividend`.

## Synchronisation
`Store.replace` ersetzt wie bisher alles der Quelle in einer Transaktion: Dokumentzeilen, dann die Finanzzeilen. Danach werden die betroffenen Gruppen (Bank + Depotnummer + ISIN, alte und neue Werte) neu bestimmt, Stammdaten aktualisiert und Depots/Wertpapiere ohne Transaktion entfernt. Löschen der Quelle (`remove`) und Typwechsel laufen über denselben Weg. Ein globales Advisory-Lock `alice.fin` serialisiert Schreibvorgänge, die Finanzdaten berühren; Quellen ohne Finanzbezug nehmen das Lock nicht.

## Dubletten und Storno (`finance.resolve`, reine Funktion)
Reihenfolge der Erfassung = (`captured`, Quell-ID). Eingabe sind alle Transaktionen einer Gruppe, Ergebnis die Merker; sie werden bei jeder Änderung der Gruppe von Grund auf neu bestimmt, dadurch ist die Reihenfolge des Eintreffens egal.

1. Dublette: gleiche Auftragsnummer + Aktion, später erfasste zeigen auf die früheste. Ohne Auftragsnummer nie.
2. Stornos sind nur untereinander Dubletten (gleiche Auftragsnummer); der zweite zeigt auf den ersten und ist `cancellation_unmatched`.
3. Jeder Storno hebt das früheste noch nicht stornierte Original (kein Storno, keine Dublette) mit gleicher Auftragsnummer auf. Beide: `cancelled`, Verweis aufeinander. Ohne Original: `cancellation_unmatched`.
4. Korrektur: Eine Abrechnung, die nach dem Original **und** dessen Storno erfasst wurde, ist keine Dublette des stornierten Originals, sondern beginnt eine neue Runde (wird selbst Original für spätere Stornos).

**Annahme (AK-36):** Der zweite von zwei Stornos desselben Originals ist Dublette des ersten **und** `cancellation_unmatched`; beide Merker schließen ihn aus Auswertungen aus.

## Neuaufbau
`sql/rebuild-security-settlements.sql` setzt `classify` nur bei klassifizierten `SecuritySettlement`-Quellen auf `pending` (ohne gelöschte, gesperrte und laufende). Die Registry schützt `manual`-Felder wie immer; nach dem Schreiben des Frontmatters setzt sie `database` selbst zurück. Neue Abrechnungen brauchen keinen Eingriff.

## Abweichungen von der Spec
Keine. Die Namen der Tabellen und Felder sind hier festgelegt.

## Überarbeitung 2026-12-24 (Live-Tests)
- **Felder:** neu `taxes` (Liste `{type, rate, amount, currency}`; Arten `capital_gains_tax`, `solidarity_surcharge`, `church_tax`, `foreign_withholding_tax`, sonst Originalbezeichnung), `dividend_per_unit_exempt` + `dividend_exempt_currency`, `cancelled_order_number`. Aktion `advance_lump_sum`. Gebühren werden in der Normalisierung auf positive Beträge gesetzt, Steuern behalten ihr Vorzeichen (Erstattung negativ). Der Prompt legt Vorzeichen, EUR-Brutto im älteren Layout, Vorabpauschale und „Storno der Ordernummer“ fest.
- **Rechenprobe:** `gross_currency` ≠ EUR → `amount_mismatch` (ohne Differenz). Dazu die Endbetrag-Probe (Kauf: Brutto + Gebühren + Steuern; Verkauf/Dividende: Brutto − Gebühren − Steuern; Vorabpauschale: Steuern; entfällt bei Storno/Wiederanlage); bei Beträgen unter 1 EUR absolute Toleranz 0,01. Bei mehreren Abweichungen steht die größte Differenz im Merker.
- **Datenmodell:** Neue Tabelle `fin_taxes` (je Transaktion, getrennt von `fin_fees`); `fin_transactions` und `doc_security_settlements` bekommen die neuen Spalten; die Aktions-Prüfung erlaubt `advance_lump_sum`. Die Änderung steht in `sql/init-schema.sql` als eigener idempotenter Abschnitt 28.7 und identisch als einzeln einspielbare Migration `sql/migrations/2026-12-24_PROJ-173_taxes.sql` (kein Neulauf der ganzen Datei nötig). Bestehende Gebühren-Zeilen mit Steuern werden beim gezielten Neuaufbau ersetzt.
- **Storno:** `finance.resolve` ordnet über `cancelled_order_number` des Stornos der `order_number` des Originals zu; Storno-Dubletten weiterhin über die eigene Auftragsnummer. Ohne stornierte Nummer: `cancellation_unmatched`.

## Deployment
Deployt am 2026-12-24 (PR #102), Überarbeitung am 2026-12-25 (PR #106), jeweils mit gezieltem Neuaufbau.

- AK-42 (Vergleich mit der alten Finanz-Datenbank): erledigt (Prüfung durch den Nutzer).
- AK-43 (neue Abrechnung erscheint in den Finanzdaten): erledigt (Prüfung durch den Nutzer).
- AK-44 (dieselbe Abrechnung aus Mail und NAS): bestanden; identische Dateien werden zu einer Quelle zusammengeführt.
- AK-45 (Fremdwährung): nach der Überarbeitung bestanden, Bruttobeträge in EUR.
- AK-46 (Stornos): beide Stornos sind ihrem Original zugeordnet; Bestandsvergleich siehe AK-42.
- AK-58 (Vorabpauschalen, Vorzeichen): bestanden; keine Vorabpauschale als `dividend`, keine negativen Gebühren oder Steuern.
- Zweites Haushaltsmitglied (2026-12-27): Die Abrechnungen sind mit eigenen Depots eingetragen, ohne `amount_mismatch`, Dubletten oder offene Stornos. Fünf von sechs Positionen stimmen mit den Bestandsseiten der Bank überein, die sechste fehlt (siehe unten).

**Bekannte Lücken**
- Eine Wertpapiergutschrift ohne Bruttobetrag erzeugt keine Transaktion (Pflichtfeld), der Zugang fehlt im Bestand.
- Zu einem Verkauf fehlt der Zugang (vermutlich Depotübertrag ohne Abrechnung), der Bestand dieser Position ist negativ. Depotüberträge sind keine vorgesehene Aktion; für die Bestandsberechnung in PROJ-174 beachten.
- Zwei Ertragsthesaurierungen von 2017 sind als `dividend` erfasst.
- Acht Transaktionen tragen `amount_mismatch` (sieben Vorabpauschalen, ein stornierter Verkauf). Sie werden angesehen, wenn das Frontend umgebaut ist und die Positionen anzeigt (PROJ-175, entschieden 2026-12-27).

## Überarbeitung 2026-12-28 (Betrag der Vorabpauschale, einbehaltene Steuern)
Nur die Stufe `classify` ändert sich (`app/settlement_text.py` neu, Aufruf in `Classifier.run`); die Stufe `database` und das Schema bleiben unverändert.
- **Vorabpauschale (AK-59–62):** Bei `advance_lump_sum` wird der Betrag hinter „Vorabpauschale gem. § 18 InvStG“ (gleiche Zeile oder bis zu drei Folgezeilen, Währung davor/dahinter, Tausenderpunkt) gelesen und ersetzt `gross_amount`. Fehlt die Zeile: Betrag je Stück 0 → `gross_amount` 0; sonst bleibt der Wert des LLM und `amount_mismatch` wird ohne Differenz gesetzt.
- **Einbehaltene Steuern (AK-63–65, EC-14, EC-15):** Abrechnungsteil = Text vor „Gesamtbetrag“/„Endbetrag“/„zu Ihren Gunsten/Lasten“, ohne solche Zeile die erste Seite. Je Art (Kapitalertragsteuer, Solidaritätszuschlag, Kirchensteuer, Quellensteuer) wird die erste gedruckte Position mit ihrem Betrag übernommen (Prozentangaben werden übersprungen, bei Basisbetrag + Steuer in einer Zeile gilt die letzte Zahl); gedruckte 0,00 wird nicht gespeichert. Alle `taxes` des LLM werden ersetzt; nur der Steuersatz wird vom LLM übernommen, wenn dieselbe Art dort steht. Gedruckte Steuern bleiben auch, wenn der Endbetrag nicht aufgeht (Endbetrag-Probe setzt dann den Merker).
- **Hand-Korrektur (EC-13):** Steht `fields` oder `fields.gross_amount` bzw. `fields.taxes` in `manual`, wird das jeweilige Feld nicht überschrieben.
- **Rechenprobe (AK-66, AK-67):** Bei `advance_lump_sum` ist Stückzahl × Betrag je Stück nur die Obergrenze: größer als die Obergrenze → Merker mit Differenz; 0 bei einer Obergrenze, die auf Cent gerundet über 0 liegt → Merker mit negativer Differenz; sonst kein Merker.
- **Neuaufbau:** Bestehende Abrechnungen brauchen den gezielten Neuaufbau (`sql/rebuild-security-settlements.sql`), danach läuft `database` selbst erneut. Abweichung von der Spec: keine.

### Deployment der Überarbeitung
Deployt am 2026-12-29 (PR #127, danach Fix `9f4a8eb`), mit gezieltem Neuaufbau aller Abrechnungen.

- **Fehler nach dem ersten Rollout, behoben:** Stand der Steuersatz in der Zeile der Steuer („25,00%“) und der Betrag erst in einer Folgezeile, wurde der Satz teilweise als Betrag gelesen (25,00 bzw. 5,00). `alice-document-classify` wurde angehalten, `settlement_text.py` korrigiert (eine Zahl mit folgendem „%“ zählt nie als Betrag, Test ergänzt) und der Neuaufbau wiederholt.
- AK-68: bestanden. Keine Transaktion trägt mehr `amount_mismatch`, auch nicht die acht bekannten Abrechnungen. Bei allen 40 Vorabpauschalen entspricht der Bruttobetrag dem gedruckten Betrag, auch bei den vier bisher unbemerkt falschen.
- AK-69: bestanden. Alle 71 Abrechnungen mit einbehaltenen Steuern haben dieselben Beträge wie vor der Überarbeitung, der stornierte Verkauf hat keine Steuern mehr.
- Nebenwirkung: Zwei Verlustverrechnungen, die nie eine Transaktion waren, tragen im Frontmatter keine Steuern mehr; eine davon ist jetzt als `Document` klassifiziert. Die Finanzdaten sind davon nicht betroffen.
- Damit ist der Punkt zu den acht `amount_mismatch`-Transaktionen unter „Bekannte Lücken“ erledigt.
