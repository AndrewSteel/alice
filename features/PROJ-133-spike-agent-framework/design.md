# PROJ-133: Spike Agent-Framework — Design und Bericht (zweite Runde)

**Spec:** [spec.md](spec.md) · **Stand:** 2026-12-07 (zweite Runde) · **Status der Entscheidung:** offen — Hürde, Szenarien und Wahl Weg A / Weg B (AK-16 bis AK-19) trifft der Mensch nach den Messläufen

> Dieser Bericht ist die Entscheidungsgrundlage der Factory: Bewertungsmatrix mit der Spalte `alice-chat-stream` (Ist), Aufwandsschätzung beider Wege mit Gegenüberstellung und Empfehlung, Prototyp-Doku, Mock-Testergebnisse und eine Anleitung für die Messläufe. Die Messwerte gegen das produktive LLM, `alice-chat-stream` und die echten Tools liefert der Mensch (Abschnitt 8, Tabelle der zweiten Runde ist bewusst leer). **Die Ergebnisse der ersten Runde bleiben in Abschnitt 9 erhalten, sind aber nicht verwertbar** (andere Tools, ungleiche Quellenbewertung).

## 1. Was die zweite Runde geändert hat (Unterschied zu PR #56)

| Bereich | Änderung | Ort |
| --- | --- | --- |
| DeepSeek Harness | **entfernt**: Container-Verzeichnis, Tests, Makefile-Zeile, README-Zeile (der Stack-Eintrag in `docs/stack.md` nennt es nur noch als ausgeschieden); Begründung in Abschnitt 3. `scripts/test-node-services.sh` und `.factory/setup.json` unverändert, ohne Node-Dienst grün | `alice-agent-dsh/` (gelöscht) |
| Tools des Prototyps | `app/tools.json` ist jetzt eine **Kopie aller 13 Tools**, die `alice-chat-stream` einem `haushalt`-Nutzer anbietet (10 Archiv-Tools, 2 Wiki-Tools, `calendar_list_events`), mit Beschreibungen und Parametern wortgleich. Ein **Test erzwingt das** (AK-9, EC-9) | `alice-agent-pai/app/tools.json`, `tests/test_tools_parity.py` |
| Datum | System-Prompt nennt Wochentag, Datum, Uhrzeit und Zeitzone (AK-25); Kalender-Aufrufe mit ungültigem `range`-Wert werden abgelehnt, das Modell bekommt die erlaubten Werte (AK-11) | `app/agent.py`, `app/registry.py` |
| Zu große Ergebnisse | Tool-Ergebnisse über `TOOL_RESULT_MAX_CHARS` (12 000 Zeichen) werden gekürzt und als `truncated` markiert; lehnt das LLM die Anfrage trotzdem als zu groß ab, endet sie mit einer Antwort, die ihre Unvollständigkeit nennt (AK-26) | `app/agent.py`, `app/registry.py` |
| Depot-Szenario | Schritt-Limit 8 → 24, Zeitlimit je Frage (`REQUEST_TIMEOUT_SECONDS`), bei Limit eine Teilantwort „ermittelt / fehlt“ statt leer (EC-8); Wertpapiere ohne Kurs werden in `calculate_value` als `without_price` geführt; fester Hinweis „Bestand aus den Abrechnungen berechnet, kann abweichen“ und Nennung der ISINs ohne Kurs, unabhängig vom Wortlaut des Modells (AK-12) | `app/agent.py`, `app/local_tools.py` |
| Mess-Skript | **Inhaltsquote und Quellenquote getrennt**; die Quelle zählt nur im Antworttext, bei allen Zielen gleich (AK-4, AK-5); Ergebnisdatei mit Antworttext, Tool-Aufrufen und Fehlertext (AK-23); `--summarize` bildet das Mittel mehrerer Läufe (AK-24); Ergebnisordner `results/` per `.gitignore` ausgeschlossen (AK-6) | `alice-agent-eval/app/` |
| Test der `.env.example` | Dienst-Adressen, Ports und Modell werden gegen Dockerfiles der Nachbardienste und die Chat-Vorlage geprüft (AK-27) | `alice-agent-pai/tests/test_deployment.py` |

Unverändert: Katalogformat und Beispiel-Korpus, Compose-Profil `agent-spike` (ohne Profil startet nichts, keine nginx-Route, keine veröffentlichten Ports, `restart: "no"`), SSE-Ziel `alice-chat-stream`, Cloud-Sub-Agent mit nur der ISIN.


## 2. Papier-Bewertung

Grundlage: öffentliche Dokumentation und Paketangaben (Stand Dezember 2026); die Zellen der vier Fremd-Kandidaten sind **nicht praktisch geprüft** (wo unsicher: „laut Doku“); Pydantic AI ist praktisch erprobt (Runde 1 und 2). **Neu: die Zeile bzw. Spalte `alice-chat-stream` (Ist)**, jede Zelle mit der belegenden Stelle im Code (`docker/compose/automations/alice-chat-stream/app/…`). Skala je Kriterium: 2 = gut/erfüllt, 1 = mit Einschränkung, 0 = schwach. DeepSeek Harness ist ausgeschieden (Abschnitt 3); seine Zellen bleiben als Historie stehen.

### K.-o.-Kriterien

