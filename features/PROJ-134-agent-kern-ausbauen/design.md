# PROJ-134: Agent-Kern ausbauen — Design

**Spec:** [spec.md](spec.md) · **Stand:** 2026-12-07

Der bestehende Chat `alice-chat-stream` wird ausgebaut (Weg A aus PROJ-133). Kein neuer Container, keine Schema-Migration, SSE-Format und WebApp unverändert.

## 1. Überblick

| Baustein | Was sich ändert | Ort (`docker/compose/automations/alice-chat-stream/`) |
| --- | --- | --- |
| Tool-Registry | Jedes eigene Tool ist **ein Eintrag** (`ToolSpec`: Name, Beschreibung, Parameter, Ziel, Statustext, Zugriff). Tool-Liste, Ausführung und Zugriffsprüfung leiten sich daraus ab. Doppelter Name scheitert bei der Anmeldung (EC-7) | `app/registry.py`, `app/tools.py` |
| MCP-Anbindung | MCP-Server per Konfiguration (`MCP_SERVERS`), Transport: Streamable HTTP, nur Netzwerk. Werkzeuge werden je Anfrage und Rolle gelistet, Ausfall nimmt nur die Tools des Servers weg | `app/mcp_client.py` |
| Tool-Schleife | Rundenlimit (`TOOL_MAX_ROUNDS`, Standard 4), Kürzung großer Ergebnisse (`TOOL_RESULT_MAX_CHARS`, Standard 12 000) mit festem Hinweis, Kontext-Überlauf endet mit Antwort | `app/streaming.py` |
| Modell je Aufgabe | `LLM_MODEL_CHAT`, `LLM_MODEL_TITLE`; leer = `OLLAMA_MODEL` | `app/streaming.py`, `app/memory.py` |
| Antwortregeln | Block im System-Prompt, nur mit Archivzugriff, Deutsch/Englisch | `app/memory.py` |
| HA-Tool ohne n8n | Intent-Abgleich wie der Schnellpfad, direkter HA-Aufruf, Rechteprüfung je Teilbefehl und Gerät mit `alice.check_ha_permission` | `app/ha_tool.py` |
| Aufräumen | `alice-agent-pai` entfernt; `alice-agent-eval` misst nur noch den Chat | `alice-agent-eval/`, `Makefile`, `README.md` |

## 2. Tool-Registry

- `registry.Registry` hält die Einträge in der Reihenfolge der Anmeldung. `tools.REGISTRY` enthält die bisherigen Tools (Archiv, Wiki, `remember`, `recall`, `home_assistant`) mit ihren **unveränderten** Schemas. Ein Vergleichstest (`tests/golden_tool_schema.json`, aufgenommen vor der Änderung) prüft die Tool-Listen für alle Kombinationen aus Archivzugriff und HA-Konfiguration (AK-2). Kalender- und Listen-Tools bleiben in `calendar_tools`/`lists_tools` unverändert.
- **Neues Tool = ein Eintrag**: `REGISTRY.register(ToolSpec(name, description, parameters, handler, status=…, access=…))`. Für einen internen Dienst nach dem Muster `POST <url>/internal/tools/<name>` gibt es `registry.http_service(url, unavailable, timeout)`. Der Statustext (`status`, Text oder Funktion der Argumente) erscheint im `tool_start`-Event (AK-1). Die Tools von vor PROJ-134 behalten ihre Statustexte in `streaming._build_tool_status`.
- Zugriff: `access="archive"` (admin/haushalt, PROJ-121) wird bei der Liste und bei der Ausführung geprüft; `ToolSpec.denied` ist das Ergebnis der Ablehnung (AK-3).
- Unbekannter Tool-Name: `execute_tool` liefert `{"error": "Unbekanntes Tool: …"}`, die Schleife läuft weiter (AK-4).
- `home_assistant` wird angeboten, solange `HA_URL` und `HA_TOKEN` gesetzt sind (vorher: `N8N_TOOL_HA_URL`).

## 3. MCP-Server

Konfiguration in `.env` (siehe `.env.example`): `MCP_SERVERS` = JSON-Liste mit `name`, `url`, `token_env` (**Name** der Variable mit dem Bearer-Token), `roles` (leer = nur `admin`), `tools` (optionale Beschränkung).

