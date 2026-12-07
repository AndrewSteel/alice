# PROJ-133: Spike Agent-Framework — Design und Bericht

**Spec:** [spec.md](spec.md) · **Stand:** 2026-12-04 · **Status der Entscheidung:** offen — Go/No-Go (AK-16 bis AK-19) trifft der Mensch nach den Messläufen

> Dieser Bericht ist die Entscheidungsgrundlage der Factory: Papier-Bewertung, Prototyp-Auswahl, Prototyp-Doku, Mock-Testergebnisse und eine Anleitung für die Messläufe. Die Messwerte gegen das produktive LLM, `alice-chat-stream` und die echten Tools liefert der Mensch (Abschnitt 6, „Ergebnisse“ ist bewusst leer).

## 1. Was gebaut wurde

| Baustein                                    | Ort                                                                        | Zweck                                                                          |
| ------------------------------------------- | -------------------------------------------------------------------------- | ------------------------------------------------------------------------------ |
| Mess-Skript, Katalogformat, Beispiel-Korpus | `docker/compose/automations/alice-agent-eval/`                             | misst jedes Ziel (Prototyp oder `alice-chat-stream`) gegen einen Fragenkatalog |
| Prototyp 1: DeepSeek Harness                | `docker/compose/automations/alice-agent-dsh/` (Node/TypeScript, Port 8072) | Agent-Kern = `dsh --profile headless`, Alice-Tools per MCP                     |
| Prototyp 2: Pydantic AI                     | `docker/compose/automations/alice-agent-pai/` (Python/FastAPI, Port 8071)  | Agent-Kern = Pydantic-AI-`Agent`, Alice-Tools als Funktions-Tools              |

Beide Prototypen sind **eigene Container im Compose-Profil `agent-spike`**: ohne Profil starten sie nicht, sie haben keine nginx-Route, keinen veröffentlichten Port und `restart: "no"`. PROJ-134 entfernt sie.

## 2. Papier-Bewertung (Stufe 1)

Grundlage: öffentliche Dokumentation und Paketangaben (Stand Dezember 2026), für DeepSeek Harness zusätzlich die Pakete selbst (siehe Abschnitt 3, praktisch gelaufen). Die Zellen für die vier übrigen Kandidaten sind **nicht praktisch geprüft**; wo ich mir nicht sicher bin, steht „laut Doku“. Skala je Kriterium: 2 = gut/erfüllt, 1 = mit Einschränkung, 0 = schwach.

### K.-o.-Kriterien

| Kandidat             | Tool-Erweiterbarkeit (neues Tool ohne Umbau des Kerns)                                                                                                                                                      | Cloud-LLM als Sub-Agent, Datenweitergabe kontrollierbar                                                                                                                                                       |
| -------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **DeepSeek Harness** | **erfüllt** — beliebige MCP-Server (`dsh-mcp-client`, Streamable HTTP/stdio) erscheinen als `mcp__<server>__<tool>`; Python/TS-Tools nur über MCP oder eigenes Plugin. *Praktisch bestätigt (Abschnitt 3).* | **erfüllt** — der Cloud-Zugang ist ein Tool, das nur die ISIN als Parameter kennt und den `claude -p`-Prompt selbst baut; der Harness reicht nichts anderes durch. *Praktisch bestätigt.*                     |
| **Pydantic AI**      | **erfüllt** — Funktions-Tools mit eigenem JSON-Schema (`Tool.from_schema`), dynamisch aus Daten registrierbar; MCP-Client vorhanden. *Praktisch bestätigt.*                                                 | **erfüllt** — wie oben: Tool mit einem einzigen Parameter; zusätzlich Agent-als-Tool-Muster für einen echten LLM-Sub-Agenten. *Praktisch bestätigt.*                                                          |
| LangGraph            | erfüllt — Tools als LangChain-Tools oder über MCP-Adapter; neue Knoten/Tools ohne Umbau, aber im Graph zu verdrahten.                                                                                       | erfüllt — Sub-Graph oder Tool mit eng gefasster Signatur.                                                                                                                                                     |
| OpenAI Agents SDK    | erfüllt — Funktions-Tools, MCP, Agents-as-Tools.                                                                                                                                                            | erfüllt, **mit Auflage**: Das eingebaute Tracing sendet standardmäßig an die OpenAI-Plattform und müsste für private Daten abgeschaltet werden (`set_tracing_disabled`), sonst fließen Tool-Ein-/Ausgaben ab. |
| smolagents           | erfüllt im `ToolCallingAgent`; der `CodeAgent` führt vom Modell erzeugten Code aus (Sandbox nötig)                                                                                                          | erfüllt nur im `ToolCallingAgent`-Modus; im `CodeAgent` ist die Datenweitergabe schwer kontrollierbar.                                                                                                        |

