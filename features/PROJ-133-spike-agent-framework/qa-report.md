# PROJ-133: Spike Agent-Framework — QA-Bericht

**Stand:** 2026-12-04 · **Getestet gegen:** Fakes (OpenAI-kompatibler Fake-LLM, Tool-Mocks, Fake-`claude`); keine Produktivsysteme.

## Akzeptanzkriterien

| AK | Ergebnis | Beleg |
|---|---|---|
| AK-1 Bewertungsmatrix | ✅ | `design.md` Abschnitt 2: 5 Kandidaten × alle Kriterien, K.-o. erfüllt/nicht erfüllt mit Begründung je Zelle |
| AK-2 Prototyp-Auswahl | ✅ | `design.md` Abschnitt 3: DeepSeek Harness (lauffähig, kein K.-o. verfehlt), zweiter: Pydantic AI (15 Punkte) |
| AK-3 Abbruch bei ungültigem Katalog | ✅ | `alice-agent-eval/tests/test_catalog.py` (ohne Kernaussage, ohne Quelle, unbekannte Kategorie, Meldung nennt die Frage), `test_measure.py::test_main_aborts_on_invalid_catalog` |
| AK-4 Ausgabe je Frage, Quoten, Median/Maximum | ✅ | `test_measure.py::test_run_with_perfect_prototype`, `test_per_category_rates_and_reasons` |
| AK-5 „Quelle fehlt“ / „Kernaussage fehlt“ | ✅ | `test_catalog.py::test_source_missing_*`, `test_core_missing_*` |
| AK-6 Katalog per Pfad außerhalb des Repos, lokaler Ort ignoriert | ✅ | `test_main_uses_catalog_from_given_path_outside_repo`; `.gitignore` (`catalog.local.json`, `catalogs/`) |
| AK-7 `alice-chat-stream` (SSE) als Ziel | ✅ | `test_chat_stream_sse_target_reads_full_answer`, Denktext zählt nicht als Antwort |
| AK-8 Fehler/Zeitüberschreitung → falsch, Lauf geht weiter | ✅ | `test_error_and_timeout_count_as_wrong_and_run_continues`, `test_chat_stream_error_event_is_wrong` |
| AK-9 Tools unverändert, Antwort/Quellen/Tool-Aufrufe | ✅ | pai: `test_agent.py`; dsh: `agent.test.ts` (Aufruf-Form `{user_id, arguments}` geprüft); Ende-zu-Ende mit Mess-Skript: `test_measure_script_against_the_prototype_endpoint` |
| AK-10 Tool-Aufrufe mit Name, Argumenten, Ergebnis | ✅ | beide Prototypen, `tool_calls[]` |
| AK-11 Kalender-Tool, Doku des Aufwands | ✅ | Kalender-Tests in beiden Prototypen; Doku in `design.md` Abschnitt 4 (Agent-Kern nicht angefasst) |
| AK-12 Hybrid-Szenario | ✅ | Cloud-Prompt enthält nur die ISIN (Prüfung auf Namen, Mengen, Beträge, Dokumenttitel); Wert 2500,00 lokal berechnet; je ISIN ein Aufruf (EC-7); kein Kurs → kein Wert (EC-6, `nothing`/`fail`/fehlende Binary) |
| AK-13 Container gesund, keine nginx-Route, nur mit Profil | ✅ | Container-Test (Healthcheck + Rauchtest) beider Prototypen; `test_deployment.py` (Profil `agent-spike`, keine `ports`, keine nginx-Erwähnung) |
| AK-14 Konfiguration aus Umgebungsvariablen | ✅ | `config.py`/`config.ts`, `.env.example` mit Platzhaltern (`test_deployment.py`) |
| AK-15 Bericht und Anleitung in `design.md` | ✅ | `design.md` Abschnitte 2–7 |
| AK-16 bis AK-19 | ⏳ offen | Live-Tests und Go/No-Go durch den Menschen nach dem Deploy |

## Edge Cases

EC-2 trat nicht ein (DeepSeek Harness lauffähig). EC-4: Tool-Dienst nicht erreichbar → Fehlerergebnis `tool_unavailable` im Tool-Aufruf (Test in beiden Prototypen). EC-6 und EC-7 siehe AK-12. EC-1, EC-3, EC-5: Go/No-Go und Messzeitpunkt, Sache des Menschen (Anleitung in `design.md`).

## Sicherheitsprüfung

- Cloud-Datenfluss: Das Cloud-Tool hat einen einzigen Parameter und prüft das ISIN-Format; der Prompt wird im Code gebaut. Ein Eintrag mit zusätzlichem Text (`DE000TEST001; Menge 10 …`) wird abgelehnt (beide Prototypen getestet).
- Der Harness-Prozess bekommt nur LLM-Zugang und die MCP-URL, keine Tool-Geheimnisse (`CALENDAR_TOKEN`, `TOOL_USER_ID` bleiben im Wrapper). Coding-Tools (Shell, Dateien, Web) sind im Profil abgeschaltet; der Test prüft, dass sie beim LLM nicht ankommen.
- Keine Zugangsdaten im Repo (nur Platzhalter), `.env` per `.gitignore` ausgeschlossen. Prototypen ohne veröffentlichte Ports und ohne nginx-Route; der MCP-Endpunkt `/mcp/<Anfrage-ID>` ist wie `/ask` nur im Docker-Netz erreichbar und akzeptiert nur IDs laufender Anfragen.
- Offen/Hinweis: Der Container läuft als root (wie die übrigen Dienste); das `claude`-Login-Volume ist schreibbar eingebunden.

## Gefundene und behobene Probleme

- Container-Test: `opentelemetry-api` 1.46.0 bricht FastAPI 0.165 (jede Anfrage 500). Behoben mit Obergrenze in `alice-agent-pai/requirements.txt`.
- Container-Test: Healthcheck des Node-Images nutzte `python`. Behoben (`node -e fetch`).
- `scripts/test-node-services.sh` war nicht ausführbar (`Permission denied` beim Check `node-services`). Ausführungsrecht gesetzt.
