# PROJ-139: Design – DMS-Ordner-API als Service

## Überblick
Ein neuer Python-Dienst `alice-dms-folder-api` (FastAPI, Port 8027) in `docker/compose/etl/alice-dms-folder-api/` ersetzt die n8n-Workflows `alice-dms-folder-api` und `alice-dms-folder-conflict-check`. Aufbau wie `alice-session-api` (PROJ-138).

**Entscheidung: eigener Container.** Der Dienst braucht NAS-Freigaben (lesend, `nas-volumes.yml`) und die Datenbank, aber weder LLM noch Redis. Ihn in `alice-agent` oder `alice-session-api` zu legen würde diese um NAS-Mounts erweitern und den Chat-Stream bzw. die Session-API an eine hängende NAS-Freigabe koppeln (EC-4). Der Dienst hat deshalb einen eigenen kleinen DB-Pool (höchstens 3 Verbindungen) und liegt in `etl/` (konfiguriert die Pipeline; von der Factory zuerst in `tools/` gelegt, am 2026-12-25 vor dem Deploy verschoben); Eintrag im `Makefile`, dadurch startet er mit `make up`. Die NAS-Freigaben kommen wie bei `alice-file-detection` per `extends` aus `nas-volumes.yml` (NAS-Konto, kein Root, gleiche zentral gepflegte Liste).

## Endpunkte (nginx rewritet `/api/dms/folders…` → `/dms/folders…`)
| Methode | Pfad | Verhalten |
|---|---|---|
| GET | `/dms/folders` | `{folders: […]}` mit `id, path, description, enabled, created_at, updated_at`, sortiert nach Pfad |
| POST | `/dms/folders` | `{path, description?}` → 201 + Ordner, aktiv |
| PUT | `/dms/folders` | `{id, path?, description?, enabled?}` → 200 + Ordner; nur gesendete Felder |
| DELETE | `/dms/folders?id=` | 204; nur der Datenbankeintrag, das NAS wird nie angefasst |
| GET | `/dms/folders/browse?path=&excludeFolderId=` | direkte Unterordner mit `conflictType` |
| GET | `/health` | 200, wenn die Datenbank erreichbar ist |

**Nicht mehr vorhanden:** Reorder-Endpunkt, `suggested_type` und `sort_order` in Antworten und Schreibzugriffen. Die Spalten bleiben in der Tabelle und werden bei `INSERT`/`UPDATE` nie angefasst (AK-31); ein altes Frontend, das `suggested_type` sendet, wird ignoriert (EC-7). Die SQL-Abfragen listen die Spalten ausdrücklich auf (kein `SELECT *`).

## Pfadlogik (`app/paths.py`, rein, ohne I/O)
- Bereinigen mit `posixpath.normpath` (löst `//`, `.`, `..`, Schlussschrägstrich auf), danach muss der Pfad `/mnt/nas` selbst oder darunter liegen (Präfix `/mnt/nas/`, deshalb ist `/mnt/nasx` außerhalb).
- Fehlercodes beim Speichern: `path_required` (leer/fehlend/kein Text), `path_too_long` (Eingabe > 500 Zeichen, die DB hat eine CHECK-Grenze), `outside_mount`, `path_is_mount`. Ein NUL-Zeichen gilt als `outside_mount`, weil PostgreSQL es sonst mit einem Fehler beantwortet.
- Sortierung: Schlüssel = Pfadabschnitte, kleingeschrieben, als Tupel (`a` < `a/x` < `a-b`). Sortiert wird im Dienst, nicht in SQL, weil die Datenbank-Kollation `-` und `/` anders einordnet.
- Konflikt: `exact` > `ancestor` (liegt unter einem erfassten) > `descendant` (enthält einen erfassten). Wie im alten Workflow nur gegen aktive Ordner, `/mnt/nas` selbst zählt nie als erfasst und hat immer `null`. Die Hinweis-*Texte* der alten API entfallen (nur Codes), die WebApp hat die Badge-Texte schon.

## Datenbank
Nur gebundene Parameter. Anlegen: `INSERT … ON CONFLICT (path) DO NOTHING RETURNING` (zwei Admins gleichzeitig: einer 201, der andere 409 `path_exists`). Ändern: dynamisch nur die Spalten `path`, `description`, `enabled` (feste Namensliste im Code, Werte gebunden), Eindeutigkeitsverletzung → 409; der eigene bisherige Pfad zählt nicht als Dublette, weil die Datenbank nur andere Zeilen verletzt. `updated_at` setzt der vorhandene Trigger. Datenbank weg → 503 `database_unavailable`.

