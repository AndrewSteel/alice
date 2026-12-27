# PROJ-174: Design – Finanz-API als Service

## Überblick
Neuer Python/FastAPI-Dienst `alice-finance-api` (Ordner `docker/compose/tools/alice-finance-api/`, Port 8029). Er liegt in `tools/` (wie `alice-calendar`, `alice-lists`), weil ihn später auch der Agent als Werkzeug nutzt; er verarbeitet keine Quellen (`etl/`). Er liest nur: die Tabellen `fin_depots`, `fin_instruments`, `fin_transactions`, `fin_fees`, `fin_taxes` (PROJ-173) und fragt Kurse beim `alice-quote-service` (PROJ-178, `POST /quotes/current`, `POST /quotes/close`, Netz `backend`). Keine Schemaänderung, nichts wird gespeichert; jede Abfrage rechnet neu.

## Aufbau (`app/`)
| Datei | Aufgabe |
|---|---|
| `main.py` | HTTP-Schnittstelle, Fehlerform `{"error": code}`, Health |
| `auth.py` | JWT RS256 (öffentlicher Schlüssel), liefert Rolle; 401 / 403 |
| `repo.py` | lesender Zugriff auf Postgres in **einer** Transaktion (`READ ONLY`, `REPEATABLE READ`) → einheitlicher Datenstand (EC-7) |
| `calc.py` | gesamte Rechnung (FIFO, Werte, Jahreswerte) mit `Decimal`, rein, ohne I/O |
| `quotes.py` | Client zum Kurs-Service, Gesamtfrist 7 s, jeder Fehler = „kein Kurs“ |
| `render.py` | Ausgabeformat: Rundung, Zeichenketten |

## Schnittstelle
Alle Aufrufe `GET`, Header `Authorization: Bearer <JWT>`. nginx: `/api/finance/…` → `/finance/…` am Dienst. Beträge, Prozentwerte, Stückzahlen und Kurse sind JSON-**Zeichenketten** (exakte Dezimalzahl: Beträge und Prozent mit 2 Nachkommastellen, Stückzahlen und Kurse ungerundet), fehlende Werte `null`.

| Pfad | Inhalt |
|---|---|
| `GET /finance/depots` | `{depots: [Depot…], total: Summe}` |
| `GET /finance/depots/{depot_id}/positions` | `{depot: Depot, positions: [Position…]}` |
| `GET /finance/depots/{depot_id}/instruments/{isin}` | `{position: Position, transactions: [Transaktion…]}` (neueste zuerst) |
| `GET /finance/years` | Jahreswerte aller Depots |
| `GET /finance/depots/{depot_id}/years` | Jahreswerte eines Depots |
| `GET /finance/depots/{depot_id}/instruments/{isin}/years` | Jahreswerte eines Wertpapiers im Depot |
| `GET /health` | `{"status":"ok"}`, unabhängig von DB und Kurs-Service |

`depot_id` ist die ganze Zahl `fin_depots.id` (Kennung; ein Neuaufbau kann sie ändern → 404, EC-8). `isin` 12 Zeichen `[A-Z0-9]`, Groß-/Kleinschreibung egal.

**Fehler** (nur `{"error": code}`): 401 `unauthorized`, 403 `forbidden`, 400 `invalid_id`, 404 `depot_not_found`, 404 `instrument_not_found`, 404 `not_found` (unbekannter Pfad), 405 `method_not_allowed`, 503 `database_unavailable`, 500 `internal_error`. Reihenfolge: erst Anmeldung, dann Rolle, dann Kennung, dann Datenbank.

### Werte („Werte“-Block, in Depot, Position und Summe gleich benannt)
`cost_basis` Einstandswert · `current_value` · `book_gain` · `book_gain_pct` · `realized_gain` · `dividends` · `fees` · `taxes` · `total_result_before_tax` · `total_result_after_tax` · `incomplete` (bool) · `amount_mismatch_count`.

