# PROJ-178: Design – Kurs-Service

## Überblick
Ein neuer Python/FastAPI-Dienst `alice-quote-service` (Ordner `docker/compose/tools/alice-quote-service/`, Port 8028). Er liegt in `tools/`, weil er ein Werkzeug für andere Dienste ist (zuerst die Finanz-API PROJ-174, später ggf. der Agent) und keine Quellen verarbeitet. Die Factory hatte ihn unter `etl/` angelegt; vor dem ersten Deploy verschoben (2026-12-27). Er hängt nur am Docker-Netz `backend` (kein `frontend`, kein veröffentlichter Port, keine nginx-Route). Dauerhafte Daten liegen in der vorhandenen PostgreSQL (Schema `alice`), keine neue Datenbank-Software. Aufrufer brauchen kein Token (Entscheid der Spec: nur intern).

## Aufbau (`app/`)
| Datei | Aufgabe |
|---|---|
| `main.py` | HTTP-Schnittstelle, Eingabeprüfung (400 mit `{"error": code}`), Health |
| `isin.py` | ISIN-Prüfung (Aufbau und Prüfziffer) |
| `service.py` | gesamte Ablaufsteuerung: Zwischenspeicher, Rückfall auf letzten Kurs, Wartezeit nach Fehlern, Bündelung gleichzeitiger Aufrufe, Begrenzung auf 10 parallele Anbieter-Aufrufe, Gesamtfrist 6 s, Schlusskurs-Regel |
| `store.py` | Speicher: `PgStore` (asyncpg, schluckt Datenbankfehler → EC-2) und `MemoryStore` (Tests) |
| `models.py` | neutrale Datentypen (`Quote`, `Series`, Fehlerklassen) |
| `providers/base.py` | Schnittstelle des Anbieter-Bausteins |
| `providers/ing.py` | **einziger** Ort mit Adressen, Parametern und Feldnamen der ING |
| `providers/__init__.py` | wählt den Baustein nach `QUOTE_PROVIDER` |

## Anbieter-Baustein (AK-20, AK-21)
```
class Provider:
    name: str
    async def current(isin) -> Quote     # roh: price/currency dürfen None sein
    async def series(isin) -> Series     # currency (oder None) + [(date, price)] aufsteigend
```
Fehler: `UnknownIsin` (404), `ProviderUnavailable(cause)` (Timeout, Netz, 5xx, 429, unlesbar/geändertes Format). Der Baustein überträgt nur die ISIN (AK-19) und kennt den Zeitlimit von 5 s je Aufruf. Prüfung, ob Kurs > 0 und Währung vorhanden sind, macht der neutrale `service.py` (AK-7), damit sie für jeden Anbieter gleich gilt. Die ING-Besonderheiten (Währung aus verschlüsselter Kennung über `currencyId`-Tabelle, Kurstag in Europe/Berlin) stehen nur in `providers/ing.py`. Ein Ersatz-Anbieter im Test ist ein Objekt mit denselben zwei Methoden.

## Schnittstelle
Alle Beträge als JSON-Zeichenkette (exakte Dezimalzahl, `Decimal`), Zeitpunkte ISO 8601 mit Zeitzone.

**`POST /quotes/current`** Body `{"isins": ["DE0007164600", …]}` (1–100). Antwort `{"quotes": [ … ]}`, ein Eintrag je (deduplizierter) ISIN in Eingabereihenfolge:
`{isin, status: "ok"|"no_price", price, currency, quoted_at, change_abs, change_pct, name, source, stale, reason}`; bei `no_price` sind Kursfelder `null`, `reason` ∈ `unknown_isin | no_price | provider_unavailable`.

**`POST /quotes/close`** Body `{"isins": […], "dates": ["2025-12-31", …]}` (1–50 Stichtage, alle < heute in Europe/Berlin). Antwort `{"quotes": [{isin, date, status, price, currency, price_date, source, reason}]}`, ein Eintrag je ISIN × Stichtag.

**`GET /health`** statisch `{"status":"ok"}`, unabhängig von Anbieter und Datenbank (AK-24).

Fehler 400 `{"error": …}`: `invalid_request` (kein JSON/falsche Form), `invalid_isin`, `invalid_isin_count` (0 oder >100), `invalid_date`, `invalid_date_count` (0 oder >50), `date_not_in_past`. Anbieter wird dabei nie aufgerufen. Teilfehler sind immer 200 (EC-5).

