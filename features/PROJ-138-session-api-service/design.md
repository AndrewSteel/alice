# PROJ-138: Design – Session-API + Session-Cleanup als Service

## Überblick
Ein neuer Python-Dienst `alice-session-api` (FastAPI, Port 8026) in `docker/compose/communication/alice-session-api/` (bis 2026-12-25 unter `tools/`) ersetzt beide n8n-Workflows. Er enthält die vier Endpunkte und den nächtlichen Cleanup.

**Entscheidung: ein Container für API und Cleanup.** Der Cleanup ist ein einziges `DELETE` ohne LLM und braucht keine eigene Laufzeit. Ein zweiter Container würde nur Betrieb (Compose, Healthcheck, Makefile) verdoppeln. Beide teilen sich die Datenbankverbindung (kleiner Pool, höchstens 3 Verbindungen, damit der Chat von `alice-agent` nicht verdrängt wird). Es wird kein bestehender Dienst erweitert: `alice-agent` soll den Chat-Stream nicht mit WebApp-CRUD und Cron teilen.

Komponente `communication/` (Zugang per WebApp; von der Factory zuerst in `tools/` gelegt, am 2026-12-25 verschoben); Eintrag in `docker/compose/scripts/Makefile`, dadurch startet der Dienst mit `make up`. Kein n8n, kein Redis.

## Endpunkte (nginx rewritet `/api/sessions…` → `/sessions…`)
| Methode | Pfad | Verhalten |
|---|---|---|
| GET | `/sessions` | eigene `llm`/NULL-Sessions, `last_activity` absteigend, `{sessions: […]}` |
| GET | `/sessions/messages?session_id=` | Eigentümer-Prüfung, dann Nachrichten aufsteigend; `steps` nur `v = 2` ohne `result_preview` (SQL wie im Workflow) |
| PATCH | `/sessions` | `{session_id, title}`, Titel auf 255 Zeichen gekürzt, `last_activity` bleibt, `{ok: true}` |
| DELETE | `/sessions?session_id=` | löscht Session (Nachrichten per Fremdschlüssel), 204 |
| GET | `/health` | 200 nur, wenn DB erreichbar und der Cleanup-Scheduler lebt |

Fehlercodes: 401 (kein/falsches/abgelaufenes JWT, auch Nutzer-ID keine UUID), 400 (`session_id` fehlt/keine UUID, PATCH-Body ungültig), 403 (fremde oder nicht vorhandene Session, `{"error":"Forbidden"}`), 503 (Datenbank nicht erreichbar, ohne Details in der Antwort).

## JWT
RS256 mit dem öffentlichen Schlüssel aus `JWT_PUBLIC_KEY_PATH`, Signatur und `exp` werden geprüft (wie `alice-lists`). Nutzer-ID = `sub` oder `user_id`. Die Rolle spielt keine Rolle: jeder sieht nur seine Sessions. Kein Widerruf-Check (außerhalb des Umfangs).

## SQL
Nur gebundene Parameter (`$1::uuid`). `session_id` wird zusätzlich vor der Abfrage als UUID geprüft (sonst 400).

## Cleanup
`app/cleanup.py`: Hintergrundtask, berechnet den nächsten Lauf aus `SESSION_CLEANUP_TIME` (Standard `03:00`) in `SESSION_CLEANUP_TZ` (Standard `Europe/Berlin`), schläft in Schritten von höchstens 60 s (Heartbeat für `/health`). Beim Start wird nichts nachgeholt. Löscht `ha_only` mit `expires_at < NOW()` in einem Statement (zwei Instanzen löschen nie doppelt), loggt die Anzahl (auch 0). Ein Fehler (z. B. DB weg) wird geloggt, der nächste Lauf holt es nach.

## nginx und Frontend
Neue Location `~ ^/api/sessions(/messages)?$` (GET, PATCH, DELETE, OPTIONS, CORS wie die anderen). `/api/webhook/alice/` bleibt unverändert (Postfach-API, PROJ-140). Frontend: nur die Konstante `SESSIONS_ENDPOINT` in `frontend/src/services/api.ts` ändert sich; Antwortformate sind gleich, 401 behandelt `fetchWithAuth` schon.

## Abweichungen von der Spec
Keine. Hinweis: `alice.sessions.session_type` ist im Schema `NOT NULL DEFAULT 'llm'`; der NULL-Zweig der Liste bleibt aus Treue zum Workflow bestehen, ist aber in der Praxis nie wirksam.

## Umsetzungsnotizen
- Tests: Unit-Tests (Auth, Eingaben, 503, Zeitplan) ohne DB; Integrationstests gegen Wegwerf-Postgres (`TEST_POSTGRES_DSN`); Container-Rauchtest `tests/container-smoke.sh`.
- Die n8n-Workflow-JSONs bleiben in `workflows/` (Löschen: PROJ-142).

## Deployment
Deployt am 2026-12-25 (PR #105). Die Deploy-Schritte aus dem PR sind durchgeführt, die n8n-Workflows `alice-session-api` und `alice-session-cleanup` sind deaktiviert (JSONs bleiben bis PROJ-142).

- AK-31 (WebApp: Liste, öffnen, umbenennen, löschen): bestanden (Test durch den Nutzer). Container `healthy`, Aufrufe kommen mit 200 im Dienst an.
- **AK-32 bestanden** (geprüft 2026-12-30): Der nächtliche Cleanup läuft seit dem 2026-12-26 jede Nacht um 03:00 und löscht abgelaufene `ha_only`-Sessions (1, 2, 3, 0, 0). Prüfung mit `docker logs alice-session-api | grep "Session cleanup"`.