| Kandidat             | Tool-Erweiterbarkeit (neues Tool ohne Umbau des Kerns)                                                                                                                                                      | Cloud-LLM als Sub-Agent, Datenweitergabe kontrollierbar                                                                                                                                                       |
| -------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| ~~DeepSeek Harness~~ (ausgeschieden) | **erfüllt** — beliebige MCP-Server (`dsh-mcp-client`, Streamable HTTP/stdio) erscheinen als `mcp__<server>__<tool>`; Python/TS-Tools nur über MCP oder eigenes Plugin. *Praktisch bestätigt (Abschnitt 3).* | **erfüllt** — der Cloud-Zugang ist ein Tool, das nur die ISIN als Parameter kennt und den `claude -p`-Prompt selbst baut; der Harness reicht nichts anderes durch. *Praktisch bestätigt.*                     |
| **Pydantic AI**      | **erfüllt** — Funktions-Tools mit eigenem JSON-Schema (`Tool.from_schema`), dynamisch aus Daten registrierbar; MCP-Client vorhanden. *Praktisch bestätigt.*                                                 | **erfüllt** — wie oben: Tool mit einem einzigen Parameter; zusätzlich Agent-als-Tool-Muster für einen echten LLM-Sub-Agenten. *Praktisch bestätigt.*                                                          |
| LangGraph            | erfüllt — Tools als LangChain-Tools oder über MCP-Adapter; neue Knoten/Tools ohne Umbau, aber im Graph zu verdrahten.                                                                                       | erfüllt — Sub-Graph oder Tool mit eng gefasster Signatur.                                                                                                                                                     |
| OpenAI Agents SDK    | erfüllt — Funktions-Tools, MCP, Agents-as-Tools.                                                                                                                                                            | erfüllt, **mit Auflage**: Das eingebaute Tracing sendet standardmäßig an die OpenAI-Plattform und müsste für private Daten abgeschaltet werden (`set_tracing_disabled`), sonst fließen Tool-Ein-/Ausgaben ab. |
| smolagents           | erfüllt im `ToolCallingAgent`; der `CodeAgent` führt vom Modell erzeugten Code aus (Sandbox nötig)                                                                                                          | erfüllt nur im `ToolCallingAgent`-Modus; im `CodeAgent` ist die Datenweitergabe schwer kontrollierbar.                                                                                                        |
| `alice-chat-stream` (Ist) | **mit Einschränkung** — ein neues Archiv- oder Wiki-Tool braucht Schema (`_archive_schema`/`_wiki_schema`, `tools.py:125`/`:266`), den Eintrag in `ARCHIVE_TOOLS`/`WIKI_TOOLS` (`tools.py:41`/`:46`) und einen Statustext (`streaming.py:160`); der Kern (`execute_tool`, `tools.py:362`) bleibt. Ein Tool mit anderer Anbindung braucht einen neuen Zweig in `execute_tool`. Keine deklarative Registry. | **nicht erfüllt** — kein Cloud-Zugang im Code (kein `claude`/Anthropic-Bezug in `app/`); es gibt genau einen LLM-Endpunkt (`OLLAMA_URL`, `streaming.py:37`) und keine Sub-Agent-Funktion, damit auch keine Kontrolle der Datenweitergabe. |

Kein Kandidat fällt auf Papier durch die K.-o.-Kriterien.

### Bewertungsmatrix (übrige Kriterien, je Zelle mit Begründung)

| Kriterium                                                  | ~~DeepSeek Harness~~ (ausgeschieden)                                                                                                                                                                                   | Pydantic AI                                                                                                      | LangGraph                                                                       | OpenAI Agents SDK                                                                              | smolagents                                                                   | `alice-chat-stream` (Ist) |
| ---------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------- | ------------------------------------------------------------ |
| **Planung, Sub-Agents, Tools (MCP/Python)**                | **2** — To-do/Plan-Modus, Sub-Agents, Workflows, MCP                                                                                                                                               | **2** — Tool-Schleife, Agent-Delegation, `pydantic-graph`, MCP                                                   | **2** — Graph mit Knoten/Sub-Graphs, MCP-Adapter                                | **2** — Handoffs, Agents-as-Tools, MCP                                                         | **2** — eingebaute Planung (`planning_interval`), MCP über `ToolCollection`  | **1** — Tool-Schleife mit höchstens `MAX_TOOL_ROUNDS = 4` Runden (`streaming.py:62`, Schleife `:383`), mehrere Tool-Aufrufe je Runde, letzte Runde ohne Tools (`FINAL_ROUND_HINT`); keine Planung, keine Sub-Agents, kein MCP (Tools sind Python-Code) |
| **SSE-Streaming, Sessions/Gedächtnis**                     | **1** — Sessions als JSONL eingebaut, aber Headless nur One-Shot; Web/Streaming läuft über eigenes JSON-RPC/Web-Profil, nicht SSE im Alice-Format                                                  | **1** — Stream-Events vorhanden, Nachrichtenverlauf wird übergeben; Persistenz und SSE-Mapping baut Alice selbst | **2** — Checkpointer (Sessions), mehrere Stream-Modi                            | **2** — Sessions (SQLite o. ä.) und Stream-Events eingebaut                                    | **1** — Streaming und Speicher rudimentär                                    | **2** — SSE im Format der WebApp (`/stream/chat`, `main.py:401`; Ereignisse token, thinking, tool_start, tool_end, vision_results, wiki_pages, done); Sessions, Arbeitsgedächtnis, Profil und Langzeit-Recall (`memory.py:140`, `:164`, `:293`) |
| **Modellwahl je Aufgabe, lokales LLM (OpenAI-kompatibel)** | **2** — `dsh-llm-pi-ai`: eigene Routen mit `baseURL`; Modell je Agent; Thinking per `compat` steuerbar *(praktisch bestätigt)*                                                                     | **2** — `OpenAIChatModel` mit eigener `base_url`, Modell je Agent *(praktisch bestätigt)*                        | **2** — über LangChain-Chat-Modelle (`ChatOpenAI(base_url=…)`)                  | **1** — eigene `base_url` per Chat-Completions-Modell möglich, Responses-API ist der Hauptpfad | **2** — `OpenAIServerModel`/LiteLLM mit eigener URL                          | **1** — lokales LLM über die OpenAI-kompatible API (`streaming.py:37`, `:386`), aber ein Modell für alles (`OLLAMA_MODEL`, auch für Sitzungstitel `memory.py:549`); keine Modellwahl je Aufgabe |
| **i18n der Ausgaben**                                      | **2** — Persona/System-Prompt konfigurierbar (Sprache als Variable) *(bestätigt)*                                                                                                                  | **2** — System-Prompt je Anfrage *(bestätigt)*                                                                   | **2** — Prompt-Sache                                                            | **2** — Prompt-Sache                                                                           | **2** — Prompt-Sache                                                         | **2** — Sprache des Nutzers aus dem Profil (`sprache`) wählt die LLM-Anweisung (`memory.py:74`) und die Sprache der Vorlagen-Antworten (`calendar_replies`, `lists_replies`) |
| **Ausführungs-Logs, Tracing**                              | **2** — dauerhaftes Ereignisprotokoll je Session (Tools mit Ein-/Ausgabe, Token-Zähler)                                                                                                            | **2** — vollständiger Nachrichtenverlauf je Lauf, optional OpenTelemetry/Logfire                                 | **1** — Callbacks lokal; Komfort-Tracing vor allem über LangSmith (kommerziell) | **1** — eingebaut, aber Ziel ist die OpenAI-Plattform; lokale Prozessoren nötig                | **1** — Schritt-Log vorhanden, OTel über Zusatzpaket                         | **1** — je Antwort Tool-Name, Argumente und eine 300-Zeichen-Vorschau des Ergebnisses in `alice.messages` (`streaming.py:593`, `:726`, `main.py:377`), Prometheus-Zähler (`metrics.py`), Admin-Ansicht der Sessions; kein vollständiger Kontext, keine vollständigen Ergebnisse |
| **Lizenz**                                                 | **2** — MIT                                                                                                                                                                                        | **2** — MIT                                                                                                      | **2** — MIT                                                                     | **2** — MIT                                                                                    | **2** — Apache-2.0                                                           | **2** — eigener Code, keine Rahmenwerk-Lizenz; Kernabhängigkeiten FastAPI/httpx (BSD/MIT) |
| **Reifegrad, Wartung**                                     | **0** — Version 0.2.2-rc.5 (Developer Preview), viele Pakete 0.0.x-rc, Breaking Changes zu erwarten                                                                                                | **2** — Version 2.x, sehr aktive Pflege                                                                          | **2** — Version 1.x, sehr aktiv, großes Ökosystem                               | **2** — junges, aber vom Hersteller aktiv gepflegtes SDK                                       | **1** — aktiv, aber Schwerpunkt Forschung/Demo                               | **2** — läuft produktiv (Sprache, HA, Kalender, Listen, Timer), 20 Testdateien in `tests/`; Wartung liegt vollständig bei uns, kein Upstream |
| **Passung zum Stack (Python/FastAPI)**                     | **0** — Node/TypeScript, ein CLI-Produkt statt Bibliothek: Einbettung durch Prozess je Anfrage (~1,7 s Kaltstart), Coding-Agent-Voreinstellungen (11 Tools abzuschalten), zweite Laufzeit im Stack | **2** — Python, Pydantic/httpx wie die vorhandenen Dienste, läuft direkt im FastAPI-Dienst                       | **1** — Python, aber schwere LangChain-Abhängigkeiten und Graph-Modellierung    | **1** — Python, aber OpenAI-zentriert                                                          | **1** — Python, aber Code-Ausführung passt schlecht zu einem Haushaltsdienst | **2** — Python/FastAPI, derselbe Dienst, in dem der Agent heute läuft |
| **Summe (max. 16)**                                        | **11**                                                                                                                                                                                             | **15**                                                                                                           | **14**                                                                          | **13**                                                                                         | **12**                                                                       | **13** |