Kein Kandidat fällt auf Papier durch die K.-o.-Kriterien.

### Bewertungsmatrix (übrige Kriterien, je Zelle mit Begründung)

| Kriterium                                                  | DeepSeek Harness                                                                                                                                                                                   | Pydantic AI                                                                                                      | LangGraph                                                                       | OpenAI Agents SDK                                                                              | smolagents                                                                   |
| ---------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------- |
| **Planung, Sub-Agents, Tools (MCP/Python)**                | **2** — To-do/Plan-Modus, Sub-Agents, Workflows, MCP                                                                                                                                               | **2** — Tool-Schleife, Agent-Delegation, `pydantic-graph`, MCP                                                   | **2** — Graph mit Knoten/Sub-Graphs, MCP-Adapter                                | **2** — Handoffs, Agents-as-Tools, MCP                                                         | **2** — eingebaute Planung (`planning_interval`), MCP über `ToolCollection`  |
| **SSE-Streaming, Sessions/Gedächtnis**                     | **1** — Sessions als JSONL eingebaut, aber Headless nur One-Shot; Web/Streaming läuft über eigenes JSON-RPC/Web-Profil, nicht SSE im Alice-Format                                                  | **1** — Stream-Events vorhanden, Nachrichtenverlauf wird übergeben; Persistenz und SSE-Mapping baut Alice selbst | **2** — Checkpointer (Sessions), mehrere Stream-Modi                            | **2** — Sessions (SQLite o. ä.) und Stream-Events eingebaut                                    | **1** — Streaming und Speicher rudimentär                                    |
| **Modellwahl je Aufgabe, lokales LLM (OpenAI-kompatibel)** | **2** — `dsh-llm-pi-ai`: eigene Routen mit `baseURL`; Modell je Agent; Thinking per `compat` steuerbar *(praktisch bestätigt)*                                                                     | **2** — `OpenAIChatModel` mit eigener `base_url`, Modell je Agent *(praktisch bestätigt)*                        | **2** — über LangChain-Chat-Modelle (`ChatOpenAI(base_url=…)`)                  | **1** — eigene `base_url` per Chat-Completions-Modell möglich, Responses-API ist der Hauptpfad | **2** — `OpenAIServerModel`/LiteLLM mit eigener URL                          |
| **i18n der Ausgaben**                                      | **2** — Persona/System-Prompt konfigurierbar (Sprache als Variable) *(bestätigt)*                                                                                                                  | **2** — System-Prompt je Anfrage *(bestätigt)*                                                                   | **2** — Prompt-Sache                                                            | **2** — Prompt-Sache                                                                           | **2** — Prompt-Sache                                                         |
| **Ausführungs-Logs, Tracing**                              | **2** — dauerhaftes Ereignisprotokoll je Session (Tools mit Ein-/Ausgabe, Token-Zähler)                                                                                                            | **2** — vollständiger Nachrichtenverlauf je Lauf, optional OpenTelemetry/Logfire                                 | **1** — Callbacks lokal; Komfort-Tracing vor allem über LangSmith (kommerziell) | **1** — eingebaut, aber Ziel ist die OpenAI-Plattform; lokale Prozessoren nötig                | **1** — Schritt-Log vorhanden, OTel über Zusatzpaket                         |
| **Lizenz**                                                 | **2** — MIT                                                                                                                                                                                        | **2** — MIT                                                                                                      | **2** — MIT                                                                     | **2** — MIT                                                                                    | **2** — Apache-2.0                                                           |
| **Reifegrad, Wartung**                                     | **0** — Version 0.2.2-rc.5 (Developer Preview), viele Pakete 0.0.x-rc, Breaking Changes zu erwarten                                                                                                | **2** — Version 2.x, sehr aktive Pflege                                                                          | **2** — Version 1.x, sehr aktiv, großes Ökosystem                               | **2** — junges, aber vom Hersteller aktiv gepflegtes SDK                                       | **1** — aktiv, aber Schwerpunkt Forschung/Demo                               |
| **Passung zum Stack (Python/FastAPI)**                     | **0** — Node/TypeScript, ein CLI-Produkt statt Bibliothek: Einbettung durch Prozess je Anfrage (~1,7 s Kaltstart), Coding-Agent-Voreinstellungen (11 Tools abzuschalten), zweite Laufzeit im Stack | **2** — Python, Pydantic/httpx wie die vorhandenen Dienste, läuft direkt im FastAPI-Dienst                       | **1** — Python, aber schwere LangChain-Abhängigkeiten und Graph-Modellierung    | **1** — Python, aber OpenAI-zentriert                                                          | **1** — Python, aber Code-Ausführung passt schlecht zu einem Haushaltsdienst |
| **Summe (max. 16)**                                        | **11**                                                                                                                                                                                             | **15**                                                                                                           | **14**                                                                          | **13**                                                                                         | **12**                                                                       |