- **Protokoll** (selbst geschrieben, kein SDK): `initialize` → `notifications/initialized` → `tools/list` (mit Seitenfolge) → `tools/call`; Antworten als JSON oder Event-Stream; `Mcp-Session-Id` wird übernommen, bei abgelaufener Sitzung einmal neu aufgebaut.
- **Je Anfrage** wird für die Rolle des Nutzers eine Ansicht (`McpView`) gebaut: nur Server mit erlaubter Rolle werden überhaupt angesprochen (AK-6), beschränkte Tool-Listen gelten für Liste und Aufruf (AK-7). Die Rolle wird beim Aufruf erneut geprüft.
- **Namen**: unverändert, solange eindeutig. Kollidiert ein Name mit einem eigenen Tool oder einem Tool eines anderen Servers, bekommen die MCP-Tools den Präfix `<server>__` (AK-8). Die Zuordnung liegt je Anfrage in der Ansicht, nicht global.
- **Ausfall** (AK-9): Server nicht erreichbar → keine Tools, Log-Eintrag (nur Servername und Fehlerart), kurzer Negativ-Cache (`MCP_FAILURE_TTL_SECONDS`, 15 s), danach neuer Versuch ohne Neustart. Ein Aufruf bei Ausfall liefert `{"error": "mcp_unavailable"}`. Die Tool-Liste eines Servers wird `MCP_LIST_TTL_SECONDS` (60 s) zwischengespeichert.
- **Gleiche Regeln wie eigene Tools** (AK-10): Zeitlimit `TOOL_TIMEOUT_SECONDS`, Kürzung, Statustext `Rufe <tool> auf (<server>)…` bzw. `Calling …` je Sprache des Nutzers.
- **Zugangsdaten** (AK-11): nur in der Umgebung; Fehlermeldungen, Logs und Ergebnisse enthalten weder Token noch Adresse.
- Ungültige Parameterbeschreibung eines Tools → Tool ausgelassen und geloggt (EC-10). Ungültige `MCP_SERVERS` stoppen den Start mit klarer Meldung.

## 4. Tool-Schleife

- **Runden**: `TOOL_MAX_ROUNDS` (Standard 4) Runden mit Tools, dann eine letzte ohne Tools (Verhalten wie bisher).
- **Kürzung**: Ist das Ergebnis-JSON länger als `TOOL_RESULT_MAX_CHARS`, bekommt das LLM `{"truncated": true, "total_chars", "shown_chars", "note", "partial_result": <erste N Zeichen>}`; genau an der Grenze wird nicht gekürzt. Nach der Antwort wird ein **fester** Hinweis angefügt (Sprache des Nutzers; bei Sprache kurz ohne Markdown).
- **Kontext-Überlauf**: HTTP 400/413 des LLM mit Hinweis auf Kontext/Token-Grenze **nach mindestens einem Tool-Aufruf** endet mit einer festen Antwort („konnte nicht vollständig auswerten“, bisher Ermitteltes aus den Tool-Zusammenfassungen, „unvollständig“); per Sprache nur der kurze Hinweis. Alle anderen LLM-Fehler bleiben Fehler. Ein Überlauf schon in der ersten Runde (ohne Tool-Ergebnis) ist ein normaler Fehler.
- Der Hinweis wird als `token`-Event gesendet und mitgespeichert, das SSE-Format bleibt unverändert (AK-31).

## 5. HA-Tool ohne n8n

Ablauf je Teilbefehl (`ha_path.split_message`): `decide_path` (Weaviate, Schwelle `INTENT_MIN_CERTAINTY`, Raumauflösung) → unter der Schwelle: `not_recognized` (AK-22); Schloss/Alarmanlage: `confirmation_required`, keine Ausführung (AK-23); unbekannter Raum: `needs_room`. Dann je Zielgerät `alice.check_ha_permission(user, domain, entity, 'control', area)` — Ausfall der Prüfung verweigert. Nur erlaubte Geräte gehen an `execute_ha_intents` (der Code des Schnellpfads); Ergebnis je Teilbefehl mit Status (`executed`/`denied`/`failed`/…) und Text mit Gerätename (AK-19 bis AK-21). HA nicht erreichbar oder Fehler: `error: ha_failed`, keine Ausnahme (AK-24). Fehlender Befehl: `Befehl fehlt` (EC-5). Der Sprecherraum (`source=esphome:<Raum>`) wird über eine `ContextVar` aus dem Endpunkt übernommen. Der **Schnellpfad ist unverändert** (keine Rechteprüfung, wie in der Spec festgelegt).

## 6. Abweichungen und Annahmen