Die Summen zählen alle acht Kriterien gleich; sie sind eine Orientierung, kein Urteil. Ein Kriterium ändert die Rangfolge deutlich: **Reifegrad** (DeepSeek Harness 0). Der Favorit gewinnt auf Papier nur bei Tracing und Sub-Agents, nicht bei Reife und Stack-Passung.

**Lesart der Chat-Spalte:** Die Chat-Version erreicht **13 von 16 Punkten**, Pydantic AI 15. Hinter Pydantic AI liegt sie bei den K.-o.-Kriterien (Cloud-Sub-Agent fehlt ganz, Tool-Erweiterung nur mit Einschränkung) und bei Planung/Sub-Agents, Modellwahl je Aufgabe und Tracing. **Vor** Pydantic AI liegt sie bei SSE im Alice-Format, Sessions und Gedächtnis, weil Pydantic AI beides nicht mitbringt, und gleichauf bei i18n, Lizenz, Stack-Passung. Beim Reifegrad ist sie wegen des produktiven Betriebs gleichauf; die Wartung liegt bei uns.

## 3. Ausscheiden von DeepSeek Harness und Auswahl (AK-2)

**DeepSeek Harness ist aus dem Repo entfernt** (Container-Verzeichnis `alice-agent-dsh/`, seine Tests, die Makefile- und README-Zeilen). Begründung (Spec, Entscheidung 2026-12-07): kein Qualitätsvorsprung in der ersten Runde (auch nach Korrektur der Tool- und Quellenfehler ist nichts belegt, das für den Harness spricht), langsamer (Median 14,5–16,1 s gegen 10,1–13,4 s), das Depot-Szenario endete ohne Antwort, und auf Papier ist es bei Reife (Developer Preview, 0.2.2-rc) und Stack-Passung (Node/TypeScript, ein CLI-Produkt statt Bibliothek) am schwächsten. Geblieben sind der Prototyp auf Pydantic AI und die Chat-Version als Vergleichsziel. LangGraph entfällt als Nachrücker (Spec).

## 4. Aufwandsschätzung (AK-20, AK-21, AK-22)

**Größenstufen** (geänderte plus neue Codezeilen ohne Tests): klein bis 200, mittel bis 1.000, groß darüber. Die Zeilenzahlen sind Schätzungen der Factory aus dem vorhandenen Code (Dateigrößen: `streaming.py` 732, `main.py` 855, `tools.py` 478, `memory.py` 575, `ha_path.py` 862, `calendar_tools.py` 514, `calendar_replies.py` 345, `lists_tools.py` 505, `lists_replies.py` 607, `timers.py` 1.057, `timer_scheduler.py` 442, `admin_dashboard.py` 538); sie sind keine Tagesangaben.

### Weg A: Chat ausbauen — für jedes Kriterium, in dem der Chat hinter Pydantic AI liegt

| Nr. | Kriterium | Was fehlt | Was zu bauen ist | Stufe | Betroffene Dateien | Codeumfang | Risiko |
| --- | --------- | --------- | ---------------- | ----- | ------------------ | ---------- | ------ |
| A1 | K.-o.: Cloud-LLM als Sub-Agent | kein Cloud-Zugang, keine kontrollierte Datenweitergabe | Tool mit eng gefasster Signatur (nur ISIN, Prompt im Code gebaut) und `claude -p`-Aufruf wie im Prototyp (`alice-agent-pai/app/cloud.py`, ca. 60 Zeilen übernehmbar); Dispatch-Zweig, Statustext, Image mit `claude`, Volume für den Login; Protokoll der Cloud-Aufrufe | klein | neu `app/cloud.py`; `app/tools.py`, `app/streaming.py` (Status), `Dockerfile`, `compose.yml` | ca. 100 | mittel: Login im Container; Freigabe und Protokoll als Produktfunktion folgen in PROJ-136 |
| A2 | K.-o.: Tool-Erweiterbarkeit | jedes neue Tool braucht Schema, Namensmenge, Dispatch und Statustext an vier Stellen | tools.py auf eine deklarative Registry umstellen (Name, Dienst, Schema, Statustext in einem Eintrag), die Schemas aus Daten laden | klein | `app/tools.py` (478 Zeilen), `app/streaming.py` (Statusfunktionen `:160`–`:306`) | ca. 150 | niedrig: `test_archive_tools.py`, `test_wiki_tools.py` sichern das Verhalten |
| A3a | Planung, Sub-Agents, Tools: Tool-Schleife | nur 4 Runden fest verdrahtet (`MAX_TOOL_ROUNDS`), zu große Tool-Ergebnisse laufen ungekürzt ins Kontextfenster (in Runde 1 überschritt der Chat es bei 3 Anfragen) | Rundenlimit konfigurierbar, Ergebnisse kürzen und markieren, Kontextfehler des LLM abfangen (wie `registry.limit_result` und `_is_context_error` im Prototyp) | klein | `app/streaming.py` (Schleife `:383`, Tool-Nachricht `:600`) | ca. 100 | niedrig |
| A3b | Planung, Sub-Agents, Tools: Planung und Delegation | kein Plan-Schritt, keine Sub-Agents, kein MCP | Plan-/Delegationsschicht neben der Schleife: Teilaufgaben an eigene LLM-Läufe mit eigener Tool-Auswahl übergeben, Ergebnisse zusammenführen; SSE-Ereignisse dafür (PROJ-135) | mittel | `app/streaming.py` (732 Zeilen, Schleife eng verzahnt mit erzwungener Kalender-/Listen-Runde `calendar_tools.round_tools`), neu `app/agents.py`, `app/main.py` | ca. 600 | **hoch**: der Kern ist eng mit Kalender-/Listen-Vorlagenantworten (`:560`–`:585`) und Sprachausgabe verwoben; jede Änderung kann Voice und HA-Pfade treffen |
| A4 | Modellwahl je Aufgabe | ein Modell global (`OLLAMA_MODEL`), Titel und Chat gleich | Modell je Aufgabe konfigurierbar (Chat, Titel, Sub-Agent, Cloud) | klein | `app/streaming.py:37`, `app/memory.py:30`, `:549`, `.env.example` | ca. 60 | niedrig |
| A5 | Ausführungs-Logs, Tracing | nur 300 Zeichen Ergebnisvorschau, kein Kontext, keine vollständigen Ergebnisse | Ausführungsprotokoll je Anfrage (Kontext, Tool-Aufrufe mit vollen Ein- und Ausgaben, Cloud-Prompts) in einer Tabelle, dazu Ansicht im Admin-Dashboard | mittel | `sql/init-schema.sql`, `app/streaming.py` (`:593`), `app/main.py` (`:343`–`:381`), `app/admin_dashboard.py` | ca. 400 | mittel: Schema-Migration; das Protokoll enthält private Daten (Zugriff, Aufbewahrung) |