Die Summen zählen alle acht Kriterien gleich; sie sind eine Orientierung, kein Urteil. Ein Kriterium ändert die Rangfolge deutlich: **Reifegrad** (DeepSeek Harness 0). Der Favorit gewinnt auf Papier nur bei Tracing und Sub-Agents, nicht bei Reife und Stack-Passung.

## 3. Auswahl der Prototypen (AK-2)

1. **Prototyp 1: DeepSeek Harness.** Es fällt bei keinem K.-o.-Kriterium durch und ist lauffähig (EC-2 trat nicht ein): Ich habe es praktisch geprüft — `dsh --profile headless` läuft mit einer Profil-Patch-Datei, spricht über `dsh-llm-pi-ai` ein OpenAI-kompatibles LLM an, nimmt die Alice-Tools über `dsh-mcp-client` auf und lässt sich auf einen Haushaltsassistenten zuschneiden (Coding-Tools abgeschaltet, eigener System-Prompt, Thinking aus). Alle Tests laufen mit dem echten Harness gegen die Fakes.
2. **Prototyp 2: Pydantic AI** — bestbewerteter anderer Kandidat (15 Punkte; LangGraph 14, OpenAI Agents SDK 13, smolagents 12). Ausschlaggebend: Python/FastAPI-Passung, Reife und saubere Anbindung eines OpenAI-kompatiblen Gateways bei vollem Zugriff auf Tool-Schemas.

LangGraph wäre der **dritte** Kandidat für den No-Go-Weg (a) der Spec.

## 4. Prototyp-Doku (Stufe 2)

### Gemeinsames Verhalten

- **Endpunkt:** `POST /ask` mit `{"question": "..."}` → `{"answer", "sources", "tool_calls", "cloud_calls", "duration_ms"}`; `GET /health`. `sources` = alle Quell-IDs/Titel (`source_id`, Wiki-Seiten), die ein Tool geliefert hat. `tool_calls` enthält je Aufruf `name`, `arguments`, `result`, `ms` (AK-10); `cloud_calls` enthält den **vollständigen Prompt** jedes `claude -p`-Aufrufs.
- **Tools unverändert (AK-9):** `POST <dienst>/internal/tools/<tool>` mit `{"user_id", "arguments"}` für `alice-search-tools` und `alice-wiki-view`; `alice-calendar` mit `{"args"}` und Bearer-JWT. Die Tool-Beschreibungen/Schemas (`tools.json`) sind eine gekürzte Kopie der Definitionen aus `alice-chat-stream`: `search_documents`, `search_emails`, `get_source_details`, `query_securities`, `query_documents`, `wiki_search`, `wiki_read_page`, `calendar_list_events`. Die übrigen `query_*`-Tools und Bildsuche wurden für den Spike weggelassen (Bildfragen sind nicht im Katalog).
- **Lokale Tools im Code:** `cloud_research_price(isin)` (Cloud-Sub-Agent) und `calculate_value(positions)` (exakte Rechnung mit Cent-Genauigkeit).
- **Hybrid-Szenario Wertpapier (AK-12, EC-6, EC-7):** Das LLM fragt `query_securities` ab, ruft je ISIN `cloud_research_price` auf und übergibt Stückzahl und Kurs an `calculate_value`. **Datenschutzgrenze technisch erzwungen:** Das Cloud-Tool hat genau einen Parameter (`isin`, geprüft gegen das ISIN-Format), den Prompt baut der Code selbst, alles andere, was das Modell mitschicken wollte, wird verworfen. Kein Kurs → die Antwort nennt den Bestand und sagt, dass der Kurs nicht ermittelt werden konnte, ohne Rechnung (`price_unavailable`). Mehrere Wertpapiere → je ISIN ein Aufruf, Summe lokal.
- **Konfiguration (AK-14):** nur Umgebungsvariablen (`.env.example` je Prototyp): LLM-URL, eigener Client-Key, Modell, Tool-Dienste, `TOOL_USER_ID` (Rolle `haushalt`/`admin`), `CALENDAR_TOKEN`, `CLAUDE_BIN`.
- **Thinking-Modus:** in beiden Prototypen aus (`chat_template_kwargs.enable_thinking=false`), im Test geprüft.
- **Container:** `claude` (Claude Code CLI 2.1.336) ist im Image installiert; der Login des Admins kommt als Volume `/srv/warm/alice/claude` (nur Live-Test).