- Die Sprache des Nutzers für Hinweise und MCP-Statustexte kommt aus `preferences.sprache` (`de`/`en`, sonst Deutsch). Die Statustexte der bisherigen Tools bleiben deutsch (unverändert).
- Die Rolle für MCP wird nur gelesen, wenn mindestens ein MCP-Server konfiguriert ist (keine zusätzliche DB-Abfrage sonst).
- `tests/test_archive_access.py`: Die Zeilen, die `N8N_TOOL_HA_URL` bzw. `_call_n8n_ha` ersetzten, mussten auf das neue Verhalten umgestellt werden (AK-25). Alle anderen bestehenden Tests sind unverändert.
- Die Fake-MCP-Server der Tests laufen im selben Prozess (der HTTP-Client der Tests ist durchgängig ein Fake, `httpx` ist in den Tests gestubbt); sie sprechen das JSON-RPC-Protokoll inkl. Sitzungs-Header und Event-Stream.
- AK-32 bis AK-34 sind Live-Tests des Menschen; die Messwerte werden hier unter „Messwerte“ nachgetragen.

## 7. Deploy-Schritte (Mensch)

1. PR mergen, Compose-Dateien synchronisieren: `./scripts/sync-compose.sh`.
2. `.env` von `alice-chat-stream` auf dem Server anpassen: **`N8N_TOOL_HA_URL` entfernen** (wird nicht mehr gelesen); optional `TOOL_MAX_ROUNDS`, `TOOL_RESULT_MAX_CHARS`, `LLM_MODEL_CHAT`, `LLM_MODEL_TITLE` setzen (Standard = bisheriges Verhalten); `MCP_SERVERS` bleibt leer, bis ein MCP-Server angebunden wird (PROJ-150). `HA_URL` und `HA_TOKEN` müssen gesetzt sein, sonst fehlt das Tool `home_assistant`.
3. Chat neu bauen: `docker compose -f /srv/compose/automations/alice-chat-stream/compose.yml up -d --build --force-recreate`.
4. **Aufräumen `alice-agent-pai` auf dem Server:**
   - Container stoppen und entfernen: `docker rm -f alice-agent-pai`
   - Image entfernen: `docker image rm alice-agent-pai` (bzw. das Image mit dem Namen aus `docker images | grep agent-pai`)
   - Verzeichnis löschen: `/srv/compose/automations/alice-agent-pai/` (inkl. der lokalen `.env`)
   - Gateway-Client `agent-pai` entfernen: Zeile in der Client-Liste des LLM-Gateways löschen (`/srv/warm/llm-gateway/clients`), danach den Gateway neu starten.
5. Der n8n-Workflow `alice-tool-ha` wird vom Chat nicht mehr aufgerufen; er kann bleiben oder später deaktiviert werden (n8n-Monitoring bleibt bis PROJ-142).
6. Live-Tests AK-32 bis AK-34: Katalog mit `alice-agent-eval` (3 Läufe, Messbedingungen wie im Spike), danach einen vom Schnellpfad nicht erkannten, aber deutlichen HA-Befehl als Admin im Chat; in den Logs darf kein n8n-Aufruf stehen.

## 8. Messwerte (AK-32 bis AK-34)

Ausgangswerte: Inhalt 93,3 %, Quelle 32,2 %, Median 14,4 s, 2 von 90 Antworten ohne Tool-Aufruf mit Zahlen. Ziele: Inhalt ≥ 90 %, Quelle ≥ 57,8 %, Median ≤ 17,3 s, ≤ 1 Antwort ohne Tool-Aufruf mit konkreten Zahlen.

Gemessen am 2026-12-08 nach dem Deploy (inkl. Hotfix `c554c47`), Katalog mit 30 Fragen, 3 Läufe mit `alice-agent-eval`. Messbedingungen wie im Spike: Thinking aus (`OLLAMA_THINK=false`), LLM-Hintergrunddienste angehalten (`alice-image-processing`, `dms-extractor-image`, `alice-document-classify`, `alice-mail-import`, `alice-wiki-ingest`), Modell unverändert (`qwen3.8-27b`, jetzt über `LLM_MODEL_CHAT`/`LLM_MODEL_TITLE`).