**Summe Weg A:** klein 4 Punkte (A1, A2, A3a, A4: ca. 410 Zeilen), mittel 2 Punkte (A3b, A5: ca. 1.000 Zeilen), groß 0; **gesamt ca. 1.400 Zeilen**.

### Weg B: Umzug auf Pydantic AI — für jede Funktion der Chat-Version

„übernehmbar“ = Code läuft unverändert weiter und wird nur eingehängt; „neu anzubinden“ = vorhandene Logik, aber neue Schnittstelle zum Framework; „neu zu bauen“ = Verhalten muss im neuen Kern nachgebaut werden.

| Nr. | Funktion (Quelle im Code) | Einordnung | Stufe | Betroffene Dateien | Codeumfang | Risiko |
| --- | ------------------------- | ---------- | ----- | ------------------ | ---------- | ------ |
| B1 | Archiv-, Wiki- und Kalender-Lesen-Tools (`tools.py`) | **übernehmbar**: Registry und Aufrufe stehen im Prototyp; dazu Rollenprüfung (`archive_access`, PROJ-121) je Anfrage und Ausgabekürzung | klein | `alice-agent-pai/app/{registry,agent}.py` → Chat-Dienst | ca. 200 | niedrig (Paritätstest vorhanden) |
| B2 | SSE zur WebApp im Alice-Format (`streaming.py`, `main.py:401`) | **neu zu bauen**: Pydantic-AI-Stream-Ereignisse auf token, thinking, tool_start, tool_end, done abbilden; Denktext (`reasoning_content`) getrennt streamen | mittel | `app/streaming.py` (ersetzt), `app/main.py`, `frontend/src/hooks/useChatSessions.ts` (Vertrag, bleibt) | ca. 500 | **hoch**: WebApp und Voice hängen am Ereignisformat |
| B3 | Sessions, Arbeitsgedächtnis, Profil, Recall, `remember`/`recall`, Titel (`memory.py`) | **übernehmbar** (framework-unabhängig); **neu anzubinden**: Verlauf als `message_history`, zwei Tools | klein | `app/memory.py` (unverändert), neuer Anschluss im Kern | ca. 150 | niedrig |
| B4 | Sprache und Rechte des Nutzers (`auth.py`, `memory._llm_instruction_for`, PROJ-121) | **übernehmbar**; **neu anzubinden**: Tool-Liste und System-Prompt je Anfrage | klein | `app/auth.py`, Kern | ca. 80 | niedrig |
| B5 | Home-Assistant-Schnellpfad und -Tool (`ha_path.py`, 862 Zeilen) | **übernehmbar** (läuft vor dem LLM, framework-unabhängig); Tool `home_assistant` neu anzubinden | klein | `app/ha_path.py`, `app/main.py:475` | ca. 100 | mittel: Antwortzeit der Sprachsteuerung darf nicht leiden |
| B6 | Kalender anlegen/ändern/löschen mit Bestätigungs-Ticket, erzwungene Tool-Runde, Vorlagenantworten, offene Rückfragen (`calendar_tools.py`, `calendar_replies.py`) | **neu zu bauen**: die Tools sind übernehmbar, die **Steuerung** (`force_decision`, `round_tools`, `halt_tools`, Antwort aus Vorlage statt LLM-Runde) sitzt in der Schleife und fehlt in Pydantic AI | mittel | `app/calendar_tools.py`, `app/calendar_replies.py`, Kern | ca. 400 | **hoch**: Löschbestätigung zweistufig, Live-Befunde vom 2026-10-05 sind in den Regeln verarbeitet |
| B7 | Listen: Tools und Vorlagenantworten, Agenda (`lists_tools.py`, `lists_replies.py`) | **neu zu bauen**: wie B6, Steuerung in der Schleife | mittel | `app/lists_tools.py`, `app/lists_replies.py`, Kern | ca. 300 | mittel |
| B8 | Timer (`timers.py`, `timer_scheduler.py`, Endpunkte `/stream/timers*`) | **übernehmbar** (eigene Module); Tool-Anbindung klein | klein | `app/timers.py`, `app/timer_scheduler.py`, `app/main.py:683`–`:855` | ca. 40 | niedrig |
| B9 | Voice-Anbindung (`source=esphome:<raum>`, kein Markdown, Satz-für-Satz, `conversation_end`, `LinkStripper`) | **neu anzubinden** im neuen SSE-Mapping | klein | `app/main.py`, `app/streaming.py`, Kern | ca. 200 | mittel: Verhalten im Raum nur live prüfbar |
| B10 | Admin-Endpunkte (`/admin/*`, `admin_dashboard.py`) | **übernehmbar**, wenn der Dienst bleibt | klein | `app/admin_dashboard.py`, `app/main.py:134`–`:320` | ca. 40 | niedrig |
| B11 | Metriken (`metrics.py`, Prometheus) | **neu anzubinden**: Zähler an die Tool- und Anfrage-Hooks | klein | `app/metrics.py`, Kern | ca. 60 | niedrig |
| B12 | Karten und Links (`vision_results`, `wiki_pages`, `wiki_page_ids`, `_extract_vision_results`) | **übernehmbar** (reine Funktionen über Tool-Ergebnisse) | klein | `app/streaming.py:126`, `:694` | ca. 60 | niedrig |
| B13 | Schutzmaßnahmen der Schleife (`_is_degenerate`, `max_tokens` je Runde, letzte Runde ohne Tools, Kontext-Schutz) | **neu zu bauen**; Kontext-Schutz und Limits stehen im Prototyp | klein | Kern | ca. 150 | mittel |

