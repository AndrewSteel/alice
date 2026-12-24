# PROJ-138: Session-API + Session-Cleanup als Service

**Erstellt:** 2026-12-24
**Phase:** 4.5

<!-- Der Status steht nur in features/INDEX.md. Diese Datei schreibt nur der Mensch (/write-spec, /refine). -->

## Abhängigkeiten
- Benötigt: PROJ-51 (Chat-Speicher-Klassifizierung, `features/old/`) — `session_type` `llm`/`ha_only` und `expires_at` in `alice.sessions`
- Benötigt: PROJ-135 — gespeicherte Agent-Schritte (`tool_calls` mit `v = 2`), die die Nachrichtenliste als `steps` ausliefert
- Teilt sich mit PROJ-140 (Postfach-API als Service) die nginx-Location `/api/webhook/alice/`: diese Location bleibt mit PROJ-138 unverändert stehen (die Postfach-API läuft noch darüber) und entfällt erst mit PROJ-142
- Wird benötigt von: PROJ-142 (n8n-Abschaltung) — löscht die dann inaktiven Workflows `alice-session-api` und `alice-session-cleanup`

## Ausgangslage
Heute liefern zwei n8n-Workflows die Sessions der WebApp:
- `alice-session-api` (vier Webhooks unter `/api/webhook/alice/sessions`): Liste der eigenen Sessions, Nachrichten einer Session, Titel ändern, Session löschen. Die Nutzer-ID wird aus dem JWT gelesen, **ohne die Signatur zu prüfen**; fehlt das Token, bricht der Workflow mit einem Fehler ab (Frontend sieht 500).
- `alice-session-cleanup` (täglich 03:00): löscht `ha_only`-Sessions mit abgelaufenem `expires_at`; die Nachrichten fallen per Fremdschlüssel mit weg.

Dieses Feature löst beide ab: gleiche Funktionen, gleiche Antwortformate, neuer Pfad ohne „webhook“, echte JWT-Prüfung, saubere Fehlercodes.

## User Stories
- Als angemeldeter Nutzer der WebApp möchte ich in der Sidebar meine Chat-Sessions sehen (neueste Aktivität oben), damit ich frühere Gespräche wiederfinde.
- Als angemeldeter Nutzer möchte ich eine Session öffnen und ihren Verlauf samt gespeicherten Agent-Schritten sehen, damit ich ein Gespräch fortsetzen oder nachlesen kann.
- Als angemeldeter Nutzer möchte ich eine Session umbenennen, ohne dass sie dadurch in der Liste nach oben springt.
- Als angemeldeter Nutzer möchte ich eine Session löschen, damit sie samt Nachrichten verschwindet.
- Als Nutzer möchte ich sicher sein, dass niemand mit einem gefälschten Token meine Sessions lesen, ändern oder löschen kann.
- Als Betreiber möchte ich, dass abgelaufene Kurz-Sessions (`ha_only`) weiterhin jede Nacht automatisch gelöscht werden — ohne n8n.

## Außerhalb des Umfangs
- Neue Funktionen: Suche, Paging, Mehrfach-Löschen, Archivieren, Export (bewusst 1:1-Ablösung)
- Admin-Sicht auf fremde Sessions — gibt es schon in `alice-agent` (`/api/stream/admin/sessions`) und bleibt unverändert
- Anlegen von Sessions und Schreiben von Nachrichten — macht weiterhin `alice-agent` beim Chat
- Änderung der Aufbewahrungsregel (30 Tage für `ha_only`, `llm` unbegrenzt) oder Bereinigung von `llm`-Sessions
- Prüfung, ob das Token serverseitig widerrufen wurde (`alice.auth_sessions`) — wie bei `alice-agent` zählen Signatur und Ablaufzeit
- Deaktivieren/Löschen anderer n8n-Workflows, Entfernen der nginx-Location `/api/webhook/alice/` und Löschen der Workflow-JSONs (PROJ-140 bzw. PROJ-142)
- Übersetzung der heute fest verdrahteten deutschen Fehlertexte in `frontend/src/services/api.ts` (eigenes Feature PROJ-177)
- Parallelbetrieb alter und neuer API

## Akzeptanzkriterien

