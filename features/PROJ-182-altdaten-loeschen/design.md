# PROJ-182: Design – Altdaten löschen

## Überblick
Drei Teile: (1) Dienste und Schema verlieren jeden Bezug zu den Altdaten, (2) ein Skript `scripts/cleanup-legacy-data.py` sichert und löscht, (3) die Deploy-Schritte führen den Menschen in fester Reihenfolge. Kein neuer Dienst, kein neuer Container.

## 1. Vorarbeit in Diensten und Schema
- **alice-image-processing:** Die Ortsübernahme aus der Collection `Image` ist ausgebaut (`OldWeaviate`, `WeaviateUnavailable`, Helfer für Hash, Position, Ländernamen, `IMAGE_LOCATION_TAKEOVER`, `WEAVIATE_URL`, `IMAGE_WEAVIATE_*`, Abhängigkeit `Babel`, Netz-/Compose-Hinweise). Der Ort kommt immer direkt von Geoapify; Tageslimit, Rate und Wiederholungen sind unverändert. Die nicht mehr benutzte Umgebungsvariable in der echten `.env` stört nicht.
- **Weaviate-Schemas:** `schemas/{document,invoice,bank-statement,bank-transaction,contract,security-settlement,email,image}.json` entfernt, `scripts/init-weaviate-schema.sh` legt nur noch die fünf bleibenden Collections an.
- **Datenbank:** `suggested_type`, `sort_order` und der Index auf `sort_order` fehlen in `sql/init-schema.sql`; Migration `sql/migrations/2026-12-30_PROJ-182_drop_legacy_columns.sql` (idempotent, eine Transaktion).
- **alice-dms-folder-api:** las und schrieb die Spalten schon vorher nicht (PROJ-139); nur Kommentar und Test angepasst (alter Browser-Tab schickt `suggested_type` → wird ignoriert).
- Redis-Präfix `alice:dms:` wurde im Code schon nicht mehr benutzt (Suche über Dienste, Skripte, Frontend: keine Treffer außer dem Löschskript).

## 2. Das Skript `scripts/cleanup-legacy-data.py`
Python 3 ohne Zusatzpakete; benutzt `psql`, `pg_dump`, `pg_restore` (Kommandozeilen per `LEGACY_PSQL` usw. austauschbar, z. B. `docker exec -i postgres psql -U user`), ein kleines RESP-Modul für Redis, `urllib` für Weaviate und die `docker`-CLI. Adressen und Pfade sind Umgebungsvariablen (Liste im Kopf der Datei), Zugangsdaten kommen aus der Umgebung und werden nie ausgegeben.

Aufrufe:
- `backup --target DIR` · `verify --target DIR [--restore-test]`
- ohne Argumente: **Probelauf** über alle Bereiche
- `--delete --area <bereich> [--area …] [--backup DIR]`: löscht genau diese Bereiche. `--delete` ohne Bereich ist ein Fehler, Bereich ohne `--delete` bleibt Probelauf.