**Summe Weg B:** klein 10 Punkte (B1, B3, B4, B5, B8, B9, B10, B11, B12, B13: ca. 1.080 Zeilen), mittel 3 Punkte (B2, B6, B7: ca. 1.200 Zeilen), groß 0; **gesamt ca. 2.300 Zeilen** (ohne Portierung der Chat-Tests auf den neuen Kern).

### Gegenüberstellung

| | Weg A: Chat ausbauen | Weg B: Umzug auf Pydantic AI |
| --- | --- | --- |
| Summe nach Größenstufen | 4 klein (ca. 410 Zeilen), 2 mittel (ca. 1.000 Zeilen) | 10 klein (ca. 1.080 Zeilen), 3 mittel (ca. 1.200 Zeilen) |
| Gesamtumfang | ca. 1.400 Zeilen | ca. 2.300 Zeilen (rund 900 mehr als bei A) |
| Größte Risiken | A3b: Planung in einer Schleife, die mit Kalender-/Listen-Vorlagen und Voice verwoben ist; A5: Protokoll mit privaten Daten | B2: SSE-Vertrag zu WebApp und Voice; B6: Kalender-Steuerung (Bestätigung, erzwungene Runde); Regressionen in produktiv genutzten Funktionen |
| Was danach weiter fehlt | MCP-Anbindung, ein Rahmenwerk, das Planung und Sub-Agents pflegt (alles bleibt eigener Code und eigene Wartung) | Sessions/Gedächtnis (bleiben eigener Code, Pydantic AI hat sie nicht), verlässliche Quellenangabe (Prompt-/Tool-Frage, nicht Rahmenwerk); die Abhängigkeit von Major-Versionen des Rahmenwerks |
| Regressionsrisiko für Bestand | gering bis mittel (nur A3b berührt den Kern) | hoch (der Kern wird ersetzt; HA, Kalender, Listen, Timer, Voice müssen wieder gleich arbeiten) |

**Empfehlung der Factory (vor den Messläufen, auf Papier):** **Weg A.** Er kostet etwa 900 Zeilen weniger, berührt den produktiven Kern nur an einer Stelle (A3b) und liefert die beiden K.-o.-Lücken (Cloud-Sub-Agent, Tool-Registry) mit etwa 250 Zeilen. Pydantic AI würde vor allem Planung/Sub-Agents und Tracing „geschenkt“ geben (A3b + A5, ca. 1.000 Zeilen); dem stehen bei Weg B die Nachbauten von SSE, Kalender- und Listen-Steuerung (B2, B6, B7, ca. 1.200 Zeilen) mit hohem Regressionsrisiko gegenüber. **Weg B lohnt sich nur**, wenn die Hürde genommen ist (Inhaltsquote mindestens 80 % und höchstens 5 Punkte unter dem Chat, beide Szenarien bestanden) **und** Quellenquote oder Antwortzeit des Prototyps deutlich besser sind. Die Messwerte entscheiden darüber; diese Empfehlung beruht nur auf der Code- und Papierlage und ist keine Messaussage.

## 5. Prototyp-Doku

### Pydantic AI (`alice-agent-pai`)

- **Endpunkt:** `POST /ask` mit `{"question": "..."}` → `{"answer", "sources", "tool_calls", "cloud_calls", "duration_ms"}`; `GET /health`. `tool_calls` enthält je Aufruf `name`, `arguments`, `result` (so, wie das Modell es sah, ggf. gekürzt), `ms` (AK-10); `cloud_calls` den **vollständigen Prompt** jedes `claude -p`-Aufrufs. `sources` ist nur Zusatzinformation (IDs aus Tool-Ergebnissen) und zählt in der Messung nirgends.
- **Kern:** `app/agent.py` baut je Frage einen `Agent` mit `OpenAIChatModel` (eigene `base_url`, Client-Key). System-Prompt mit Datum, Wochentag, Uhrzeit und Zeitzone (`TIMEZONE`, Standard `Europe/Berlin`).
- **Tools (AK-9):** `app/tools.json` = 13 Tools des Chats für `haushalt`, wortgleich; `tests/test_tools_parity.py` lädt `tools.py` und `calendar_tools.py` des Chats aus dem Repo (ohne Datenbank) und vergleicht Namen, Beschreibungen und Parameter, einmal an der Registry und einmal an dem, was das LLM tatsächlich bekommt (Pydantic AI ergänzt nur `additionalProperties: false`). Zusätzlich nur die Prototyp-Tools `cloud_research_price(isin)` und `calculate_value(positions)`. **Ändert der Chat ein Tool (EC-9), schlägt der Test fehl; dann `tools.json` nachziehen und erst dann messen.**
- **Kalender (AK-11):** `range` nur mit den Werten des Schemas (`today`, `tomorrow`, `day_after_tomorrow`, `this_week`, `next_week`, `date`, `next`); andere Werte werden abgewiesen, das Modell bekommt die erlaubten Werte.
- **Zu große Ergebnisse (AK-26):** Ergebnisse über `TOOL_RESULT_MAX_CHARS` werden gekürzt (`truncated`, `excerpt`) mit dem Auftrag an das Modell, keine Vollständigkeit zu behaupten; die Antwort bekommt zusätzlich einen festen Hinweis. Lehnt das LLM trotzdem mit einem Kontextfehler ab, antwortet der Prototyp mit „ermittelt / unvollständig“.
- **Depot (AK-12, EC-6–EC-8):** Das LLM fragt `query_securities`, ruft je ISIN genau einmal `cloud_research_price` und übergibt alles an `calculate_value`. Das Cloud-Tool hat einen Parameter (`isin`, Formatprüfung), der Code baut den Prompt; anderes, das das Modell mitschickt, wird verworfen. Ohne Kurs: `price_unavailable`, das Wertpapier wird ohne Wert genannt. Fester Hinweis zum berechneten Bestand und Nennung der ISINs ohne Kurs im Code. Limits: `MAX_AGENT_STEPS` 24, `CLOUD_TIMEOUT_SECONDS` 90 je ISIN, `REQUEST_TIMEOUT_SECONDS` 600 je Frage; bei Limit eine Teilantwort statt leer.
- **Konfiguration (AK-14):** nur Umgebungsvariablen (`.env.example`): LLM-URL, Client-Key, Modell, `LLM_THINKING`, Tool-Dienste, `TOOL_USER_ID`, `CALENDAR_TOKEN`, `CLAUDE_BIN`, Limits, `TIMEZONE`, `ANSWER_LANGUAGE`.
- **Betrieb (AK-13):** Compose-Profil `agent-spike`, healthy über `/health`, keine nginx-Route, keine veröffentlichten Ports, `restart: "no"`; `claude` 2.1.336 im Image. Bleibt bis PROJ-134 im Repo.

