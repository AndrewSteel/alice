# PROJ-135: Agent-Schritte im Chat sichtbar — Design

**Spec:** `spec.md` (Vertrag, unverändert). Kein neuer Container, keine neue Tabelle.

## Überblick

Jeder Tool-Aufruf des Agenten ist ein **Schritt**. Der Agent liefert pro Schritt sprachneutrale Daten
(Schlüssel + Parameter statt fertiger Sätze); die WebApp setzt die Texte aus der i18n-Schicht zusammen.
Dadurch folgen alle Texte der Spracheinstellung, auch nach dem Neuladen (AK-12, AK-13, AK-31).

## Stream (rückwärtskompatibel, AK-34)

`tool_start` und `tool_end` behalten alle bisherigen Felder (`status`, `query`, `summary` bleiben deutsche Texte für
alte Abnehmer wie Speech-Gateway und Eval). Neu und rein additiv:

| Event | neue Felder |
|---|---|
| `tool_start` | `id` (tool_call-ID, ordnet Start/Ende zu, EC-1), `args` (bereinigt, gekürzt), `args_raw` (nur bei ungültigem JSON, EC-3), `status_key`, `status_params`, `origin` (`own`/`mcp`/`ha_fast`), `cloud`, `provider`, `started_at` |
| `tool_end` | `id`, `duration_ms`, `summary_key`, `summary_params`, `error_key`, `error_detail` |

Der HA-Schnellweg sendet zusätzlich ein `tool_start`/`tool_end`-Paar (`home_assistant_fast`). Die Abnehmer ignorieren
beides (siehe `chat_client`), die Mehrkosten sind ein `json.dumps` von zwei kleinen Dicts (< 1 ms, AK-27).

## Bereinigung (neues Modul `steps.py`, AK-7 bis AK-9)

- Feldname enthält `token`, `password`, `passwort`, `secret`, `api_key`, `apikey`, `authorization`, `credential`
  (ohne Groß-/Kleinschreibung) → Wert wird durch den festen Platzhalter `[hidden]` ersetzt (die WebApp zeigt „verborgen“/„hidden“).
- Wert beginnt mit `Bearer `, ist ein JWT (drei Base64url-Teile) oder gleich dem Wert einer Zugangs-Umgebungsvariable
  des Agenten (Variablenname enthält TOKEN/SECRET/PASSWORD/KEY/CREDENTIAL, Wert ≥ 8 Zeichen) → ebenfalls Platzhalter.
- Zeichenketten über 200 Zeichen werden auf 200 gekürzt und mit `…` markiert; genau 200 bleibt unverändert.
- Verschachtelte Objekte/Listen werden rekursiv bereinigt (Tiefe und Anzahl begrenzt).
- Die bereinigte Fassung geht in Stream **und** Datenbank; der bisherige Roh-Eintrag `arguments` im gespeicherten
  `tool_calls`-Log wird ebenfalls durch die bereinigte Fassung ersetzt.

## Schritt-Daten (Datenbank, AK-28 bis AK-31)

Kein Schema-Umbau: `alice.messages.tool_calls` (JSONB) hat schon Platz. Pro Schritt ein Eintrag; neu sind
`v: 2`, `id`, `origin`, `started_at`, `duration_ms`, `status_key/params`, `summary_key/params`, `error_key/detail`,
`cloud`, `provider`. Die Einträge gehören zur Antwortzeile (`llm_response`) bzw. – beim Schnellweg – zur
Zeile `ha_result` (neuer Parameter von `insert_ha_result`). Voice-Sitzungen laufen durch denselben Code und
werden dadurch gleich gespeichert (AK-29).
Alte Einträge ohne `v: 2` werden von der API **nicht** ausgeliefert, die Sitzung sieht aus wie bisher (AK-30).

Bei abgebrochener Verbindung (EC-5) reicht `stream_chat` den Schritt-Log über eine vom Aufrufer gehaltene Liste nach
außen, damit `main.py` auch dann die bis dahin gelaufenen Schritte speichert.