- **Position** zusätzlich: `isin`, `wkn`, `name`, `quantity`, `closed` (Bestand 0), `price`, `price_currency`, `price_at`, `price_change_abs`, `price_change_pct`, `price_stale`, `uncovered_quantity` (Summe ungedeckter Stücke), `valued` (false bei Bestand > 0 ohne Kurs).
- **Depot / Summe** zusätzlich: Depot `id`, `bank`, `depot_number`, `account_holder`; `positions_count`, `unvalued_count`, `stale_count`, `incomplete_count` (Anzahl betroffener Positionen). `current_value`, `book_gain` und `book_gain_pct` rechnen nur mit bewerteten Positionen (Prozent = Buchgewinn / Einstand der bewerteten Positionen, aus den Summen); `total_result_*` ist `null`, sobald `unvalued_count > 0`.
- **Transaktion:** `id`, `action`, `trade_date`, `value_date`, `quantity`, `price`, `price_currency`, `gross_amount`, `gross_currency`, `exchange_rate`, `exchange_rate_currency`, `dividend_per_unit`, `dividend_currency`, `exchange`, `order_number`, `fees` (Liste `type`, `amount`, `currency`), `fees_total`, `taxes` (Liste `type`, `rate`, `amount`, `currency`), `taxes_total`, `document_id` (Quell-ID), `duplicate` + `duplicate_of`, `cancelled` + `cancelled_by` / `cancels` (Verweise auf die Gegenstück-Transaktion), `cancellation_unmatched`, `amount_mismatch` + `amount_difference`, `counted` (zählt in den Werten).
- **Jahreswerte:** `{years: [Jahr…], total: Werte über alle Jahre}`, ein Eintrag je Kalenderjahr lückenlos vom ersten Handelsjahr des Umfangs bis zum laufenden Jahr (Europe/Berlin): `year`, `provisional` (laufendes Jahr), `buys`, `reinvestments`, `sales`, `realized_gain`, `dividends`, `fees`, `taxes`, `realized_result_before_tax` / `_after_tax`, `portfolio_value` (Depotwert am Jahresende), `cost_basis`, `book_gain`, `total_result_before_tax` / `_after_tax`, `incomplete`, `incomplete_count`, `unvalued_count`. Das `total` enthält die Summen von `realized_gain`, `dividends`, `fees`, `taxes` und `total_result_*` (null, wenn ein Jahr null ist).

## Rechnung (`calc.py`)
1. Je (Depot, ISIN) die **aktiven** Transaktionen (`duplicate_of IS NULL AND NOT cancelled AND NOT cancellation_unmatched`, Aktion ≠ `cancellation`), sortiert nach `trade_date`, dann Zugänge (`buy`, `reinvest`) vor Abgängen, dann `captured`, dann `id`.
2. FIFO-Warteschlange von Posten (Stück, Einstand). `buy`/`reinvest`: Einstand = Brutto + Gebühren. `sell`: verbraucht die ältesten Posten; gedeckte Stücke `c`, ungedeckte `u`; realisierter Gewinn = (Brutto − Gebühren) · c/Stück − Einstand der verbrauchten Posten; `u` summiert sich zu `uncovered_quantity`, Bestand nie < 0, ein späterer Kauf beginnt neu (EC-6). `dividend`: Ausschüttung = Brutto. `advance_lump_sum`: nur Steuern/Gebühren.
3. Gebühren und Steuern je Transaktion = Summe der Zeilen aus `fin_fees` / `fin_taxes` (keine Zeile → 0, EC-10); Beträge gelten als EUR.
4. Positionswerte und Summen nach den Rechenregeln der Spec; `amount_mismatch_count` zählt alle Transaktionen mit Merker (auch nicht aktive), ohne Wirkung auf die Rechnung.
5. **Jahreswerte:** pro Position wird der Stand (Bestand, Einstand) nach jedem Handelsjahr festgehalten. Bewegungswerte nach `trade_date`. Depotwert Jahresende = Bestand × Schlusskurs (31.12.); im laufenden Jahr der aktuelle Kurs. Gesamtergebnis(Jahr) = realisiertes Ergebnis + Buchgewinn(Ende Jahr) − Buchgewinn(Ende Vorjahr); `null`, wenn in diesem oder dem Vorjahr ein Bestand ohne Kurs war. `incomplete` ab dem Jahr des ersten ungedeckten Verkaufs einer Position.
6. Alles wird in `Decimal` gerechnet und erst in `render.py` gerundet (kaufmännisch, `ROUND_HALF_UP`).

## Kurse (`quotes.py`)
- Ein gesammelter Aufruf `POST /quotes/current` mit den ISINs **mit Bestand** des Umfangs (in Blöcken zu 100, parallel). Für Jahreswerte zusätzlich `POST /quotes/close` mit den ISINs, die an einem Jahresende Bestand hatten, und den vergangenen Jahresenden (Blöcke 100 ISINs / 50 Stichtage).
- Gesamtfrist 7 s für alle Kursaufrufe zusammen (`asyncio.wait`), danach gilt alles Fehlende als „kein Kurs“; die API antwortet also nach spätestens ~8 s mit 200 (AK-14). Fehler, Nicht-200, unlesbare Antwort, Währung ≠ EUR, Preis ≤ 0 → kein Kurs.
- `stale` des Kurs-Service wird weitergegeben, die Rechnung nutzt den Kurs trotzdem.

