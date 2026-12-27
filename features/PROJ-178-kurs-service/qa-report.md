# PROJ-178: QA-Bericht – Kurs-Service

**Stand:** 2026-12-27 · Ergebnis: **bestanden** (keine kritischen/hohen Fehler)

## Durchgeführt
- `scripts/test-services.sh alice-quote-service`: 53 Tests grün (Ablauf gegen Fake-Anbieter, ING-Baustein gegen `httpx.MockTransport`, Schnittstelle über ASGI, PgStore gegen Wegwerf-Postgres, Quellcode-/Compose-Prüfungen).
- `scripts/test-containers.sh alice-quote-service`: Image gebaut, Healthcheck grün, Rauchtest (Health, 400 bei ungültiger ISIN und künftigem Stichtag) grün.
- Schema: `sql/init-schema.sql` startet fehlerfrei in der Test-Datenbank; die Migration lief zweimal ohne Fehler.
- Nie gegen die echte ING-Schnittstelle getestet.

## Akzeptanzkriterien
| AK | Ergebnis | Nachweis |
|---|---|---|
| 1–8 | ✅ | `tests/test_current.py` (Felder, 15-min-Speicher, veraltet, Neustart, `provider_unavailable`, `unknown_isin`, ungültige Werte, Fremdwährung) |
| 9–15 | ✅ | `tests/test_close.py` (Kurstag, 10-Tage-Regel, nie nach Stichtag, dauerhaft nach Neustart, eine Serie je ISIN, 24 h für `no_price`/`unknown_isin`, Währung nie unterstellt) |
| 16–18 | ✅ | Frist per Hang-Anbieter, 60-s-Wartezeit, Single-Flight, höchstens 10 gleichzeitig (Fristwert in Tests verkürzt, Standard 6 s) |
| 19 | ✅ | `test_ing.py`: nur ISIN als Parameter, kein Body |
| 20, 21 | ✅ | `test_structure.py` (ING-Begriffe nur in `providers/ing.py`); Tests laufen mit Fake-Anbieter ohne Änderung an Schnittstelle/Speicher/Ablauf |
| 22 | ✅ | `test_api.py` (12 Fälle, Anbieter nie aufgerufen) |
| 23 | ✅ | `test_structure.py`: kein `ports`, kein `frontend`-Netz, keine nginx-Route |
| 24 | ✅ | Health statisch; Logzeile `provider error isin=… cause=…` getestet |
| 25 | ✅ | Eintrag im Makefile `STACKS` |
| 26, 27 | ⏳ | Live-Tests nach Deploy (Mensch) |
| EC-2 | ✅ | `test_store_pg.py`: Datenbank weg → kein Fehler 500 |

## Nicht live geprüft
Echte ING-Antworten (Format laut Spec vom 2026-12-27 nachgestellt). Insbesondere `currencySymbol` in `exchanges[]` ist als Währungskürzel angenommen; ist es etwas anderes, ergibt `series` `no_price` statt falscher Währung (AK-27 deckt das auf).

## Bekannte Grenzen
- Die Wartezeit nach Fehlern liegt im Arbeitsspeicher und endet mit einem Neustart.
- Gleichzeitige Schlusskurs-Anfragen für dieselbe ISIN mit unterschiedlichen Stichtagen teilen sich den Abruf nicht (nur gleiche Stichtagsmenge).

## Erweiterung 2026-12-27 (AK-28 bis AK-35)
- `scripts/test-services.sh alice-quote-service`: 65 Tests grün (12 neue: `tests/test_venues.py`, 2 neue in `test_ing.py`). `scripts/test-containers.sh alice-quote-service`: grün.

| AK | Ergebnis | Nachweis |
|---|---|---|
| 11, 13 (geändert) | ✅ | `test_close.py`, `test_venues.py` (Reihe je Handelsplatz höchstens einmal) |
| 19 (geändert) | ✅ | `test_ing.py`: nur ISIN, `exchangeId`, `currencyId` |
| 28–32 | ✅ | `test_venues.py` (Ausweichen, Vorrang, Gleichstand, Währung, je Stichtag, Log, dauerhaft gespeichert) |
| 33 | ✅ | `test_venues.py` (Fehler bei Treffer anderswo / ohne Treffer → `provider_unavailable`, nicht gespeichert) |
| 34 | ✅ | Fake-Anbieter mit und ohne `venues` |
| 35 | ⏳ | Live-Test nach Deploy (Mensch) |
| EC-7–9 | ✅ | `test_venues.py` |

Nicht live geprüft: Antwortformat von `/components/exchanges/` (nach Spec nachgestellt; `quotationId` letzte zwei Teile = Handelsplatz- und Währungskennung angenommen).
