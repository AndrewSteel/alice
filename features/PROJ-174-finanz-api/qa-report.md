# PROJ-174: QA-Bericht – Finanz-API als Service

**Stand:** 2026-12-27 · **Ergebnis:** bestanden, keine kritischen oder hohen Fehler

## Durchgeführt
- `scripts/test-services.sh alice-finance-api`: 55 Tests grün (Rechnung, API, Kurs-Client, Struktur, Integration gegen Wegwerf-Postgres mit echten `fin_*`-Zeilen und schreibgeschützter Verbindung).
- `scripts/test-containers.sh alice-finance-api`: Image gebaut, Healthcheck grün, Rauchtest grün (401, 403, 200, 400, 404, 405).
- Testdaten sind erfunden; der Kurs-Service ist durch Attrappen ersetzt.

## Akzeptanzkriterien
| AK | Ergebnis | Nachweis |
|---|---|---|
| AK-1 bis AK-9 | ✅ | `test_calc.py` (Beispielzahlen der Spec: 8.335,50; 173,00; 45,00 / 7,44 %; 218,00; 258,00 / 251,00) |
| AK-10 bis AK-12 | ✅ | `test_ak10`, `test_ak11`, `test_ak12`, `test_ec6` |
| AK-13 bis AK-16 | ✅ | `test_ak13` bis `test_ak16`, `test_quotes_client.py` (Frist, Fehler, Währung ≠ EUR, gebündelter Aufruf) |
| AK-17 bis AK-20 | ✅ | `test_ak17_ak18`, `test_ak19`, `test_ak20` |
| AK-21 bis AK-26 | ✅ | `test_ak21` bis `test_ak26` (Jahreswerte 100,00 / 150,00; Summe über Jahre = Gesamtwert) |
| AK-27 bis AK-32 | ✅ | `test_api.py`, `test_connection_is_read_only`, Logtest ohne Beträge/Inhaber/Tokens |
| AK-33, AK-34 | ✅ | `test_structure.py` (nginx-Location mit CORS, Makefile `STACKS`); nginx selbst nicht gestartet |
| AK-35 | ✅ | `test_ak35_performance_2000_transactions` (5 Depots, 100 Wertpapiere, 2.000 Transaktionen, < 1 s) |
| AK-36 bis AK-39 | ⏳ | Live-Tests nach dem Deploy, nicht live geprüft |

## Edge Cases
EC-1 bis EC-6, EC-10 getestet; EC-2 (503 `database_unavailable`) getestet; EC-7 durch eine `REPEATABLE READ`-Transaktion je Abfrage umgesetzt; EC-8 über 404; EC-9 nicht erkennbar (wie spezifiziert); EC-11 über `Europe/Berlin` (`main.today`).

## Sicherheitsprüfung
- Alle Datenbankzugriffe mit gebundenen Parametern, Verbindung `default_transaction_read_only`.
- Fehlerantworten nur `{"error": code}`; Logs ohne Beträge, Kennungen, Inhaber, Tokens.
- JWT: Signatur, `exp` Pflicht, Rolle `admin`/`haushalt`.

## Offene Punkte
- Gesamtergebnis 2025/2026 bleibt für IE00B5SG8Z57 leer, bis die Erweiterung von PROJ-178 (Ausweichen auf andere Handelsplätze) deployt ist.