## Anmeldung
RS256 mit `JWT_PUBLIC_KEY_PATH`, Signatur und Ablauf (`exp`) werden geprüft; Rolle aus dem Token-Feld `role`. `admin` und `haushalt` dürfen, alles andere (auch `guest`, fehlende Rolle) → 403. Der Dienst startet nicht ohne lesbaren Schlüssel (wie `alice-session-api`). Logs: nur Methode, Pfad ohne Kennungswerte-Inhalt, Statuscode und Dauer; nie Beträge, Inhaber, Depotnummern, Tokens (AK-31). Die Datenbankverbindung läuft mit `default_transaction_read_only`, jede Abfrage in einer `READ ONLY`-Transaktion (AK-32).

## Betrieb
- `compose.yml`: Netze `backend` und `automation` (nginx erreicht den Dienst wie `alice-session-api` über `automation`), Schlüssel `/srv/warm/alice/keys/jwt_public.pem` read-only, Healthcheck `/health`, Eintrag `tools/alice-finance-api` im `STACKS` des Makefiles (→ `make up`).
- nginx: `location ^~ /api/finance/` mit CORS (`GET, OPTIONS`) wie die übrigen API-Locations, `rewrite ^/api(.*)$ $1`, `proxy_pass http://alice-finance-api:8029`, `proxy_read_timeout 15s`. Die Webhooks der alten App (`/api/webhook/`) bleiben unverändert.
- Umgebung: `POSTGRES_DSN`, `JWT_PUBLIC_KEY_PATH`, `QUOTE_SERVICE_URL` (Standard `http://alice-quote-service:8028`).

## Tests
Unit-Tests der Rechnung (jedes Beispiel der Spec AK-1 bis AK-26 mit erfundenen Zahlen), API-Tests mit Attrappe für DB-Zugriff und Kurs-Service, Integrationstest gegen Wegwerf-Postgres (`TEST_POSTGRES_DSN`), Test auf Compose/nginx/Makefile, Container-Rauchtest. Testdaten sind erfunden.

## Annahmen
- Depot-Kennung = `fin_depots.id`; Dienst-Ordner in `tools/`.
- Beträge sind laut Spec EUR; die Währungsspalten werden nur durchgereicht, nicht umgerechnet.
- Zeichenketten statt JSON-Zahlen für Dezimalwerte (wie der Kurs-Service).
- Der Prozentwert des Buchgewinns bezieht sich auf den Einstand der bewerteten Positionen.

## Deployment

**Datum:** 2026-12-27 (PR #116): Compose-Sync, `.env`, Image gebaut, nginx neu geladen. Container healthy, Logs sauber.

**Live-Tests** (Rechnung des Dienstes im Container auf den echten Daten, HTTP über die produktive Adresse):

| AK | Ergebnis |
|---|---|
| AK-36 | bestanden (Nutzer, 2026-12-27): Einstandswerte zum 2025-10-05 mit den Bestandsseiten der Bank verglichen |
| AK-37 | bestanden: die Position mit Verkauf ohne Zugang trägt `incomplete`, keine Position hat einen negativen Bestand |
| AK-38 | bestanden (Nutzer, 2026-12-27): Stichprobe gegen den Depotauszug stimmt; alle Jahresendwerte vorhanden bis auf eine Position zum 31.12.2025 (gespeichertes `no_price` im Kurs-Service aus der Zeit vor dem Handelsplatz-Ausweichen, erneuert sich ab 2026-12-28 11:19 UTC) |
| AK-39 | bestanden: alle sechs Abfragen ohne Anmeldung und eine mit ungültigem Token → 401 |

**Befund zu den Daten (nicht zur API):** Zwei Dateien mit unlesbarem Text (wirre Zeichen) wurden als Wertpapierabrechnung klassifiziert; das LLM hat Depot, Inhaber und Transaktionen dazu erfunden. Sie zählten in der Gesamtsumme mit. Die Dateien sind am 2026-12-27 gelöscht, die Datensätze verschwinden mit dem nächsten Nachtlauf (noch zu prüfen).