### Prototyp 1: DeepSeek Harness (`alice-agent-dsh`)

- **Kern:** Der Wrapper (`src/server.ts`) startet je Frage `dsh --profile headless --patch src/dsh.patch.yml "<Frage>"` in einem Wegwerf-Verzeichnis (`DSH_HOME`, Arbeitsordner) und liest die letzte Assistenten-Nachricht von stdout. Der Harness-Prozess bekommt nur LLM-Zugang und die MCP-URL, **keine** Tool-Geheimnisse.
- **Tools:** Der Wrapper betreibt einen MCP-Server (`src/mcp.ts`, Streamable HTTP, pro Anfrage unter `/mcp/<Anfrage-ID>`), der alle Alice-Tools anbietet und jeden Aufruf mitschreibt. Der Harness sieht sie als `mcp__alice__<tool>`.
- **Zuschnitt (`src/dsh.patch.yml`):** pi-ai-Route auf das Gateway (`qwen-chat-template`, kein Reasoning-Effort = Thinking aus), eigener System-Prompt mit Sprache aus `ANSWER_LANGUAGE`, 11 Coding-/Shell-/Datei-/Web-Tools und Sitzungstitel abgeschaltet. Es bleiben nur die Alice-Tools und die Harness-eigenen Sub-Agent-Werkzeuge. Im Test ist geprüft, dass kein Coding-Tool beim LLM ankommt.
- **Beobachtungen:** ~1,7 s Harness-Kaltstart je Frage; es gibt kein hartes Schritt-Limit wie `MAX_AGENT_STEPS` (stattdessen `AGENT_TIMEOUT_SECONDS`, tötet den Prozess); sehr viele Pakete im rc-Stand (338 Pakete im `node_modules`), Installationsskripte nativer Module (`node-pty`, `koffi`) werden nicht ausgeführt und sind für Headless nicht nötig.
- **Tool-Erweiterung Kalender (AK-11):** Neu angelegt: keine Datei. Geändert: `src/tools.json` (+1 Eintrag, 8 Zeilen), `src/config.ts` (+1 Dienstname in der Liste `CALENDAR_URL`), `src/registry.ts` (Bearer-Header und Body-Form `{"args"}` für `request: "calendar"`, 4 Zeilen), `.env.example` (+`CALENDAR_URL`, `CALENDAR_TOKEN`). **Der Agent-Kern (`dsh.ts`, `dsh.patch.yml`, `mcp.ts`) wurde nicht angefasst**; die Registry-Schleife in `mcp.ts` bietet das Tool automatisch an.

### Prototyp 2: Pydantic AI (`alice-agent-pai`)

- **Kern:** `app/agent.py` baut je Frage einen `Agent` mit `OpenAIChatModel` (eigene `base_url`, Client-Key) und den Tools aus der Registry; Schrittlimit `MAX_AGENT_STEPS` über `UsageLimits`.
- **Tools:** `Tool.from_schema` aus `app/tools.json`, ein Aufruf-Wrapper schreibt jeden Aufruf mit. Cloud- und Rechen-Tool sind zwei weitere Python-Funktionen.
- **Tool-Erweiterung Kalender (AK-11):** Neu angelegt: keine Datei. Geändert: `app/tools.json` (+1 Eintrag), `app/config.py` (+1 Dienstname), `app/registry.py` (Bearer/Body-Variante, 4 Zeilen), `.env.example` (+2 Variablen). **Der Agent-Kern (`agent.py`) wurde nicht angefasst.**
- **Beobachtung:** Der Nachrichtenverlauf zwischen Fragen (Sessions) und SSE sind bewusst nicht gebaut (nur Papier laut Spec).

