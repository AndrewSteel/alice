# PROJ-142: Design – n8n-Abschaltung

## Überblick
Reines Entfernen und Angleichen, keine neuen Dienste, keine Schema-Änderung. Alles, was abgeschaltet wird, bleibt in der Git-Historie und lässt sich daraus wieder starten (Rückweg siehe PR, „Deploy-Schritte“). Daten werden nicht gelöscht (PROJ-182).

## Was entfernt wurde
| Bereich | Änderung |
|---|---|
| Dienste | `docker/compose/automations/` komplett (n8n, `dms-extractor-*`, `alice-dms-thumbnailer`, `alice-mail-reader`); `workflows/` komplett |
| Makefile | `automations/n8n` aus `STACKS`, alle auskommentierten Altdienst-Einträge samt Hinweisen |
| nginx | `conf.d/n8n.conf`; in `alice.conf` die Pfade `/v1/`, `/vtest/`, `/webhook/`, `/webhook-test/`, `/webhook-waiting/`, `/api/webhook/`, `/api/dms/thumbnail/`, die Variable `$n8n_upstream` und `n8n` in der CORS-Herkunftsliste. Alle übrigen Routen unverändert |
| Prometheus | Job `n8n` |
| Beispiel-Konfiguration | `N8N_*` in der `.env.example` von `alice-agent`; `n8n`/`dms-extractor-image` in `clients.example` des Gateways; n8n-Block der Datenbank-`.env.example` |
| hassil-parser | Volume `/srv/warm/n8n/inbox` entfällt; `/health` meldet immer `healthy` (die Inbox-Prüfung war nur für n8n) |
| Frontend | Kacheln n8n laufend/fehlerhaft, DMS-Vollständigkeit, DMS-Qualitäts-Warnungen und die Detailansicht (Drilldown); n8n-Link in Seitenleiste und Dienste-Kachel; alter Chat-Weg `sendMessage` über `/api/webhook/` samt `legacySend`; zugehörige Texte in `de.ts` und `en.ts`; `finance_upload`-Ausnahme in `deploy-frontend.sh` |
| alice-agent | Endpunkte `/admin/n8n/executions/*` und `/admin/dms/*` samt Code in `admin_dashboard.py` (übrig: Weaviate-Schemas). Aufrufe der alten Pfade antworten mit 404; der Dienst liest keine `N8N_*`-Variablen mehr |
| Doku | `README.md`, `CLAUDE.md`, `docs/stack.md`, `.claude/rules/n8n.md` (gelöscht), Skills `deploy`, `write-spec`, `init`, Regel `backend.md`. Historische Dokumente (`features/`, alte PRDs, Briefings) unverändert |

## Entscheidungen
- **Gespeicherte Kachel-Anordnung (AK-14):** Die WebApp speichert keine Anordnung; das Dashboard rendert die statische Liste in `tileRegistry.tsx`. Entfernte Kacheln können dadurch nicht in einer alten Anordnung stehen bleiben.
- **`scripts/check-workflows.sh`:** Die Prüfung ist in `.factory/setup.json` (geschützt) eingetragen und muss ohne Workflow-Dateien bestehen. Das Skript prüft jetzt nur noch, dass keine `workflows/*.json` zurückkommen.
- **`.gitignore`:** Die Einträge für die `.env` von n8n und der Altdienste bleiben, damit beim Rückweg (Ordner aus der Git-Historie holen) keine Zugangsdaten eingecheckt werden.
- **Tests mit n8n-Namen:** Die Gateway-Tests benutzen „n8n“ nur als frei gewählten Aufrufer-Namen; sie prüfen die Prioritätslogik und bleiben unverändert. Tests des Agents, die „kein n8n“ prüfen, bleiben ebenfalls.
- **`chat_limit` in `rate-limit.conf`:** bleibt als Zone definiert (Konfiguration der übrigen Routen unverändert); sie wird nur nicht mehr benutzt.

## Umsetzungsnotizen
- `test_admin_dashboard.py` prüft jetzt nur die Weaviate-Form und, dass die entfernten Routen und `N8N_*` nicht mehr im Dienst stehen (EC-4).
- nginx-Konfiguration ohne Container `n8n` und `alice-dms-thumbnailer` mit `nginx -t` geprüft (siehe QA-Bericht).

## Deployment
Deployt am 2026-12-29 (PR #132), alle Deploy-Schritte des PR ausgeführt.

- Voraussetzung: PROJ-173 und PROJ-181 deployt, keine laufende Neuverarbeitung. Es warteten noch 110 Wiki-Einträge auf das nächtliche Zeitfenster.
- Container `n8n` entfernt; von den Altdiensten gab es keine Container mehr. Datenordner und Datenbanken sind unverändert (PROJ-182).
- Dateien der alten Finanz-App auf dem Server außerhalb von `/srv/compose` gesichert. Die `.env` von n8n und der Altdienste bleiben beim Abgleich erhalten, weil sie auch lokal liegen.
- Abweichung vom PR: Prometheus brauchte einen Neustart statt Neuladen. Die Konfiguration ist als einzelne Datei eingebunden, und der Abgleich ersetzt sie; der Container sieht sonst weiter die alte.
- Geprüft: nginx-Konfiguration gültig, `/api/stream/admin/n8n/executions/running` und `/api/stream/admin/dms/coverage` antworten mit 404, kein Prometheus-Ziel `n8n`, Gateway ohne die Aufrufer `n8n` und `dms-extractor-image`, alle Container gesund.
- AK-22: kein Container von n8n oder den Altdiensten läuft. `make up` nicht ausgeführt (startet alle Stacks); n8n steht nicht mehr in der Stack-Liste.
- AK-23, AK-24: bestanden (Test durch den Nutzer).
