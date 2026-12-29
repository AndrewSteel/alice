# PROJ-142: QA-Bericht

**Stand:** 2026-12-29 (Factory, vor der Abnahme)

## Ergebnis je Akzeptanzkriterium
| AK | Ergebnis | Beleg |
|---|---|---|
| AK-1 | ✅ | `Makefile`: `automations/n8n` und alle auskommentierten Altdienst-Einträge entfernt (`grep -i "n8n\|automations"` ohne Treffer) |
| AK-2 | ✅ | `docker/compose/automations/` existiert nicht mehr |
| AK-3 | ✅ | `workflows/` existiert nicht mehr |
| AK-4 | ✅ | `scripts/check-workflows.sh` besteht ohne Workflow-Dateien; `.factory/setup.json` unverändert; Typecheck, Build, Service-, Container- und Node-Tests laufen über `factory-verify` |
| AK-5 | ✅ | `hassil-parser/compose.yml` ohne Volume; `/health` liefert immer `healthy` (Container-Test durch `factory-verify`) |
| AK-6 | ✅ | `prometheus.yml` ohne Job `n8n` |
| AK-7 | ✅ | `grep -i n8n` in den `.env.example`/`clients.example` ohne Treffer (die Datenbank-`.env.example` ohne n8n-Block) |
| AK-8 | ✅ | `grep -i "n8n\|webhook" docker/compose/infra/nginx` ohne Treffer |
| AK-9 | ✅ | `nginx -t` im Docker-Container (nginx:stable) mit `alice.conf` + `rate-limit.conf`, Namen der übrigen Upstreams als Platzhalter, ohne `n8n` und `alice-dms-thumbnailer`: „test is successful“ |
| AK-10 | ✅ | Diff von `alice.conf` enthält nur entfernte Blöcke (n8n-Pfade, Thumbnail-Route) und Kommentare |
| AK-11 | ✅ | `deploy-frontend.sh` ohne `finance_upload` |
| AK-12 | ✅ (Code) | Registry enthält nur Weaviate, 2× Grafana, Dienste, ETL; `tsc` und `npm run build` grün. Nicht live im Browser geprüft |
| AK-13 | ✅ | `ServiceLinks.tsx` ohne n8n (gilt auch für die Dienste-Kachel, sie nutzt `SERVICES`) |
| AK-14 | ✅ | Es gibt keine gespeicherte Anordnung, die Kacheln kommen aus der statischen Registry |
| AK-15 | ✅ | `sendMessage`/`legacySend`/`CHAT_ENDPOINT` entfernt; Senden nutzt nur `streamChat` (`/api/stream/`) |
| AK-16 | ✅ | Texte der entfernten Kacheln in `de.ts` und `en.ts` entfernt; keine Verweise mehr im Code |
| AK-17 | ✅ | Routen entfernt (Test `test_removed_dashboard_routes_are_gone`); FastAPI antwortet auf unbekannte Pfade mit 404 |
| AK-18 | ✅ | Kein `N8N_*` mehr im Dienst (Test `test_no_n8n_settings_in_the_service`); `/admin/weaviate/schemas` bleibt |
| AK-19 | ✅ | README, CLAUDE.md, `docs/stack.md`, Regeln und Skills ohne n8n als Systemteil; `docs/stack.md` nennt n8n nur noch als „abgeschaltet“ |
| AK-20, AK-21 | ✅ | Siehe „Deploy-Schritte“ im PR; kein Löschen von Daten |
| AK-22 bis AK-24 | ⏳ | Live-Tests nach Deploy, nicht in der Factory prüfbar |

## Tests
- `alice-agent`: 850 bestanden. `alice-llm-gateway`: 49 bestanden. `alice-session-api`: bestanden.
- Frontend: `npx tsc --noEmit` ohne Fehler, `npm run build` erfolgreich.
- `nginx -t` siehe AK-9.

## Nicht geprüft
- Dashboard und Chat im Browser gegen laufende Dienste (nur Build und Typen).
- Healthcheck von `hassil-parser` ohne n8n-Ordner im echten Betrieb (Container-Test in `factory-verify`).

## Fehler
Keine kritischen oder hohen Fehler gefunden.