### Sessions auflisten
- [ ] AK-1: Angenommen Nutzer A hat Sessions vom Typ `llm`, Sessions mit `session_type` NULL und Sessions vom Typ `ha_only`, und Nutzer B hat eigene Sessions, wenn A mit gültigem JWT `GET /api/sessions` aufruft, dann antwortet die API mit 200 und `{"sessions": [...]}`, das genau die `llm`- und NULL-Sessions von A enthält (keine `ha_only`-Sessions, keine Sessions von B).
- [ ] AK-2: Angenommen die Antwort aus AK-1, dann hat jeder Eintrag die Felder `session_id` (Text), `title` (Text oder null), `started_at` und `last_activity` (Zeitstempel als Text), und die Einträge sind nach `last_activity` absteigend sortiert.
- [ ] AK-3: Angenommen Nutzer A hat keine Sessions, wenn A `GET /api/sessions` aufruft, dann antwortet die API mit 200 und `{"sessions": []}`.

### Nachrichten einer Session
- [ ] AK-4: Angenommen Session S gehört Nutzer A und hat Nachrichten, wenn A `GET /api/sessions/messages?session_id=S` aufruft, dann antwortet die API mit 200 und `{"messages": [...]}`, aufsteigend nach `timestamp` sortiert, jeder Eintrag mit `role`, `content`, `timestamp`, `msg_type` und `steps`.
- [ ] AK-5: Angenommen eine Nachricht hat in `tool_calls` ein Array mit Einträgen mit `v = "2"` und Einträgen ohne `v = "2"`, wenn ihre Session abgefragt wird, dann enthält `steps` nur die Einträge mit `v = "2"` in ihrer ursprünglichen Reihenfolge und jeweils ohne das Feld `result_preview`; hat eine Nachricht keine solchen Einträge oder ist `tool_calls` kein Array, ist `steps` null.
- [ ] AK-6: Angenommen Session S gehört Nutzer B, wenn Nutzer A `GET /api/sessions/messages?session_id=S` aufruft, dann antwortet die API mit 403 und `{"error": "Forbidden"}` und liefert keine Nachrichten.
- [ ] AK-7: Angenommen eine gültige, aber nicht vorhandene Session-ID, wenn ein Nutzer ihre Nachrichten abfragt, dann antwortet die API mit 403 (wie bei einer fremden Session).
- [ ] AK-8: Angenommen Session S gehört Nutzer A und ist vom Typ `ha_only`, wenn A ihre Nachrichten abfragt, dann antwortet die API mit 200 und den Nachrichten (die Typ-Filterung gilt nur für die Liste, wie bisher).

### Session umbenennen
- [ ] AK-9: Angenommen Session S gehört Nutzer A, wenn A `PATCH /api/sessions` mit `{"session_id": S, "title": "Neu"}` aufruft, dann ist der Titel von S in der Datenbank „Neu“ und die API antwortet mit 200 und `{"ok": true}`.
- [ ] AK-10: Angenommen der Aufruf aus AK-9, dann ist `last_activity` von S unverändert (Umbenennen ändert die Reihenfolge der Liste nicht).
- [ ] AK-11: Angenommen ein Titel mit mehr als 255 Zeichen, wenn A ihn per PATCH setzt, dann wird er auf die ersten 255 Zeichen gekürzt gespeichert und die API antwortet mit 200.
- [ ] AK-12: Angenommen Session S gehört Nutzer B oder existiert nicht, wenn A sie per PATCH umbenennen will, dann antwortet die API mit 403 und `{"error": "Forbidden"}`, und keine Session wird geändert.

### Session löschen
- [ ] AK-13: Angenommen Session S gehört Nutzer A und hat Nachrichten, wenn A `DELETE /api/sessions?session_id=S` aufruft, dann antwortet die API mit 204 ohne Inhalt, und S sowie alle ihre Nachrichten sind aus der Datenbank verschwunden.
- [ ] AK-14: Angenommen Session S gehört Nutzer B oder existiert nicht, wenn A sie löschen will, dann antwortet die API mit 403 und `{"error": "Forbidden"}`, und nichts wird gelöscht.