### Mess-Skript (`alice-agent-eval`)

- **Format (JSON):** `{"version": 1, "questions": [{"id", "category", "question", "core": [...], "sources": [...]}]}`. `category` ∈ `dokument`, `mehrschrittig`, `mail`, `wiki`. `core`: jeder Eintrag muss in der Antwort vorkommen, eine Unterliste bedeutet „eine dieser Varianten“. `sources`: mindestens eine muss genannt sein — im Antworttext oder in der vom Ziel gelieferten Quellenliste (IDs/Titel). Zahlen werden normalisiert (`1.234,50` = `1234.50`), Groß-/Kleinschreibung egal.
- **Bewertung:** regelbasiert. Falsch mit „Kernaussage fehlt“, „Quelle fehlt“ (Kernaussage da, Quelle nicht) oder „Fehler/Zeitüberschreitung“ (Lauf geht weiter).
- **Ausgabe:** je Frage korrekt/falsch, Grund, Zeit; Gesamtquote, Quote je Kategorie, Median/Maximum der Antwortzeit; optional `--json-out`, `--min-rate`.
- **Ziele:** `--target prototype --url <basis>` (`POST /ask`) oder `--target chat-stream --url <basis>` (SSE `POST /api/stream/chat`; JWT aus `CHAT_STREAM_TOKEN`, `--chat-path /stream/chat` beim direkten Zugriff auf den Container). Beim Chat-Stream zählen nur `token`-Ereignisse als Antwort (kein Denktext); Quellen sind die IDs/Dateinamen aus `vision_results` und die `wiki_pages`.
- **Ungültiger Katalog:** Abbruch vor dem Lauf mit Meldung, die die Frage benennt (z. B. `Frage 'mail-7': 'sources (erwartete Quelle)' fehlt oder ist leer`), Exit-Code 2.
- **Echter Katalog:** liegt nur lokal und **außerhalb des Repos** (Pfad per `--catalog`). Zusätzlich sind `alice-agent-eval/catalog.local.json` und `alice-agent-eval/catalogs/` per `.gitignore` ausgeschlossen. Beispiel-Korpus: `alice-agent-eval/corpus/` (4 Dokumente, 2 Mails, 1 Wiki-Seite, 1 Termin; alles erfunden).

## 5. Mock-Testergebnisse (Factory)

Die Factory spricht kein produktives LLM, kein echtes `claude` und keine produktiven Tool-Dienste: LLM = OpenAI-kompatibler Fake-Server (deterministisches Skript je Frage), Tools = Mock mit dem Beispiel-Korpus, Cloud = Fake-`claude`-Binary. **Diese Ergebnisse sind keine Entscheidungsgrundlage für die Antwortqualität** (Spec: „Messung mit gemocktem LLM“ ist außerhalb des Umfangs), sie belegen nur die Verdrahtung.

| Check                                                                                        | Ergebnis                                                                                                    |
| -------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------- |
| `alice-agent-eval` (pytest, 27 Tests)                                                        | ✅ 27 bestanden: Katalog-Validierung, Bewertung (Kernaussage/Quelle), Prototyp- und SSE-Ziel, Fehler/Timeout |
| `alice-agent-pai` (pytest, 20 Tests)                                                         | ✅ 20 bestanden, darunter Ende-zu-Ende: Mess-Skript gegen den laufenden Prototyp                             |
| `alice-agent-dsh` (`node --test`, 13 Tests, echter `dsh`-Prozess)                            | ✅ 13 bestanden                                                                                              |
| Container-Test beider Prototypen (Build, Healthcheck, Rauchtest, `claude`/`dsh` installiert) | ✅ bestanden                                                                                                 |

Nicht live geprüft: echtes LLM, echte Tool-Dienste, echtes `claude`, Gateway-Client-Keys (Live-Tests AK-16 bis AK-19 liegen beim Menschen).


## 6. Anleitung für die Messläufe (Mensch, nach dem Deploy)

**Regeln:** Läufe nur zu Zeiten ohne Chat-Nutzung und außerhalb der nächtlichen ETL-Läufe (EC-5). Ist ein Tool-Dienst nicht erreichbar, werden betroffene Fragen falsch gewertet — dann den Lauf wiederholen (EC-4).

### Einmalig vorbereiten