| Kriterium | Ziel | Gemessen | Ergebnis |
| --------- | ---- | -------- | -------- |
| AK-32 Inhaltsquote | ≥ 90 % | 80,0 % (86,7 / 80,0 / 73,3) | ❌ |
| AK-32 Quellenquote | ≥ 57,8 % | 32,2 % (36,7 / 33,3 / 26,7) | ❌ |
| AK-32 Antwortzeit Median / Max | ≤ 17,3 s | 13,9 s / 37,1 s | ✅ |
| AK-33 Antworten mit Zahlen ohne Tool-Aufruf | ≤ 1 von 90 | 3 von 90 | ❌ |
| AK-34 HA-Befehl ohne n8n | Gerät schaltet, kein n8n-Aufruf | „Ich kann im Büro kaum noch die Tastatur erkennen, kannst du da was tun?“ → `LLM_ONLY`, `home_assistant` → `light/turn_on` direkt an HA (200), Licht an, kein n8n-Aufruf | ✅ |

Je Kategorie (Inhalt / Quelle): dokument 83,3 / 45,8 %, mehrschrittig 96,7 / 0 %, mail 44,4 / 50,0 %, wiki 83,3 / 50,0 % (Spike: 100 / 41,7, 93,3 / 0, 83,3 / 50,0, 94,4 / 55,6 %).

Befunde:

1. **Erfundene Zahlen ohne Tool-Aufruf (AK-33):** dok-8 (Lauf 1), dok-1 (Lauf 2, frei erfundene Rechnung), dok-3 (Lauf 3). Die Antwortregeln (AK-26/27) stehen im Prompt, das Modell ruft trotzdem nicht immer ein Tool auf.
2. **Mail-Fragen eingebrochen** (Inhalt 83 → 44 %): mail-2 und mail-3 in allen Läufen falsch, mail-1 und mail-5 meist; mail-5 wird mit dem Kalender statt der Mail beantwortet, mail-3 findet die Mail vom 27.10. nicht.
3. **Quellenquote unverändert**, mehrschrittige Fragen nennen nie eine Quelle; die Antwortregeln wirken dort nicht.
4. Kürzung großer Ergebnisse griff in 7 von 90 Antworten, davon nur eine falsch — nicht die Hauptursache. Langzeitgedächtnis leer, jede Frage in neuer Sitzung — keine Verfälschung über die Läufe; der Rückgang über die Läufe ist Streuung des LLM (eine Frage = 3,3 Prozentpunkte).
5. Keine Fehler oder Abbrüche in den 90 Anfragen.

**Entscheidung (2026-12-08, Mensch):** Deploy bleibt. AK-32 und AK-33 sind nicht erfüllt; die Qualitätsziele gehen in eine Folgearbeit (Spec offen).

## 9. Deployment (2026-12-08)

- Deployt von `dev` (Merge PR #60, `bf408b4`). Keine Migration, WebApp unverändert.
- `.env` `alice-chat-stream`: `N8N_TOOL_HA_URL` entfernt, `LLM_MODEL_CHAT`/`LLM_MODEL_TITLE` gesetzt, `OLLAMA_MODEL` auskommentiert (nur noch Rückfallwert).
- `alice-agent-pai`: Container war schon entfernt, Image gelöscht, Verzeichnis lokal und auf dem Server gelöscht, Gateway-Client `agent-pai` in `/srv/warm/llm-gateway/clients` entfernt und Gateway neu gestartet.
- **Befund beim Deploy — 502 nach dem Rebuild:** nginx hatte die alte IP von `alice-chat-stream` gespeichert; WebApp-Chat und Dashboard (Admin-Endpunkte) lieferten 502. Behoben mit `nginx -s reload`. Nach jedem Rebuild eines Dienstes hinter nginx ist ein Reload nötig.
- **Hotfix `c554c47` `fix(PROJ-134)`:** Jede Chat-Anfrage außerhalb des Schnellpfads brach mit „Interner Fehler beim Streaming“ ab (`UnboundLocalError: lang`). Ursache: Eine Zuweisung `lang = …` im Listen-Zweig von `event_generator` (PROJ-106) machte `lang` dort lokal; die neue Übergabe `lang=lang` an `stream_chat` lief ins Leere. Variable umbenannt (`reply_lang`), Regressionstest `test_event_generator_does_not_shadow_endpoint_variables`; 493 Tests grün.
- **Nebenbefund Schnellpfad (nicht PROJ-134):** „Ich sitze im Büro im dunkeln, mach es mal heller.“ wurde vom Schnellpfad sicher erkannt, aber als `switch` ohne Raum („In welchem Raum möchtest du den Schalter steuern?“) — Bereich falsch, Raum „Büro“ übersehen.
