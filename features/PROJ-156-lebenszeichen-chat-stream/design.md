# PROJ-156: Lebenszeichen im Chat-Stream — Design

## 1. Ansatz in einem Satz
`alice-agent` hängt an den Chat-Stream alle 5 s eine Kommentarzeile (`: keepalive`), solange sonst nichts kommt; zusätzlich überwacht er jede LLM-Runde auf Fortschritt (Abbruch nach 90 s ohne Daten, Wartezeit im LLM-Gateway zählt nicht) und meldet einmal, wenn die Anfrage hinter der eines anderen Chat-Nutzers wartet. Dafür bekommt das LLM-Gateway eine kleine Statusabfrage.

## 2. Lebenszeichen (`alice-agent`, AK-1 bis AK-5)
- Form: SSE-Kommentar `: keepalive` + Leerzeile. SSE-Parser überspringen Kommentare; WebApp (`api.ts` liest nur `data:`-Zeilen), Speech-Gateway (`httpx_sse`) und `alice-agent-eval` (`startswith("data:")`) sehen nichts davon (AK-2). Tests für Speech-Gateway und Eval.
- Neues Modul `app/liveness.py`: `with_heartbeat(quelle, intervall)` umhüllt den Strom von `stream_chat`. Es wartet auf das nächste Element; vergehen `STREAM_HEARTBEAT_SECONDS` (Standard 5, `0` = aus) ohne etwas Neues, kommt ein Lebenszeichen. Das Intervall zählt ab der letzten gesendeten Zeile (AK-1: Abstand ≤ 6 s).
- Keine Hintergrundaufgabe über das Anfrageende hinaus (AK-3, EC-1): Der Umhüller bricht seinen wartenden Schritt bei Ende, Fehler und Abbruch ab und schließt die Quelle (`contextlib.aclosing` in `main.py`). Trennt der Client, bricht Uvicorn den Stream ab, der `finally`-Zweig gibt die Reservierung frei wie bisher.
- Der HA-Schnellweg und Vorlagenantworten laufen vor `stream_chat` und bleiben unverändert (AK-4).
- Lebenszeichen werden sofort geschrieben (kein Sammeln, EC-7).