1. **Gateway-Clients:** Zwei Zeilen in `/srv/warm/llm-gateway/clients` ergänzen (`openssl rand -hex 32` je Key), danach `alice-llm-gateway` neu starten (liest Clients nur beim Start):
   ```
   agent-pai  interactive  <key-1>
   agent-dsh  interactive  <key-2>
   ```
2. **`.env` je Prototyp** aus `.env.example` anlegen (auf dem Server, nie ins Repo): `LLM_API_KEY` (der jeweilige Key), `LLM_MODEL`, `TOOL_USER_ID` (Nutzer der Rolle `haushalt`/`admin`), `CALENDAR_TOKEN` (JWT dieses Nutzers, wie ihn `alice-auth` ausstellt), Dienst-URLs prüfen.
3. **Claude-Login** (nur für das Hybrid-Szenario): Verzeichnis `/srv/warm/alice/claude` mit dem Login des Admins (`claude` einmal im Container oder lokal anmelden und die Dateien dorthin legen).
4. `./scripts/sync-compose.sh`.
5. **Katalog** mit ~30 Fragen im Format aus Abschnitt 4 lokal ablegen, z. B. `~/alice-agent-catalog.json` (nicht im Repo).

### Prototypen starten

```bash
cd /srv/compose/automations/alice-agent-pai && docker compose --profile agent-spike up -d --build
cd /srv/compose/automations/alice-agent-dsh && docker compose --profile agent-spike up -d --build
docker ps --filter name=alice-agent --format '{{.Names}} {{.Status}}'      # beide „healthy“
```

### Messen

Das Mess-Skript läuft im Docker-Netz `backend` (Python 3.12, nur `httpx`):

```bash
EVAL=/srv/compose/automations/alice-agent-eval        # bzw. Pfad des Repos auf dem Server
run() { docker run --rm --network backend -v "$EVAL":/eval -v ~/alice-agent-catalog.json:/catalog.json:ro \
  -e CHAT_STREAM_TOKEN -w /eval python:3.12-slim sh -c \
  "pip install -q 'httpx>=0.27,<0.29' && python -m app.measure --catalog /catalog.json $*"; }

# Ausgangswert: heutiges System (JWT eines haushalt/admin-Nutzers); direkt am Container: --chat-path /stream/chat
export CHAT_STREAM_TOKEN=<jwt>
run --target chat-stream --url http://alice-chat-stream:8003 --chat-path /stream/chat --json-out /eval/out-chat-stream.json
# Prototypen
run --target prototype --url http://alice-agent-pai:8071 --json-out /eval/out-pai.json
run --target prototype --url http://alice-agent-dsh:8072 --json-out /eval/out-dsh.json
```

Die Ausgaben (`out-*.json`) liegen im Ordner des Mess-Skripts auf dem Server (nicht committen).

### Szenarien (AK-18)

```bash
ask() { docker run --rm --network backend curlimages/curl -s -m 200 -H 'content-type: application/json' \
  -d "{\"question\": \"$2\"}" "$1/ask"; }
ask http://alice-agent-pai:8071 "Welche Termine habe ich morgen?"            # Kalender-Tool: tool_calls[].name == calendar_list_events
ask http://alice-agent-pai:8071 "Was ist mein Depot bei <Bank X> aktuell wert?"   # Hybrid: cloud_calls[].prompt enthält nur die ISIN
```

Dasselbe mit `http://alice-agent-dsh:8072`. Im Feld `cloud_calls` steht der vollständige Prompt jedes Cloud-Aufrufs: Er darf nur die ISIN enthalten.

### Prototypen stoppen

```bash
cd /srv/compose/automations/alice-agent-pai && docker compose --profile agent-spike down
cd /srv/compose/automations/alice-agent-dsh && docker compose --profile agent-spike down
```

### Ergebnisse (vom Menschen auszufüllen — AK-16, AK-17, AK-18)