### Mess-Skript (`alice-agent-eval`)

- **Katalogformat (JSON):** `{"version": 1, "questions": [{"id", "category", "question", "core": [...], "sources": [...]}]}`; `category` ∈ `dokument`, `mehrschrittig`, `mail`, `wiki`. `core`: jeder Eintrag muss im Antworttext stehen, eine Unterliste heißt „eine dieser Varianten“. `sources`: mindestens eine muss **im Antworttext** genannt sein (Titel, ID oder Wiki-Link).
- **Zwei Werte je Frage, bei jedem Ziel nach derselben Regel:** *Inhalt richtig/falsch* (Kernaussage im Antworttext, zählt für die Hürde) und *Quelle genannt/nicht genannt* (nur im Antworttext; Quellenlisten, Tool-Ergebnisse und Vorschaukarten zählen nie; wird nur berichtet). Fehler oder Zeitüberschreitung: beide falsch, Fehlertext in der Ergebnisdatei, Lauf geht weiter.
- **Ausgabe:** je Frage beide Werte und die Antwortzeit; Inhalts- und Quellenquote gesamt und je Kategorie; Median und Maximum der Antwortzeit.
- **Ergebnisdatei** (`--json-out`): je Frage Bewertung, Antworttext, Tool-Aufrufe (soweit das Ziel sie liefert: Prototyp mit Argumenten und Ergebnis, Chat-Stream nur Name, Suchbegriff, Ausgang und Kurzfassung), mitgelieferte Quellen (nur zur Ansicht) und Fehlertext. **Enthält private Daten.** Ablage in `alice-agent-eval/results/` (gitignoriert), nie committen.
- **Mittel über Läufe:** `python -m app.measure --summarize a.json b.json c.json` gibt je Ziel das Mittel von Inhaltsquote und Quellenquote (gesamt und je Kategorie) und der Antwortzeiten aus, mit den Einzelwerten.
- **Ziele:** `--target prototype --url <basis>` (`POST /ask`) und `--target chat-stream --url <basis>` (SSE; JWT aus `CHAT_STREAM_TOKEN`; `--chat-path /stream/chat` beim direkten Zugriff auf den Container). Beim Chat-Stream bilden nur `token`-Ereignisse die Antwort (kein Denktext).
- **Ungültiger Katalog:** Abbruch vor dem Lauf mit Meldung, die die Frage benennt, Exit-Code 2.
- **Echter Katalog** (30 Fragen): nur lokal und unverändert, per `--catalog <Pfad außerhalb des Repos>` oder in `alice-agent-eval/catalogs/` bzw. `catalog.local.json` (gitignoriert).

## 6. Mock-Testergebnisse (Factory)

Die Factory spricht kein produktives LLM, kein echtes `claude` und keine produktiven Dienste: LLM = OpenAI-kompatibler Fake-Server (deterministisches Skript je Frage, lehnt auf Wunsch zu große Anfragen mit Kontextfehler ab), Tools = Mock mit dem Beispiel-Korpus (prüft den `range`-Wert des Kalenders), Cloud = Fake-`claude`. **Das sind Funktionsbelege, keine Aussage über die Antwortqualität.**

| Check | Ergebnis |
| ----- | -------- |
| `alice-agent-eval` (pytest) | ✅ 32 bestanden: Katalog-Validierung, getrennte Bewertung von Inhalt und Quelle (Quelle nur im Antworttext), Prototyp- und SSE-Ziel, Fehler/Zeitüberschreitung, Ergebnisdatei, Mittel über Läufe, `.gitignore` |
| `alice-agent-pai` (pytest) | ✅ 37 bestanden: Paritätstest der Tools, Kalender-Zeiträume, Datum im Kontext, Depot mit mehreren Wertpapieren (eines ohne Kurs), Kontext-Überlauf, Schritt-/Zeitlimit, `.env.example` gegen Nachbardienste, Ende-zu-Ende mit dem Mess-Skript |
| Container-Test des Prototyps (Build, Healthcheck, Rauchtest, `claude` im Image) | ✅ im `factory-verify` des Pull Requests (Container-Test `alice-agent-pai`; Ergebnis im PR-Text unter „Checks“) |
| `scripts/test-node-services.sh` ohne Node-Dienst | ✅ „No Node service, nothing to test“ |

Zuordnung zu den Akzeptanzkriterien: AK-3/-4/-5/-7/-8/-23/-24 in `alice-agent-eval/tests/test_catalog.py` und `test_measure.py`; AK-6 (`.gitignore`) in `test_measure.py`; AK-9 `test_tools_parity.py`; AK-10, AK-11, AK-12, AK-25, AK-26, EC-6 bis EC-8 in `alice-agent-pai/tests/test_agent.py`; AK-13, AK-14, AK-27 in `test_deployment.py` und `container-smoke.sh`.

Nicht live geprüft: echtes LLM, echte Tool-Dienste, echtes `claude`, Gateway-Client-Key (Live-Tests AK-16 bis AK-19 liegen beim Menschen).

## 7. Anleitung für die Messläufe (Mensch, nach dem Deploy)

**Regeln:** Läufe nur ohne Chat-Nutzung und bei angehaltener Hintergrundverarbeitung (EC-5). Ist ein Tool-Dienst nicht erreichbar, zählen die betroffenen Fragen falsch; dann den Lauf wiederholen, bevor gemittelt wird (EC-4). Vor jedem Messlauf muss der Paritätstest grün sein (EC-9): `pytest` in `alice-agent-pai/tests/test_tools_parity.py`.