## Ablauf aktuelle Kurse
1. Gespeicherter Kurs jünger als 15 min (`fetched_at`) → direkt ausgeben (AK-2), `stale=false`.
2. Läuft für die ISIN eine Wartezeit (60 s nach Fehler, nur im Arbeitsspeicher) → kein Anbieter-Aufruf, Ergebnis nach Rückfall (3).
3. Sonst Anbieter-Aufruf: ein gemeinsamer Aufruf je ISIN für alle gleichzeitigen Anfragen (Single-Flight), global höchstens 10 gleichzeitig (Semaphore), Erfolg → speichern.
4. Rückfall bei Fehler/ungültigem Wert: gespeicherter Kurs mit ursprünglichem Zeitpunkt und `stale=true` (auch nach Neustart, da in Postgres, AK-4, EC-4); sonst „kein Kurs“ mit `provider_unavailable` / `unknown_isin` / `no_price`.
5. Gesamtfrist 6 s je Anfrage (`asyncio.wait`, ohne die gemeinsamen Aufrufe abzubrechen): was bis dahin fehlt, geht in den Rückfall (AK-16).

## Ablauf Schlusskurse
- Je ISIN × Stichtag zuerst im Speicher: `price` gilt dauerhaft (AK-12); `no_price`/`unknown_isin` gelten 24 h (AK-14); `provider_unavailable` wird nie gespeichert.
- Fehlende Stichtage einer ISIN → **ein** Serien-Abruf (Single-Flight, AK-13). Je Stichtag: jüngster Kurstag ≤ Stichtag und ≥ Stichtag − 10 Kalendertage, Kurs nach dem Stichtag nie (AK-9–11). Währung unbekannt → `no_price`, EUR wird nie unterstellt (AK-15). 404 → `unknown_isin`. Anbieterfehler / Wartezeit / Frist → `provider_unavailable`.

## Datenmodell (`sql/init-schema.sql`, Abschnitt 29 + Migration `2026-12-27_PROJ-178_quotes.sql`)
- `alice.quote_current`: `isin` PK, `price NUMERIC`, `currency`, `quoted_at TIMESTAMPTZ`, `change_abs`, `change_pct`, `name`, `source`, `fetched_at`.
- `alice.quote_close`: PK (`isin`, `quote_date`), `status` (`price`/`no_price`/`unknown_isin`), `price`, `currency`, `price_date`, `source`, `checked_at`.
- Row Level Security wie die übrigen Tabellen (Policies `USING (TRUE)`; der Dienst ist der einzige Nutzer, keine Nutzerdaten).

## Betrieb
- `compose.yml`: Netz `backend`, Healthcheck auf `/health`, kein `ports`, Eintrag `tools/alice-quote-service` im `STACKS` des Makefiles (→ `make up`, AK-25).
- Umgebung: `POSTGRES_DSN`, `QUOTE_PROVIDER` (Standard `ing`), `QUOTE_PROVIDER_BASE_URL` (Standard: ING-Adresse im Baustein), optional `QUOTE_CACHE_SECONDS`, `QUOTE_BACKOFF_SECONDS`.
- Log: je Anbieterfehler eine Zeile `provider error isin=… cause=…` (WARNING).

## Tests
Nur gegen Attrappen: ein Fake-Anbieter (Objekt) für Ablauf und Austauschbarkeit (AK-21), `httpx.MockTransport` für den ING-Baustein, Postgres-Integrationstest über `TEST_POSTGRES_DSN`, Test über den Quellcode (AK-20) und über `compose.yml`/nginx (AK-23), Container-Rauchtest.

## Annahmen
- Preise als Zeichenketten statt Zahlen, damit nichts über Gleitkomma läuft.
- Der Arbeitsspeicher-Cache entfällt: der 15-Minuten-Zwischenspeicher ist die Postgres-Zeile `quote_current` (ein Speicher, überlebt Neustart). Ist die Datenbank weg, fragt der Dienst den Anbieter direkt (EC-2).
- ISINs werden in Großbuchstaben normalisiert.