## 3. Obergrenze je LLM-Runde (AK-6 bis AK-12)
- Neu in `streaming.py`: `_RoundWatch` überwacht jeden LLM-Aufruf. Der Aufruf läuft in zwei Schritten (Warten auf den Antwortkopf, dann Zeile für Zeile). Beide Schritte laufen unter der Überwachung statt unter einem festen httpx-Lese-Timeout (der LLM-Aufruf nutzt einen eigenen Client ohne Lese-Timeout; Tools behalten ihre Timeouts).
- **Fortschritt** = jede `data:`-Zeile des LLM (Antwort-Token, Thinking, Tool-Aufruf-Fragment). Tool-Laufzeit zählt nicht, weil die Überwachung nur während eines LLM-Aufrufs läuft.
- **Beginn der 90 s:** Das Gateway hat keinen Zeitpunkt „an das LLM gegeben", den der Agent sonst sehen könnte (llama.cpp sendet den Antwortkopf erst mit dem ersten Datenblock). Deshalb gibt es im Gateway `GET /v1/reservations/<id>` (nur Schlüssel mit `reserve`): `phase` = `queued` / `running` (mit `running_s`) / `idle`, dazu `behind_chat`. Der Agent fragt, solange ein Aufruf noch nicht beantwortet ist, jede Sekunde (`LLM_STATUS_POLL_SECONDS`). Die 90 s zählen ab `running_s`; in der Warteschlange läuft die Uhr nicht (AK-7, EC-4). Antwortet das Gateway nicht auf die Statusfrage (alter Stand, Fehler), zählt die Grenze ab Aufrufbeginn (Rückfall).
- **Abbruch (AK-9):** Der offene Aufruf wird beendet (Abbruch des Wartens bzw. Schließen der Antwort). Das Gateway sieht das Trennen des Aufrufers, schließt die Verbindung zu llama.cpp, gibt den Platz frei (bestehendes Verhalten „Aufrufer weg"); der Endpunkt gibt die Reservierung im `finally` frei. Die nächste wartende Anfrage kommt ohne Verzögerung dran.
- **Meldung (AK-10, EC-2, EC-3):** `error`-Event `{"type":"error","message":"…","code":"llm_stalled"}`, danach `[DONE]`; nie ein zweites `error`, nie Text danach (die Funktion endet). Schon gestreamter Text und `final_text` bleiben erhalten.
- **Log und Zähler (AK-11):** Warnung mit `round`, `prompt_chars` (Länge der Nachrichten in Zeichen), `waited_s`, `limit_s`; Prometheus `chat_llm_stalled_total`.
- Einstellbar (AK-12): `LLM_STALL_SECONDS` (Standard 90).

## 4. Warte-Hinweis (AK-13 bis AK-17)
- Meldet das Gateway `queued` mit `behind_chat = true` und ist die Wartezeit ≥ `QUEUE_NOTICE_SECONDS` (Standard 3), sendet der Agent einmal je Anfrage `{"type":"queue_wait","anrede":"du|sie"}` (AK-13). Das Merkmal `notice_sent` lebt über alle Runden einer Anfrage.
- `behind_chat` im Gateway: der Platz gehört einer anderen Chat-Reservierung oder davor wartet ein Aufruf mit Reservierung. Hintergrund, OpenWebUI und externer Zugang tragen keine Reservierung, lösen also nichts aus (AK-14). Das Ereignis und die Statusantwort enthalten nichts über die andere Anfrage (AK-17).
- WebApp (AK-15): `queueWaiting` im Chat-Hook, Statuszeile in `MessageList` über i18n (`chat.queueWait`, de/en). Sie verschwindet beim nächsten Event (Token, Thinking, Tool, Fehler, Ende) und beim Stoppen.
- Speech-Gateway (AK-16): `chat_client` liefert `queue_wait`; die Pipeline spricht einmal `SPEECH_QUEUE_WAIT` (du/Sie) und überspringt dann die übliche Warteansage bei `thinking_start` (auch den Gruß-Ersatz; der Gruß wird dann dem ersten Satz vorangestellt, wie auf dem Weg ohne Thinking). Wie alle festen Sprachansagen des Gateways ist der Text deutsch.

## 5. Fehlermeldung bei Abbruch (AK-18 bis AK-22)
- Speech-Gateway: `error` mit `code = llm_stalled` wird als `ChatTimeout` behandelt → bestehende Ansage „Alice antwortet gerade nicht …" (AK-18). Andere Fehler wie bisher.
- WebApp: `onError(message, code)`; bei `llm_stalled` kommt der Text aus i18n (`chat.errors.llmStalled`), der gestreamte Text bleibt stehen (AK-19).
- Mit 15 s Lese-Timeout bricht das Speech-Gateway nicht ab, solange alle 5 s Daten kommen (AK-20); bleibt alles still, greift das Timeout wie heute (AK-21). `AI_TIMEOUT_SECONDS` bleibt 15 in `.env.example` und `config.py` (AK-22).

## 6. Abweichungen und Annahmen
- Das Gateway wurde um die Statusabfrage erweitert (in der Prüfung als Annahme genannt); das Reservierungsverhalten ist unverändert.
- Der Agent hat jetzt keinen festen Lese-Timeout (`OLLAMA_TIMEOUT_SECONDS`, 120 s) für LLM-Aufrufe mehr; stattdessen gilt `LLM_STALL_SECONDS`. `OLLAMA_TIMEOUT_SECONDS` gilt weiter für Verbindungsaufbau und Tools.
- Prompt-Länge im Log in Zeichen (Tokens sind vor der Antwort nicht bekannt).

## 7. Deploy-Schritte (Mensch)
1. `alice-llm-gateway` neu bauen und starten (Statusabfrage), **vor** dem Agenten.
2. `alice-agent` neu bauen und starten.
3. `alice-speech-gateway` neu bauen und starten.
4. Frontend neu bauen und ausliefern (`./scripts/deploy-frontend.sh`).
5. In der `.env` des Speech-Gateways die Übergangslösung zurücknehmen: `AI_TIMEOUT_SECONDS=60` → `15` (AK-22), danach das Speech-Gateway neu starten.
6. Neue Einstellungen sind optional (Standardwerte): `STREAM_HEARTBEAT_SECONDS`, `LLM_STALL_SECONDS`, `QUEUE_NOTICE_SECONDS`, `LLM_STATUS_POLL_SECONDS` (`alice-agent/.env.example`).

## 8. Live-Messung (AK-24, nach Deploy)
Im Befund aus PROJ-154: dritte Runde mit 20.740 Tokens (zwei `search_emails`-Ergebnisse), 14,5 s Einlesen. Dauer und Prompt-Länge der längsten Runde nach dem Deploy werden hier nachgetragen (Log `chat completed`, `llm_request` im Gateway).

## Deployment (2026-12-18)
- Deploy auf `dev` nach Merge von PR #72, in der Reihenfolge des PR: `alice-llm-gateway`, `alice-agent`, `alice-speech-gateway` neu gebaut und gesund; Frontend deployt (die neuen i18n-Texte `queueWait` und `llmStalled` liegen auf dem Server).
- `AI_TIMEOUT_SECONDS` in der `.env` des Speech-Gateways von der Übergangslösung 60 s zurück auf 15 s gesetzt (AK-22); im Container nachgeprüft: 15.
- Nach dem Deploy: keine Fehler im Log von `alice-agent`, keine 5xx in nginx.
- **Live-Tests offen:** AK-24 (Archivfrage per Voice PE mit 15 s Timeout; dabei Dauer und Prompt-Länge der längsten Runde notieren) und AK-25 (zwei Nutzer gleichzeitig, Warte-Hinweis bei mehr als 3 s Wartezeit). AK-15 und AK-19 (Statuszeile und Fehlermeldung in der WebApp) sind bisher nur per Typprüfung und Build belegt und noch nicht im Browser gesehen; sie lassen sich mit AK-25 zusammen prüfen.

### Live-Tests (2026-12-18, nach Deploy)
- **AK-24 bestanden:** Archivfrage per Voice PE mit `AI_TIMEOUT_SECONDS=15`: Die Antwort kam nach etwa 90 s, kein „Alice antwortet gerade nicht“. Dauer und Prompt-Länge je Runde sind über Voice PE nicht sichtbar und auch nicht im Log von `alice-agent`; nicht erhoben.
- **AK-25 bestanden:** Voice PE und WebApp gleichzeitig. Beide Seiten bekamen den Warte-Hinweis, je Anfrage einmal (Voice PE gesprochen, WebApp als Statuszeile, die beim ersten Thinking-Ereignis verschwindet, wie in AK-15 vorgesehen). Damit ist AK-15 auch im Browser gesehen. AK-19 (Fehlermeldung bei Abbruch) ist weiter nur per Build belegt, weil kein Abbruch auftrat.
- Beobachtung: Zwei Chat-Anfragen bekommen das LLM abwechselnd je LLM-Aufruf, nicht je ganzer Anfrage (PROJ-154 AK-5, im Gateway-Log als überlappende Reservierungen sichtbar). So gewollt: Während bei der einen Anfrage ein Tool läuft, kann die andere das LLM nutzen. Nur Hintergrunddienste warten.
- Nebenbefund: Beide Antworten endeten mit „Diese Antwort ist unvollständig …“. Ursache ist die Kürzung in `alice-agent` (`TOOL_RESULT_MAX_CHARS` 12 000 Zeichen), nicht der LLM-Kontext (65 536 Tokens): `search_emails` lieferte 22 301 Zeichen, davon rund 17 000 Zeichen Empfängerlisten von Rundmails. Folge-Feature PROJ-160.