| Ziel                               | Lauf | Gesamtquote | dokument | mehrschrittig | mail   | wiki   | Antwortzeit Median / Max | Kalender   | Hybrid |
| ---------------------------------- | ---- | ----------- | -------- | ------------- | ------ | ------ | ------------------------ | ---------- | ------ |
| `alice-chat-stream` (Ausgangswert) | 1    | 53.33       | 62.50    | 10.00         | 66.67  | 100.00 | 30.80 / 209.28           | –          | –      |
| `alice-chat-stream` (Ausgangswert) | 2    | 43.33       | 37.50    | 10.00         | 50.00  | 100.00 | 25.12 / 133.77           | –          | –      |
| `alice-chat-stream` (Ausgangswert) | 3    | 40.00       | 50.00    | 0.00          | 33.33  | 100.00 | 24.70 / 302.06           | –          | –      |
| Prototyp DeepSeek Harness          | 1    | 76.67       | 100.00   | 50.00         | 100.00 | 66.67  | 14.53 / 170.11           | true       | ??     |
| Prototyp DeepSeek Harness          | 2    | 83.33       | 100.00   | 50.00         | 100.00 | 100.00 | 14.68 / 170.10           | true       | –      |
| Prototyp DeepSeek Harness          | 3    | 76.67       | 100.00   | 40.00         | 100.00 | 83.33  | 16.08 / 170.10           | true       | –      |
| Prototyp Pydantic AI               | 1    | 76.67       | 100.00   | 30.00         | 100.00 | 100.00 | 10.08 / 34.06            | true       | ??     |
| Prototyp Pydantic AI               | 2    | 86.67       | 100.00   | 60.00         | 100.00 | 100.00 | 13.41 / 60.25            | false/true | –      |
| Prototyp Pydantic AI               | 3    | 83.33       | 100.00   | 60.00         | 83.33  | 100.00 | 12.96 / 42.10            | true       | –      |

```bash
Lauf 1: ask http://alice-agent-pai:8071 "Welche Termine habe ich morgen?"
Lauf 2: ask http://alice-agent-pai:8071 "Welche Termine habe ich übermogen?"
Lauf 3: ask http://alice-agent-pai:8071 "Welche Termine habe ich in der 1. Kalenderwoche 2027?"
```

Dasselbe mit `http://alice-agent-dsh:8072`.

### Befunde zur Messung (2026-12-07)

Mittelwerte aus je drei Läufen: Chat 45,6 %, DeepSeek Harness 78,9 %, Pydantic AI 82,2 %. **Diese Quoten sind keine Entscheidungsgrundlage:**

1. **Die Prototypen hatten nicht die produktiven Tools (AK-9 nicht erfüllt, im QA-Bericht als erfüllt geführt).** In `tools.json` beider Prototypen fehlen `query_bookings`, `query_statements`, `query_invoices`, `query_contracts` und `search_images`; bei den übrigen sind Parameter (u. a. Zeitraum, Absender) und Beschreibungen stark gekürzt. Folge: Summenfragen sind kaum lösbar, das Kontextfenster (32k) läuft über (HTTP 502: Pydantic AI 14×, DeepSeek Harness 3×).
2. **Quellen werden ungleich bewertet.** Bei den Prototypen zählt jede `source_id` aus irgendeinem Tool-Ergebnis als genannte Quelle, auch nicht zitierte; beim Chat nur die Karten der Suche (`vision_results`) und Wiki-Seiten, nichts aus `query_*`/`get_source_details`. Nur nach Kernaussage gewertet: Chat **91,1 %** (mehrschrittig 93 %, mail 67 %), Pydantic AI 82,2 %, DeepSeek Harness 81,1 %.
3. **Kalender:** „morgen“ richtig. „übermorgen“: DeepSeek Harness nannte den Tag und Termin von morgen; Pydantic AI beim ersten Versuch ein falsches Datum, beim zweiten richtig. Das Tool-Schema nennt den ungültigen Wert `week` statt der gültigen Werte (u. a. `day_after_tomorrow`); der System-Prompt enthält kein aktuelles Datum.
4. **Hybrid-Szenario (Depotwert) bei beiden gescheitert:** Pydantic AI erreichte das Schrittlimit (`MAX_AGENT_STEPS=8`), DeepSeek Harness lieferte nach 170 s (Zeitlimit) eine leere Antwort. Die geprüften Cloud-Prompts enthielten nur die ISIN.
5. Die `--json-out`-Dateien enthalten keine Antworten; Fehlbewertungen lassen sich nicht nachprüfen.
6. Auch der Chat überschritt bei 3 Anfragen das Kontextfenster (bis 99k Tokens) — unabhängig vom Spike relevant.

### Go/No-Go (AK-19, vom Menschen)