### Authentifizierung und Eingaben
- [ ] AK-15: Angenommen ein Aufruf eines der vier Endpunkte ohne `Authorization`-Header, dann antwortet die API mit 401 und greift nicht auf Session-Daten zu.
- [ ] AK-16: Angenommen ein JWT mit gültigem Aufbau, aber falscher Signatur (z. B. mit fremdem Schlüssel signiert oder Payload nachträglich geändert), wenn damit einer der vier Endpunkte aufgerufen wird, dann antwortet die API mit 401 und liefert bzw. ändert keine Daten.
- [ ] AK-17: Angenommen ein korrekt signiertes, aber abgelaufenes JWT, wenn damit einer der vier Endpunkte aufgerufen wird, dann antwortet die API mit 401.
- [ ] AK-18: Angenommen `session_id` fehlt oder ist keine gültige UUID, wenn Nachrichten abgefragt, eine Session umbenannt oder gelöscht werden soll, dann antwortet die API mit 400 (keine 500, keine Datenbank-Fehlermeldung in der Antwort).
- [ ] AK-19: Angenommen ein PATCH-Body ohne `title` oder mit leerem Titel, dann verhält sich die API wie bisher: der Titel wird auf den leeren Text gesetzt und die API antwortet mit 200.
- [ ] AK-20: Angenommen ein Wert für `session_id` oder `title`, der SQL-Sonderzeichen enthält (z. B. `'; DROP TABLE ...`), dann wird er nur als Wert behandelt: der Titel wird wörtlich gespeichert bzw. die Session-ID ergibt 400, und keine Tabelle wird verändert.

### Routing und Frontend
- [ ] AK-21: Angenommen die nginx-Konfiguration, dann leitet sie `/api/sessions` und `/api/sessions/messages` (GET, PATCH, DELETE, OPTIONS mit CORS wie die übrigen API-Locations) an den neuen Dienst weiter, und die Location `/api/webhook/alice/` bleibt unverändert bestehen.
- [ ] AK-22: Angenommen das gebaute Frontend, dann rufen Sidebar-Liste, Session öffnen, Umbenennen und Löschen nur noch `/api/sessions…` auf und nicht mehr `/api/webhook/alice/sessions…`; das Frontend verarbeitet die Antworten unverändert (gleiche Formate).
- [ ] AK-23: Angenommen eine 401-Antwort der neuen API, dann leitet das Frontend wie bei den anderen APIs auf die Anmeldung um (bestehendes Verhalten von `fetchWithAuth`).

### Session-Cleanup
- [ ] AK-24: Angenommen `ha_only`-Sessions mit `expires_at` in der Vergangenheit, `ha_only`-Sessions mit `expires_at` in der Zukunft, `ha_only`-Sessions ohne `expires_at` und `llm`-Sessions (auch mit gesetztem `expires_at` in der Vergangenheit), wenn der Cleanup läuft, dann sind genau die abgelaufenen `ha_only`-Sessions samt Nachrichten gelöscht und alle anderen unverändert.
- [ ] AK-25: Angenommen ein Cleanup-Lauf, dann schreibt der Dienst die Zahl der gelöschten Sessions ins Log (auch wenn sie 0 ist).
- [ ] AK-26: Angenommen die Standardkonfiguration, dann läuft der Cleanup einmal täglich um 03:00 Ortszeit; die Uhrzeit ist per Konfiguration änderbar.
- [ ] AK-27: Angenommen der Dienst lief zur Cleanup-Zeit nicht, wenn er später startet, dann holt er den Lauf nicht beim Start nach; der nächste planmäßige Lauf löscht alle bis dahin abgelaufenen Sessions mit.
- [ ] AK-28: Angenommen ein Cleanup-Lauf läuft, wenn gleichzeitig ein Chat-Stream über `alice-agent` läuft, dann wird der Chat-Stream nicht spürbar verzögert (Cleanup ohne LLM, ein kurzer Löschvorgang).

### Betrieb
- [ ] AK-29: Angenommen `make up`, dann startet der Dienst, der die Session-API und den Cleanup bereitstellt, mit; ohne laufendes n8n funktionieren alle vier Endpunkte und der Cleanup.
- [ ] AK-30: Angenommen die Deploy-Schritte im PR, dann enthalten sie das Deaktivieren der n8n-Workflows `alice-session-api` und `alice-session-cleanup` (durch den Menschen); die Workflow-JSONs bleiben in `workflows/`.

### Live-Test nach Deploy
- [ ] AK-31 (Live-Test nach Deploy): In der WebApp lädt die Sidebar die eigenen Sessions, eine Session lässt sich öffnen (inkl. gespeicherter Agent-Schritte), umbenennen (bleibt an ihrer Position) und löschen; in der Browser-Netzwerkansicht laufen alle Aufrufe über `/api/sessions…`.
- [ ] AK-32 (Live-Test nach Deploy): Nach dem ersten nächtlichen Lauf steht im Log des Dienstes die Zahl der gelöschten `ha_only`-Sessions, und in der Datenbank gibt es keine `ha_only`-Session mit `expires_at` vor dem Laufzeitpunkt mehr.

