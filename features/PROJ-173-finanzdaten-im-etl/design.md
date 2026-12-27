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