**Thinking-Modus (beide Ziele gleich!):** Der Prototyp läuft mit `LLM_THINKING=false` (sendet `enable_thinking=false`). Der Chat hat in der Vorlage `OLLAMA_THINK=true`. Für die Messung beide **ohne Thinking**: in der `.env` von `alice-chat-stream` `OLLAMA_THINK=false` setzen und den Container neu starten (nach den Läufen zurücksetzen). Alternativ beide mit Thinking: `LLM_THINKING=true` im Prototyp (dann `LLM_TIMEOUT_SECONDS` und die Zeitlimits der Messung erhöhen). Welche Einstellung galt, im Ergebnisbericht vermerken.

### Einmalig vorbereiten

1. **Gateway-Client** `agent-pai` (Klasse `interactive`) in `/srv/warm/llm-gateway/clients` ist seit Runde 1 vorhanden; ein Eintrag `agent-dsh` wird aufgeräumt (Abschnitt 10).
2. **`.env`** aus `.env.example` (lokal im Repo anlegen, gitignoriert, mit `sync-compose` auf den Server): `LLM_API_KEY`, `TOOL_USER_ID` (Nutzer der Rolle `haushalt`/`admin`), `CALENDAR_TOKEN` (JWT dieses Nutzers; für lange Läufe ausreichend lange gültig). Neu in Runde 2 optional: `TIMEZONE`, `TOOL_RESULT_MAX_CHARS`, `REQUEST_TIMEOUT_SECONDS`.
3. **Claude-Login** (nur Depot-Szenario): `/srv/warm/alice/claude`, siehe Abschnitt 10.
4. `./scripts/sync-compose.sh`; Image neu bauen (Abschnitt 10).
5. **Katalog** (30 Fragen) lokal, z. B. `~/alice-agent-catalog.json`.

### Prototyp starten und stoppen

```bash
cd /srv/compose/automations/alice-agent-pai && docker compose --profile agent-spike up -d --build
docker ps --filter name=alice-agent-pai --format '{{.Names}} {{.Status}}'      # „healthy“
# ... messen ...
cd /srv/compose/automations/alice-agent-pai && docker compose --profile agent-spike down
```

### Messen: je Ziel dreimal, dann mitteln (AK-16, AK-17, AK-24)

```bash
EVAL=/srv/compose/automations/alice-agent-eval        # bzw. Pfad des Repos auf dem Server
mkdir -p "$EVAL/results"
run() { docker run --rm --network backend -v "$EVAL":/eval -v ~/alice-agent-catalog.json:/catalog.json:ro \
  -e CHAT_STREAM_TOKEN -w /eval python:3.12-slim sh -c \
  "pip install -q 'httpx>=0.27,<0.29' && python -m app.measure $*"; }

export CHAT_STREAM_TOKEN=<jwt eines haushalt/admin-Nutzers>
for n in 1 2 3; do
  run --catalog /catalog.json --target chat-stream --url http://alice-chat-stream:8003 --chat-path /stream/chat --json-out /eval/results/chat-$n.json
done
for n in 1 2 3; do
  run --catalog /catalog.json --target prototype --url http://alice-agent-pai:8071 --json-out /eval/results/pai-$n.json
done
run --summarize /eval/results/chat-1.json /eval/results/chat-2.json /eval/results/chat-3.json
run --summarize /eval/results/pai-1.json /eval/results/pai-2.json /eval/results/pai-3.json
```

Die Zusammenfassung gibt je Ziel das **Mittel** von Inhaltsquote und Quellenquote (gesamt und je Kategorie) und der Antwortzeiten aus. Fehlbewertungen prüfst du in den Ergebnisdateien (`answer`, `tool_calls`, `error` je Frage). Die Dateien enthalten private Daten: im Ordner `results/` lassen (gitignoriert), danach löschen.

### Szenarien (AK-18)

```bash
ask() { docker run --rm --network backend curlimages/curl -s -m 400 -H 'content-type: application/json' \
  -d "{\"question\": \"$2\"}" "$1/ask"; }
for q in "Welche Termine habe ich morgen?" "Welche Termine habe ich übermorgen?" "Welche Termine habe ich nächste Woche?"; do
  ask http://alice-agent-pai:8071 "$q"; done           # tool_calls[0].name == calendar_list_events, arguments.range gültig
time ask http://alice-agent-pai:8071 "Was ist mein Depot bei <Bank X> aktuell wert?"   # innerhalb von 5 Minuten
```

Prüfpunkte Depot: je Wertpapier mit Kurs Stückzahl, Kurs, Wert, dazu die Summe; ein Wertpapier ohne Kurs ist ohne Wert genannt; Hinweis, dass der Bestand aus den Abrechnungen berechnet ist; jeder Eintrag in `cloud_calls[].prompt` enthält nur eine ISIN. Die Wertpapierdaten sind bis PROJ-147 fehlerhaft: Geprüft wird der Mechanismus, nicht die Richtigkeit des Gesamtwerts.

## 8. Ergebnisse der zweiten Runde (vom Menschen auszufüllen — AK-16, AK-17, AK-18)

Gemessen am 2026-12-07. Eingestellter Thinking-Modus beider Ziele: **aus**. LLM-Hintergrunddienste waren während der Läufe angehalten.

| Ziel | Lauf | Inhaltsquote | Quellenquote | dokument (Inhalt/Quelle) | mehrschrittig | mail | wiki | Antwortzeit Median / Max |
| ---- | ---- | ------------ | ------------ | ------------------------ | ------------- | ---- | ---- | ------------------------ |
| `alice-chat-stream` | 1–3, Mittel | 93,3 % (96,7 / 86,7 / 96,7) | 32,2 % | 100 / 41,7 % | 93,3 / 0 % | 83,3 / 50,0 % | 94,4 / 55,6 % | 14,4 s / 41,4 s |
| Pydantic-AI-Prototyp | 1–3, Mittel | 92,2 % (90,0 / 93,3 / 93,3) | 57,8 % | 100 / 95,8 % | 90,0 / 13,3 % | 83,3 / 77,8 % | 94,4 / 61,1 % | 11,5 s / 34,9 s |

| Szenario | Ergebnis |
| -------- | -------- |
| Kalender: morgen / übermorgen / nächste Woche | Bestanden (16–20 s, jeweils gültiger Zeitraum-Wert). Schönheitsfehler: bei „nächste Woche“ falscher Wochentag in der Überschrift |
| Depotwert (Mechanismus, ≤ 5 Minuten) | Erster Lauf nicht bestanden (138 s, Befund 1). Nach dem Fix **bestanden** (145 s): je Wertpapier Stückzahl, Kurs, Wert und Summe; Wertpapiere ohne EUR-Kurs ohne Wert genannt; Hinweis auf den berechneten Bestand; je Cloud-Aufruf nur eine ISIN |

### Befunde der zweiten Runde