## API zum Neuladen (AK-32, AK-33)

Der n8n-Workflow `alice-session-api` (GET Messages) liefert zusätzlich `steps` (nur `v: 2`-Einträge, ohne
`result_preview`). Der Besitzer-Check davor bleibt: nur eigene Sitzungen. Für `admin` und `haushalt` gleich.
Deploy: Workflow neu importieren (Mensch).

## Cloud-Markierung (AK-20 bis AK-25)

- `ToolSpec` bekommt `cloud: bool = False` und `provider: str | None`.
- MCP-Konfigurationseintrag bekommt `cloud` und `provider` (Felder in `MCP_SERVERS`).
- Der Kern liest beides nur über `registry.cloud_info(name)` bzw. `mcp_view.cloud_info(name)` und schreibt es in die
  Schritt-Events; nichts ist tool-spezifisch.
- WebApp: Cloud-Symbol + „Cloud“ an der Zeile, Anbieter im aufgeklappten Teil, Sammelzeile mit Symbol, Hinweis
  unter der Antwort nur bei mindestens einem erfolgreichen Cloud-Schritt der Anfrage.

## WebApp

- `Message` bekommt `step` (Details) und das Frontend-Modell `StepDetail`.
- `ToolCallMessage`: kompakte Zeile bleibt, wird per Klick/Enter/Leertaste aufklappbar (`aria-expanded`), wenn Details da
  sind (alte Zeilen: nicht aufklappbar). Argumente als „Feld: Wert“-Liste, Feldnamen eigener Tools über
  `chat.step.args.<feld>` (MCP-Schritte unverändert), Werte als reiner Text (React escaped, EC-8).
- Neue Komponente `ToolStepGroup`: nach Abschluss der Anfrage (kein laufender Schritt/Stream mehr) werden ≥ 2 aufeinander
  folgende Schritte zu „N Schritte · X s“ zusammengefasst, Warnsymbol bei Fehlern, Cloud-Symbol bei Cloud-Schritten.
- Neues Event-Handling in `api.ts`/`useChatSessions.ts`: Start/Ende werden über `id` zugeordnet (Fallback: Tool-Name wie bisher).
- Neuladen: `llm_response`/`ha_result`-Zeilen mit `steps` erzeugen vor der Antwort die Schritt-Nachrichten.
- Alle Texte in `i18n/locales/de.ts` und `en.ts` (`chat.step.*`), Zahlenformat über `Intl.NumberFormat(locale)`.

## Kompatibilität des LLM-Pfads (AK-36)

An LLM gesendete Nachrichten, Tool-Liste und Antworttext bleiben unverändert; die Schritt-Erfassung ist reine Beobachtung
um den bestehenden Aufruf. Alle bisherigen Felder des Streams und des Logs bleiben bestehen.

## Annahmen

- Fehlertext und Zusammenfassung werden aus sprachneutralen Schlüsseln gebildet; unbekannte Schlüssel (z. B. künftige Tools)
  fallen auf den mitgelieferten deutschen Text zurück statt zu brechen.
- Der Cloud-Hinweis wird in der WebApp aus den Schritten der Anfrage berechnet (nicht gespeichert), das gilt live und nach dem Neuladen gleich.

## Deployment (2026-12-19)
- Deploy auf `dev` nach Merge von PR #75, in der Reihenfolge des PR: n8n-Workflow `alice-session-api` neu importiert (liefert `steps`), `alice-agent` neu gebaut und gesund, Frontend deployt.
- Nach dem Deploy war im Browser zunächst noch der alte Frontend-Build aktiv (Browser-Cache). Das sah aus wie ein Fehler beim Neuladen (Schritte nicht zusammengefasst bzw. verschwunden); Datenbank, n8n-Ausführungen und der Build auf dem Server waren korrekt. Nach vollständigem Leeren des Browser-Caches lief alles wie vorgesehen.