Bereiche und feste Listen (nur diese Namen werden je gelöscht, alles andere heißt „unbekannt"):
| Bereich | Löscht | Prüft vorher |
|---|---|---|
| `weaviate` | 8 Collections per `DELETE /v1/schema/<Name>` | Schema lesen; Zähler per Aggregate |
| `redis` | `alice:dms:*` per `SCAN` (1000er Pakete) + `UNLINK` | nie `KEYS`/`FLUSH` |
| `columns` | 2 Spalten + Index | – |
| `databases` | `n8nmemory`, `finance`, `kanboard`, Rolle `kanboard` (nicht `n8n`, EC-5) | gültige Sicherung; keine Verbindung auf die Datenbanken/den Nutzer (`pg_stat_activity`) |
| `folders` | `<warm>/n8n`, `<warm>/kanboard` | gültige Sicherung; kein Container bindet den Ordner oder einen Unterordner ein; alle Dateien in `n8n/inbox` per SHA-256 in `alice.sources.hash` bekannt; Rechte |
| `thumbnails` | `<warm>/documents/thumbnails` | kein Container bindet ihn ein; Rechte |
| `images` | `n8nio/n8n`, `kanboard/kanboard` | kein Container (auch gestoppt) benutzt das Image |

Ablauf `clean`: (1) alle gewählten Bereiche **nur lesen** und anzeigen (Anzahl, Größe, Unbekanntes, Hinweise), (2) alle Abbruchgründe aller gewählten Bereiche sammeln (Sicherung, Verbindungen, Container, unbekannte Eingangsdateien, fehlende Rechte), (3) gibt es einen, bricht der Lauf ab, **bevor** irgendetwas gelöscht wird (EC-4), (4) sonst Bereich für Bereich löschen und danach neu lesen; Exit 0 nur, wenn nichts übrig ist (AK-21). Ist ein Bereich leer: „nichts zu tun" (AK-20, wiederholbar nach Abbruch, EC-1). Nicht erreichbare Systeme sind ein Fehler (Exit 1), nie „leer" (EC-2). Der Probelauf zeigt die Abbruchgründe als „würde abbrechen wegen".

Ein Container, der nur einen **übergeordneten** Ordner einbindet (z. B. `/srv/warm`), zählt nicht als Einbindung; sonst wäre der Bereich nie löschbar.

Sicherung:
- Ziel darf nicht in einem überwachten Ordner (`alice.dms_watched_folders`) und nicht in den zu löschenden Ordnern liegen, muss leer oder neu sein, beschreibbar und genug Platz haben – alles **vor** dem ersten Schreiben (AK-9, EC-3).
- `db-<name>.dump` (`pg_dump -Fc`, komprimiert, `--no-owner --no-acl`), `folder-n8n.tar.gz` ohne `n8n/cache` und `n8n/data/config` (AK-11), `folder-kanboard.tar.gz`.
- Dann Prüfung: Prüfsummen, Archive lesbar (`tarfile`, `pg_restore --list`), Ausschlüsse fehlen wirklich, Rechte, und **Probe-Einspielen** jeder Datenbank in eine temporäre leere Datenbank mit Vergleich von Tabellen und Zeilenzahlen (AK-8). Erst danach entstehen `SHA256SUMS` und zuletzt `MANIFEST.json` (Name, Größe, Prüfsumme, Zeilenzahlen). Ohne `MANIFEST.json` gilt keine Sicherung als vorhanden; bei jedem Fehler wird alles Geschriebene entfernt.
- Ordner `0700`, Dateien `0600` (AK-10).
- Beim Löschen prüft das Skript die Sicherung erneut (Prüfsummen, Lesbarkeit; ohne Probe-Einspielen).

## 3. Tests
`scripts/tests/test_cleanup_legacy_data.py` gegen Wegwerf-PostgreSQL/Redis/Weaviate und temporäre Ordner; Docker ist ein Fake-Programm. Sie laufen nicht in `scripts/test-services.sh` (geschützt, nur Dienste) und nicht in `.factory/setup.json`; ohne `TEST_*`-Variablen werden sie übersprungen. Aufruf steht in der Datei.

## Abweichungen von der Spec
Keine. Annahmen: Der „n8n-Eingangsordner" ist `<warm>/n8n/inbox`; Hashes in `alice.sources.hash` mit oder ohne Präfix `sha256:`.

## Implementierungsnotizen
Siehe `qa-report.md` für die Testergebnisse.

## Deployment
Deployt am 2026-12-30 (PR #137). Dienste aktualisiert, Sicherung angelegt und geprüft, alle sieben Bereiche gelöscht (Löschen durch den Nutzer). Der abschließende Probelauf meldet überall „nichts zu tun“.

**Abweichungen vom Plan**
- Die Spalten-Migration lief nicht einzeln, der Bereich `columns` hat sie ersetzt.
- Skript nur mit `sudo` nutzbar: Viele Ordner gehören anderen Nutzern, und auch `backup` verlangt Schreibrechte auf die zu sichernden Ordner (`tree_stats` prüft R/W/X), obwohl Lesen genügen würde.
- `/srv/warm/n8n` war ein eigenes ZFS-Dataset. `shutil.rmtree` leerte es und brach am Mountpunkt mit `Device or resource busy` ab, ohne verständliche Meldung. Das leere Dataset wurde von Hand entfernt, danach lief der Rest durch. Das Dataset `/srv/warm/documents` bleibt leer stehen (nicht im Umfang).

**Live-Tests**
- **AK-25 bestanden:** Der Probelauf nannte nur die Bestände aus „Umfang der Löschung“, nichts Unbekanntes.
- **AK-26 bestanden:** Neue Fotos bekommen ihren Ort direkt von Geoapify, vor dem Löschen (85) und danach (242 neue Fotos am selben Tag, bei der Prüfung noch in Arbeit, ohne Fehler). Im Index sind sie auffindbar.
- **AK-27 bestanden** (Test durch den Nutzer): Chat, Finanzen, DMS-Ordner, ETL-Status und Vorschaubilder funktionieren; neue NAS-Dateien und eine neue Mail durchlaufen den ETL.
- **Befund, nicht durch PROJ-182 verursacht:** Die Bildsuche findet „Mogán“, aber nicht „Mogan“ als Ort. `word_forms` in `alice-search-tools` bildet nur Umlaute, ß und é/è zurück, keine anderen Akzente (á, ó, ñ …).
- **AK-28 bestanden** (geprüft 2026-12-31): Weiterhin nur die fünf aktuellen Collections (`AliceMemory`, `DocumentChunk`, `EmailChunk`, `HAIntent`, `ImageChunk`) und 0 `alice:dms:`-Schlüssel; der Probelauf meldet in allen sieben Bereichen „nichts zu tun“.