## NAS durchsuchen
`os.scandir` in einem Thread, mit `asyncio.wait_for` und 10 Sekunden Grenze (`BROWSE_TIMEOUT`); nur dieser Endpunkt kann hängen, alle anderen berühren das NAS nicht (AK-13, EC-4). Der Pfad wird vor jedem Lesen bereinigt und geprüft (`outside_mount` ohne Zugriff). Nur Verzeichnisse, keine Dateien und keine symbolischen Links (`follow_symlinks=False`), nach Name sortiert, Namen, die kein gültiges UTF-8 sind, werden ausgelassen (EC-5). Fehler: nicht vorhanden/kein Verzeichnis → 404 `path_not_found`; keine Berechtigung → 503 `path_not_readable`; Zeitüberschreitung oder anderer E/A-Fehler (z. B. veralteter NFS-Handle) → 503 `nas_unreachable`. Ein nach dem Timeout weiterlaufender Thread bleibt hängen, bis das Betriebssystem antwortet; er hält keine Datenbankverbindung.

## JWT und Fehlerformat
RS256 mit dem öffentlichen Schlüssel aus `JWT_PUBLIC_KEY_PATH`, Signatur und `exp` werden geprüft (fail fast beim Start). Fehlendes/abgelaufenes/falsch signiertes Token → 401 `unauthorized`; Claim `role` ≠ `admin` → 403 `forbidden`. Die Prüfung ist eine Router-Abhängigkeit und läuft vor jeder Datenzugriffs-Logik. Alle Fehler haben die Form `{"error": "<code>"}`: ein eigener Handler für `HTTPException` und für Datenbank-/E/A-Fehler (Details nur im Log, nie in der Antwort).

## nginx
Neue Location `~ ^/api/dms/folders(/browse)?$` (GET, POST, PUT, DELETE, OPTIONS, CORS wie die anderen), Ziel `alice-dms-folder-api:8027`. Die Location `^~ /api/webhook/dms/` ist entfernt; `/api/dms/thumbnail/` bleibt unverändert.

## WebApp
- `services/dms.ts`: neue URL, kein `reorder`, kein `suggested_type`/`sort_order`/`message`, keine Entpackung des n8n-Formats, keine Anzeigetexte. Fehler sind `DmsApiError` mit Code (`network`/`generic` zusätzlich zu den API-Codes). `sortFolders()` sortiert wie die API.
- `hooks/useDmsFolders.ts`: kein Reorder; nach Anlegen oder Pfadänderung wird neu einsortiert (AK-24); der Fehler wird als Objekt weitergegeben und erst in der Komponente übersetzt.
- `components/Settings/dms-errors.ts`: Code → `settings.dms.errors.<code>` (de/en), unbekannter Code → `errors.generic`.
- `FoldersTable.tsx` ohne Typ-Spalte, Griff und `@dnd-kit`; `AddFolderDialog`/`EditFolderDialog` ohne Typ-Auswahl; `dms-constants.ts` gelöscht; `@dnd-kit/*` aus `package.json` entfernt (war nur hier im Einsatz). Nicht mehr benötigte i18n-Schlüssel entfernt.
- `DeleteFolderDialog`: nur der Text in den Sprachdateien ändert sich (AK-26).
- `FolderPathPicker`: unverändert bis auf die übersetzte Fehlermeldung; `exact` und `/mnt/nas` sperren weiter die Auswahl (AK-27).

## Abweichungen von der Spec
Keine. Zusätzlich vergebene Codes für Randfälle, die die Spec nicht nennt: `invalid_body` (kein JSON-Objekt, `enabled` kein Bool, `description` kein Text) → 400.

## Umsetzungsnotizen
- Tests: Unit-Tests ohne Datenbank (Pfade, Auth für alle Endpunkte, Eingabeprüfung, Browse-Fehler und Timeout mit Attrappen, echtes Verzeichnis), Integrationstests gegen Wegwerf-Postgres, Container-Rauchtest `tests/container-smoke.sh`.
- Die n8n-Workflow-JSONs bleiben in `workflows/` (Löschen: PROJ-142).

## Deployment
Deployt am 2026-12-25 (PR #109). Vor dem Deploy von `tools/` nach `etl/` verschoben (`fd9295a`, konfiguriert die Pipeline; `tools/` ist den Agent-Tools vorbehalten). Die n8n-Workflows `alice-dms-folder-api` und `alice-dms-folder-conflict-check` sind deaktiviert (JSONs bleiben bis PROJ-142).

- AK-33 (Ordnerliste nach Pfad sortiert, ohne Dokumenttyp/Drag & Drop, Ordnerauswahl mit allen NAS-Freigaben): bestanden (Test durch den Nutzer).
- AK-34 (Testordner anlegen, bearbeiten, deaktivieren, löschen; Aufrufe nur über `/api/dms/folders`): bestanden; im Dienst-Log GET/browse/POST 201/PUT 200/DELETE 204.
- Befund beim Deploy, nicht durch PROJ-139 verursacht: nach dem Frontend-Deploy sprang die Anmeldung auf `/dashboard.txt`, weil nginx keine Cache-Header sendete und Chrome eine alte `index.html` aus dem Cache nahm. Behoben mit `9777b39` (`no-cache` für Seiten und RSC-Dateien, `immutable` für `/_next/static/`).