## Edge Cases
- EC-1: PostgreSQL nicht erreichbar → die Endpunkte antworten mit 503 (keine 500 mit Stacktrace); ein Cleanup-Lauf, der deshalb scheitert, wird geloggt und beim nächsten planmäßigen Lauf erledigt.
- EC-2: Session wird gelöscht, während ein anderer Tab ihre Nachrichten lädt → das Laden liefert 403 oder die bis dahin gelesenen Nachrichten, nie einen Fehler 500.
- EC-3: Chat schreibt gerade in eine Session, die der Nutzer löscht → die Session ist danach weg; was `alice-agent` danach tut, ist nicht Teil dieses Features (Verhalten wie heute).
- EC-4: Sehr lange Session (Hunderte Nachrichten) → wird ohne Paging komplett geliefert (wie heute).
- EC-5: Benutzer wird gelöscht → seine Sessions fallen per Fremdschlüssel weg (wie heute), die API muss nichts tun.
- EC-6: JWT mit gültiger Signatur, aber Nutzer-ID, die es nicht (mehr) gibt → Liste leer (200), Nachrichten/Umbenennen/Löschen 403.
- EC-7: Zwei Cleanup-Läufe überschneiden sich (z. B. mehrere Instanzen) → kein Fehler, jede abgelaufene Session wird höchstens einmal gelöscht.
- EC-8: Rolle des Nutzers: jeder angemeldete Nutzer sieht und verwaltet nur seine eigenen Sessions, unabhängig von der Rolle; Admins sehen über diese API keine fremden Sessions.

## Technische Anforderungen
- Kein n8n: Session-API und Cleanup laufen in einem Python-Dienst nach Stack (`docs/stack.md`); ob eigener Container oder Teil eines bestehenden Dienstes, entscheidet die Factory in `design.md`.
- JWT-Prüfung mit dem RS256-Public-Key wie bei `alice-agent` (Signatur und Ablaufzeit).
- Datenbankzugriffe nur mit gebundenen Parametern (kein Zusammenbauen von SQL aus Eingaben).
- Der Chat-Stream darf durch Listenabfragen oder den Cleanup nicht blockiert werden.
- Der Dienst startet mit `make up`.
- Antwortformate (Felder, Sortierung, Statuscodes 200/204/403) gleich wie im n8n-Workflow, außer wo diese Spec es ausdrücklich ändert (401, 400, 503, `last_activity` beim Umbenennen).

## Offene Fragen
- Keine

## Product Decisions
- Neuer Pfad `/api/sessions` statt `/api/webhook/alice/sessions`: „webhook“ ist ein n8n-Begriff und soll nach der Ablösung nicht im Frontend bleiben; die Umstellung im Frontend ist klein. Die Location `/api/webhook/alice/` bleibt wegen PROJ-140 und entfällt mit PROJ-142 (2026-12-24)
- 1:1-Ablösung ohne neue Funktionen; korrigiert werden nur Mängel: Signaturprüfung des JWT, 401 statt 500 bei fehlendem/ungültigem Token, 400 bei fehlender oder ungültiger `session_id` (2026-12-24)
- Umbenennen ändert `last_activity` nicht mehr: eine umbenannte Session soll nicht in der Sidebar nach oben springen, die Reihenfolge folgt der letzten Nachricht (2026-12-24)
- Nicht vorhandene Session = 403 wie fremde Session: die API verrät nicht, ob eine Session-ID existiert (2026-12-24)
- Cleanup-Regel unverändert (nur abgelaufene `ha_only`), täglich 03:00 konfigurierbar, Anzahl ins Log, kein Nachholen beim Start: ein verpasster Lauf wird vom nächsten miterledigt; die Überschneidung mit dem nächtlichen Reconcile (PROJ-120) ist unkritisch, da ein kurzer Löschvorgang ohne LLM (2026-12-24)
- Keine Vorgabe zum Container: Architekturentscheidung der Factory (2026-12-24)
- Kein Parallelbetrieb: beide Seiten arbeiten auf derselben Tabelle, Parallelbetrieb sichert nichts ab und würde doppelt bereinigen; die n8n-Workflows werden beim Deploy deaktiviert, die JSONs löscht PROJ-142 (2026-12-24)