1. **Fehler in `alice-search-tools` (betrifft auch den produktiven Chat):** Der Filter `transaction_type` von `query_securities` liefert nie Treffer. Die Alias-Tabelle übersetzt `buy`/`sell` nach `Kauf`/`Verkauf`, in der Datenbank stehen aber `buy`/`sell`. Das Depot-Szenario scheitert daran: Der Bestand lässt sich ohne Kauf/Verkauf-Filter nicht bilden, die ungefilterten Listen sind zu groß und werden gekürzt.
2. **Erfundene Antworten ohne Tool-Aufruf:** je 2 von 90 bei beiden Zielen, mit konkreten Beträgen oder Daten. Kriterium für PROJ-134.
3. **Gekürzte Tool-Ergebnisse:** beim Prototyp in 12 von 90 Antworten ausgewiesen (eine davon zusätzlich am Limit), beim Chat in keiner.
4. Keine Fehler oder Abbrüche in den 180 Messanfragen.

Befund 1 ist behoben (`fix(PROJ-128)`, 2026-12-07, deployt). Die Messläufe wurden nicht wiederholt; sie liefen vor dem Fix mit demselben Fehler für beide Ziele.

## 9. Entscheidung (AK-19, vom Menschen)

**Hürde** (Spec): Pydantic AI nimmt sie, wenn (1) die Inhaltsquote im Mittel ≥ 80 % ist, (2) sie höchstens 5 Prozentpunkte unter der des Chats liegt und (3) beide Szenarien bestanden sind. Genommen: der Mensch wählt Weg A oder B anhand von Abschnitt 4 (Quellenquote und Antwortzeit ohne feste Schwelle). Nicht genommen: Weg A. Beide Ziele unter 80 %: Weg A; der Bericht nennt die Fragen, an denen beide scheitern (EC-3).

**Stand 2026-12-07:** (1), (2) und (3) erfüllt (Depot-Szenario nach dem Fix, siehe Abschnitt 8). **Hürde genommen**, der Mensch wählt Weg A oder B.

**Entscheidung (2026-12-07, Mensch): Weg A — der bestehende Chat (`alice-chat-stream`) wird ausgebaut, kein Umzug auf Pydantic AI.**

Begründung:
- Pydantic AI antwortet nicht richtiger (Inhaltsquote 92,2 % gegen 93,3 %).
- Weg A ist der kleinere Eingriff (ca. 1.400 gegen 2.300 Zeilen, Abschnitt 4) mit deutlich geringerem Risiko für Voice, Kalender, Listen und Timer.
- Für Weg B sprachen die Quellenquote (57,8 % gegen 32,2 %) und die Antwortzeit (Median 11,5 s gegen 14,4 s). Das wiegt den Umzug nicht auf; die Quellenangabe ist vermutlich eine Frage der Prompts und Tool-Ergebnisse (nicht geprüft).

Mitzunehmen nach PROJ-134: verlässliche Quellenangabe als Kriterium; keine Antworten mit Fakten ohne Tool-Aufruf (Befund 2 in Abschnitt 8); die Lücken von Weg A aus Abschnitt 4. Der Prototyp ist gestoppt, sein Code wird mit PROJ-134 entfernt. Danach `/refine PROJ-134`.

### Deployment der zweiten Runde (2026-12-07)

PR #58 deployt: `sync-compose`, Prototyp mit Profil `agent-spike` neu gebaut, Smoke-Test über Kalender, Wiki und Rechnungssuche ohne Fehler. Container, Image und Verzeichnis von DeepSeek Harness auf dem Server entfernt. Abweichung von Abschnitt 7: Die Ergebnisse liegen außerhalb von `/srv/compose` (`~/alice-agent-results`), weil `sync-compose` sie sonst löscht.

## 10. Deploy-Schritte (Mensch, nach dem Merge)

Keine Datenbank-Migration, kein Frontend, keine nginx-Änderung, keine n8n-Workflows.

1. **Sync und Image:** `./scripts/sync-compose.sh` (bringt die neue `alice-agent-eval` und den geänderten Prototyp auf den Server; der Sync löscht `alice-agent-dsh/` dort mit, kontrollieren). Dann `cd /srv/compose/automations/alice-agent-pai && docker compose --profile agent-spike build` (neue Abhängigkeit `tzdata`, neue `tools.json`) und mit Profil starten.
2. **`.env`** des Prototyps behält die Werte der ersten Runde; die Vorlage wurde nur um optionale Zeilen ergänzt. `MAX_AGENT_STEPS` aus der alten `.env` entfernen oder auf 24 anheben, sonst bleibt das Schrittlimit bei 8.
3. **Aufräumen des ausgeschiedenen Prototyps (DeepSeek Harness):**
   ```bash
   ssh ki.lan 'cd /srv/compose/automations/alice-agent-dsh 2>/dev/null && docker compose --profile agent-spike down --rmi local'   # Container und Image
   ssh ki.lan 'docker rm -f alice-agent-dsh 2>/dev/null; docker rmi alice-agent-dsh-alice-agent-dsh 2>/dev/null'                  # falls noch vorhanden
   ssh ki.lan 'rm -rf /srv/compose/automations/alice-agent-dsh'                                                                    # Verzeichnis auf dem Server
   ```
   - **Gateway-Client:** Zeile `agent-dsh  interactive  <key>` aus `/srv/warm/llm-gateway/clients` entfernen und `alice-llm-gateway` neu starten (liest Clients nur beim Start); Key in der Liste „gateway ready“ prüfen.
   - **Lokale Konfiguration:** `docker/compose/automations/alice-agent-dsh/.env` (gitignoriert, liegt im lokalen Arbeitsverzeichnis, nach dem Pull ohne Rest-Verzeichnis) löschen: `rm -rf docker/compose/automations/alice-agent-dsh`.
4. **Claude-Login** für das Depot-Szenario (falls noch nicht geschehen):
   ```bash
   ssh -t ki.lan 'docker run --rm -it --entrypoint claude -v /srv/warm/alice/claude:/root/.claude alice-agent-pai-alice-agent-pai'
   ```
   `/login` eingeben, im Browser bestätigen, mit `/exit` beenden.
5. **Messen** nach Abschnitt 7, Ergebnisse in Abschnitt 8 eintragen, Entscheidung in Abschnitt 9, danach `/refine PROJ-134`.

## 11. Ergebnisse und Befunde der ersten Runde (nicht verwertbar)

> **Nicht verwertbar.** Die Prototypen hatten nicht die produktiven Tools, die Quellen wurden ungleich bewertet (siehe Befunde 1 und 2 unten). Die Tabelle bleibt zur Nachvollziehbarkeit erhalten; die zweite Runde misst unter gleichen Bedingungen neu.


### Messwerte der ersten Runde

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

## 12. Deployment der ersten Runde (historisch)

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