Regeln aus der Spec: **Go** für einen Kandidaten, wenn beide Szenarien live funktionieren, die Gesamtquote ≥ 80 % ist und mindestens 10 Prozentpunkte über dem Ausgangswert liegt (erreicht schon der Ausgangswert ≥ 80 %, gilt nur die 10-Punkte-Bedingung). Beide Go: höhere Gesamtquote; innerhalb von 5 Punkten entscheiden die Papier-Kriterien (Abschnitt 2). Beide No-Go: (a) Prototyp für den drittbesten Kandidaten (LangGraph, 14 Punkte) als neues Feature oder (b) `/refine PROJ-134` auf eine Verbesserung der bestehenden Tool-Schleife. Antwortzeit ohne harte Schwelle.

**Entscheidung:** _offen._ Nach den Regeln wäre derzeit keiner „Go“ (Hybrid-Szenario bei beiden gescheitert). Wegen der Befunde 1 und 2 ist der Vergleich nicht fair: erst nachbessern und neu messen, dann entscheiden.

## 7. Hinweise für die Entscheidung

- Der DeepSeek Harness ist **kein Framework im Sinn einer Bibliothek**, sondern ein Produkt mit Plugin-System. Einbettung heißt: Prozess je Anfrage plus MCP. Für PROJ-134 (SSE, Sessions, Gedächtnis im bestehenden Python-Dienst) wäre das ein Architekturbruch (zweite Laufzeit, Prozess-Management, eigener Sitzungsspeicher). Das gehört in die Abwägung, auch wenn die Quote gut ist.
- Die Papier-Wertung für Reife und Stack-Passung ist bei beiden Prototypen durch die Messläufe **nicht** überprüfbar; sie bleibt eine Einschätzung der Factory.
- Offene Punkte für die Messläufe: Der JWT für `alice-calendar` (`CALENDAR_TOKEN`) läuft ab; für lange Läufe ein ausreichend langes Token verwenden. Die Tool-Schemas der Prototypen sind gekürzte Kopien; weichen sie später von `alice-chat-stream` ab, ist der Vergleich nicht mehr fair.

## 8. Deployment

**Deployed am 2026-12-05** (von `dev`, nach Merge von PR #56). Keine Datenbank-Migration, kein Frontend, keine nginx-Änderung, keine n8n-Workflows.

- **Gateway-Clients:** `agent-pai` und `agent-dsh` (beide `interactive`) in der Clients-Datei von `alice-llm-gateway` eingetragen; Gateway neu gestartet, beide Namen stehen in der Zeile „gateway ready“.
- **`.env` je Prototyp:** lokal im Repo angelegt (gitignoriert) und mit `sync-compose` auf den Server gebracht — nicht auf dem Server, weil `sync-compose` (`rsync --delete`) serverseitige `.env`-Dateien löscht. Abweichung von Abschnitt 6, Schritt 2.
- **Sync:** `./scripts/sync-compose.sh` (Probelauf ohne Löschungen); bringt auch `alice-agent-eval` auf den Server.
- **Images gebaut** mit `docker compose --profile agent-spike build` (kein `make rebuild`: ohne Profil startet `up` die Prototypen nicht). Beide Container mit Profil gestartet: `healthy`, keine veröffentlichten Ports, `claude` 2.1.336 im Image vorhanden.
- **Korrekturen an den `.env.example` beim Deploy:** Die Vorlagen der Factory hatten vier falsche Werte, im Deploy gefunden und korrigiert: `LLM_BASE_URL` Port 8011 statt 8000 (Gateway), `LLM_MODEL=qwen3.8-27b` (Name ohne Doppelpunkt, wie im Chat), `CALENDAR_URL` Port 8009 statt 8010, `WIKI_TOOLS_URL` Port 8025 statt 8024. Danach liefern beide Prototypen Antworten mit Dokument-, Wiki- und Kalender-Tool.
- **Claude-Login** (`/srv/warm/alice/claude`) für das Hybrid-Szenario: noch offen, Anmeldung im Container nach dem Build (siehe unten). Ohne Login läuft der Katalog, nur AK-18 (Depotwert) nicht.
- **Offen:** AK-16 bis AK-19 (Messläufe, Szenarien, Go/No-Go) durch den Menschen; Ergebnisse in Abschnitt 6 eintragen. Prototyp-Container laufen bis zu den Messläufen.

**Claude-Login im Container:**
```bash
ssh -t ki.lan 'docker run --rm -it --entrypoint claude -v /srv/warm/alice/claude:/root/.claude alice-agent-pai-alice-agent-pai'
```
`/login` eingeben, im Browser bestätigen, mit `/exit` beenden.
