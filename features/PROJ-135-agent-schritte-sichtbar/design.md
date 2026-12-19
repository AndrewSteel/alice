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