## Erweiterung: Ausweichen auf andere Handelsplätze (AK-28 bis AK-35)
Keine Schemaänderung, keine Änderung der Schnittstelle oder des Speichers.
- **Baustein:** `series(isin, venue=None)` bekommt optional einen neutralen `Venue` (undurchsichtige `ref`, Name, Währung, `is_default`). Neu und optional: `venues(isin)` liefert alle Handelsplätze in der Reihenfolge des Anbieters. Ein Anbieter mit nur einer Kursreihe definiert `venues` nicht (AK-34). ING: `/components/exchanges/<ISIN>` und `/charts/shm/…?exchangeId&currencyId`; übertragen werden nur vom Anbieter vergebene Kennungen (AK-19).
- **Ablauf (`service.py`):** Erst die Reihe des Standard-Handelsplatzes (ein Abruf je ISIN). Nur für Stichtage ohne Kurs nach AK-10 (und nur bei bekannter Währung) wird `venues` geholt und werden die übrigen Handelsplätze **derselben Währung** je einmal abgerufen (AK-29, AK-31, AK-13). Je Stichtag gewinnt der jüngste Kurstag ≤ Stichtag (≤ 10 Tage), bei Gleichstand der vordere Handelsplatz (AK-30, AK-32). Treffer wird wie jeder Schlusskurs dauerhaft gespeichert, im Log steht `fallback venue isin=… date=… venue=…` (AK-28).
- **Fehler:** Scheitert die Handelsplatzliste oder ein Handelsplatz und es findet sich für den Stichtag kein Kurs, ist das Ergebnis `provider_unavailable` und wird nicht gespeichert (AK-33, EC-8); leere Liste → `no_price`. Die Begrenzung auf 10 gleichzeitige Aufrufe gilt jetzt je Anbieter-Aufruf (`_call`), nicht mehr je Ablauf, damit verschachtelte Abrufe nicht blockieren.
- **EC-7/EC-9:** Die gemeinsamen Abrufe laufen nach der Frist zu Ende (nicht abgebrochen); altes `no_price` läuft nach 24 h (AK-14) von selbst ab.

## Deployment
Deployt am 2026-12-27 (PR #112, danach nach `tools/` verschoben). Migration `2026-12-27_PROJ-178_quotes.sql` eingespielt, `alice-quote-service` gebaut und gestartet, kein veröffentlichter Port. Die `.env` liegt lokal im Dienst-Ordner und kommt mit `sync-compose.sh` auf den Server.

- AK-26 (aktuelle Kurse): bestanden; alle 21 Wertpapiere der Finanzdaten haben einen aktuellen Kurs in EUR, drei Stichproben stimmen mit der ING-Webseite überein (Prüfung durch den Nutzer). Erster Abruf 0,7 s, Wiederholung aus dem Speicher.
- AK-27 (Schlusskurse 2017 bis 2025): Währung wird richtig erkannt. 22 von 189 Schlusskursen fehlen; 21 davon ohne Bestand zum jeweiligen Jahresende, einer mit Bestand (siehe unten).

**Lücke der Grundfassung (behoben):** Der ING-Baustein las nur die Kursreihe des Standard-Handelsplatzes. Für IE00B5SG8Z57 fehlen dort die Kurse vom 2025-10-30 bis 2026-03-18, der Schlusskurs zum 2025-12-31 war deshalb `no_price`.

### Erweiterung (AK-28 bis AK-35)
Deployt am 2026-12-27 (PR #115), nur `alice-quote-service` neu gebaut, keine Migration.

- AK-35: bestanden, geprüft mit dem neuen Code im Container gegen die echte ING, aber mit einem Speicher nur im Arbeitsspeicher. Für jedes Wertpapier mit Bestand an einem Jahresende seit 2017 (laut Finanzdaten) gibt es einen Schlusskurs. Alle 167 schon vorhandenen Kurse wurden identisch neu ermittelt, der Speicher blieb unverändert. Das angenommene Format von `/components/exchanges/` ist damit bestätigt.
- Von den 22 fehlenden Schlusskursen sind 9 jetzt vorhanden, darunter der mit Bestand (IE00B5SG8Z57 zum 2025-12-31: 13,588 EUR, Kurstag 2025-12-30). 13 fehlen weiter, alle ohne Bestand zum Stichtag.
- Der laufende Dienst liefert das vor dem Deploy gespeicherte `no_price` noch bis 2026-12-28 11:19 UTC und ermittelt es danach bei der nächsten Anfrage neu (EC-9).