### Live-Tests (2026-12-19, nach Deploy)
- **AK-37 bestanden:** Archivfrage („Was hat die Stromrechnung 2025 insgesamt gekostet?“) mit 3 bzw. 11 Tool-Aufrufen: Sammelzeile, Suchbegriffe, Zusammenfassungen und Dauer korrekt, nach Sitzungswechsel und Neuladen gleich. Die Sammelzeile steht beim Neuladen unter dem gesamten Thinking-Text vor der Antwort, weil das Thinking einer Anfrage als ein Text gespeichert wird (ohne Positionen der Aufrufe); live stehen Thinking-Abschnitte und Schritte abwechselnd. Von der Spec nicht festgelegt, so akzeptiert.
- **AK-38 bestanden:** Spracheinstellung Englisch, Anfrage auf Englisch: alle Schritt-Texte auf Englisch.
- **AK-39 nicht anwendbar (Abweichung):** Ein Schnellweg-Befehl beendet das Voice-Gespräch (`conversation_end`), eine weitere Anfrage braucht ein neues Wakeword und startet eine neue Sitzung. Eine Sitzung nur mit Schnellweg-Befehlen bleibt `ha_only`, und `ha_only`-Sitzungen bleiben in der Sitzungsliste der WebApp ausgeblendet (Entscheidung des Nutzers, 2026-12-19). Der Schnellweg-Schritt ist daher in der WebApp nicht zu sehen. Geprüft in der Datenbank: Er wird mit Befehl, Gerät (`light.buro_burolicht`), Aktion (`light.turn_on`), Ergebnis und Dauer gespeichert.
- **AK-27 live:** Schnellweg-Befehle nach den Korrekturen in 79–131 ms (6 Befehle).

### Korrekturen nach dem Deploy
- **Schnellweg fiel auf das LLM durch** (`df0495a`, `fix(PROJ-135)`): `... as steps:` aus PROJ-156 machte `steps` in `event_generator` zur lokalen Variable. `steps.ha_fast_step(...)` warf `UnboundLocalError`, nachdem Home Assistant den Befehl schon ausgeführt hatte. Folge: jeder Schnellweg-Befehl zusätzlich über das LLM (4–5 s, Begrüßung „Hallo Gast,“, bei erkannten Sprechern zweite Ausführung über das Tool `home_assistant`), gespeichert fälschlich als `HA_FAST`. Variable in `stream_steps` umbenannt, AST-Regressionstest `test_main_no_shadowing.py` (kein lokaler Name in `main.py` verdeckt ein importiertes Modul).
- **Aktion im Schnellweg-Schritt als `[hidden]`** (`e0e0db3`, `fix(PROJ-135)`): `ha_fast_step` setzte die Domäne doppelt vor den Dienst (`light.light.turn_on`), das zu lockere JWT-Muster hielt das für ein Token (hätte auch Suchbegriffe wie `mail.example.com` verborgen). Dienst wird unverändert übernommen; ein JWT wird nur erkannt, wenn Kopf und Nutzlast mit `eyJ` beginnen. Test-Fakes nutzen jetzt das echte Dienst-Format.
- **Chat-Archiv in den Einstellungen stürzte ab** (`8bb17d4`, `fix(PROJ-132)`, älter als PROJ-135): `AssistantMessage` las die aktive Sitzung mit einem Hook, der außerhalb von `ChatSessionsProvider` wirft; jede Sitzung mit LLM-Antwort ergab „Application error“. Neuer Hook `useOptionalChatSessionsContext()`; im Archiv sind Wiki-Links reiner Text. Live geprüft: Archiv funktioniert. Das Archiv zeigt die Schritte aus PROJ-135 nicht (eigener Ladeweg, von der Spec nicht verlangt).

### Folge-Features
- **PROJ-162** (Roadmap): „Ist der Brunnen eingeschaltet?“ schaltete den Brunnen über den Schnellweg ein; der Schnellweg erkennt keine Fragen (älter als PROJ-135, gleiche Fehlerklasse wie PROJ-158).
