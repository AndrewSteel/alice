# PROJ-154: Vorrang für den Chat im LLM-Gateway — Design

## 1. Ansatz in einem Satz
Jede Chat-Anfrage von `alice-agent` trägt eine Kennung (`X-Alice-Reservation`) an jedem LLM-Aufruf. Das Gateway reserviert das LLM beim ersten Aufruf mit dieser Kennung, bricht eine laufende Hintergrundanfrage ab und lässt bis zum Ende der Reservierung keine Hintergrundanfrage mehr durch. Es gibt keinen zusätzlichen LLM-Aufruf und keinen zusätzlichen Anruf zum Start.

## 2. Gateway (`alice-llm-gateway`)
- **Berechtigung (AK-9):** Die Clients-Datei bekommt ein optionales viertes Wort `reserve` (`chat-stream interactive <key> reserve`). Nur interaktive Aufrufer dürfen es tragen. Die Berechtigung hängt allein am Schlüssel.
- **Start (AK-1, AK-6, AK-7):** Kommt ein LLM-Aufruf mit `X-Alice-Reservation: <id>` von einem Schlüssel mit `reserve`, legt das Gateway die Reservierung an. Läuft gerade eine Hintergrundanfrage, wird sie sofort abgebrochen (Ereignis `preempt`, die Upstream-Verbindung wird geschlossen, llama.cpp bricht die Erzeugung ab). Anfragen ohne Header (HA-Schnellweg, Vorlagen, Titel) reservieren nichts. Der Header von anderen Aufrufern wird ignoriert und als `reserve_denied` gezählt (AK-8, AK-9).
- **Exklusivität (AK-2, AK-5):** Solange mindestens eine Reservierung besteht, vergibt der Scheduler den Platz nicht an Hintergrundanfragen (sie warten in der Warteschlange, AK-16). Interaktive Anfragen laufen weiter in Eingangsreihenfolge wie in PROJ-111.
- **Ende (AK-3):** `DELETE /v1/reservations/<id>` (nur Schlüssel mit `reserve`, sonst 403; ohne Schlüssel 401). Idempotent. Danach laufen wartende Hintergrundanfragen in der bisherigen Reihenfolge.
- **Zeitgrenze (AK-4, EC-4):** Jede Reservierung hat einen Timer (`RESERVATION_MAX_SECONDS`, Standard 300). Danach endet sie von selbst. Beendete Kennungen (gemeldet oder abgelaufen) werden gemerkt und reservieren nicht erneut: Die Chat-Anfrage läuft zu Ende, behält den Vorrang aus PROJ-111, wird aber nie abgebrochen.
- **Abbruch-Fehler (AK-11, EC-7):** Vor Beginn der Antwort: `503`, `error.type = "preempted"`, `error.code = "preempted_by_chat"`, Header `X-Alice-Preempted: 1`. Bei schon gestreamter Antwort: ein SSE-Frame mit demselben Fehler, danach wird die Antwort bewusst nicht ordentlich beendet (kein `[DONE]`, kein sauberes Ende). Ist die Anfrage im selben Moment fertig geworden, bekommt der Aufrufer die vollständige Antwort.
- **Zustand (EC-2):** nur im Speicher wie die Warteschlange. Gateway-Neustart = Reservierung weg.
- **Sichtbarkeit (AK-17, AK-18):** Log `outcome: "preempted"` (Aufrufer, Laufzeit bis zum Abbruch), `llm_reservation_start`, `llm_reservation_end` (Dauer, Anzahl LLM-Aufrufe, Art des Endes). Prometheus: `llm_gateway_preempted_total{caller}`, `llm_gateway_reservation_active`, `llm_gateway_reservation_seconds`, `llm_gateway_reservations_total{end}`; `/health` zeigt `reserved`.

## 3. `alice-agent`
- `streaming.Reservation` erzeugt je Anfrage eine Kennung. `stream_chat` hängt sie an jeden LLM-Aufruf der Tool-Schleife (die Reservierung beginnt so beim ersten LLM-Bedarf, AK-6; kein Zusatzaufruf, AK-10).
- Der Endpunkt `/stream/chat` gibt die Reservierung im `finally` frei (fertige Antwort, Fehler, Abbruch durch den Nutzer, Rundenlimit, Kontext-Überlauf; AK-3, EC-3). Hat die Anfrage das LLM nie gebraucht, passiert nichts. Schlägt die Freigabe fehl, endet die Reservierung nach der Zeitgrenze.
- Die Titelerzeugung (`memory._generate_title`) sendet keinen Header (AK-7).

## 4. Hintergrunddienste (AK-12 bis AK-15)
Alle erkennen die Antwort `503` + `X-Alice-Preempted: 1` (eigene Ausnahme `Preempted`, kein Unterfall der bisherigen Fehler) und geben die Arbeit mit `release` zurück: kein Fehlversuch, keine LLM-Pause. Die nächste Anfrage wartet im Gateway bis zum Ende der Reservierung (AK-16).
- `alice-image-processing`: `vision.py`/`worker.py`
- `alice-wiki-ingest`: Ingest gibt die Quelle zurück; der Lint fragt dieselbe Gruppe erneut (kein Abbruch des LLM-Teils)
- `alice-mail-import`: Einordnung (classify)
- `alice-document-classify`
Nicht angepasst (laut Spec): `dms-extractor-*`, n8n.

## 5. Tests (AK-19)
- Gateway: `tests/test_reservation.py` (Abbruch ≤ 1 s, Streaming-Abbruch, Tool-Lücke, Zeitgrenze, zwei Reservierungen, kein Header, andere Aufrufer, Berechtigung, Log/Metriken) mit Fake-LLM.
- Agent: Kennung an jedem Aufruf, Freigabe, keine Freigabe ohne LLM-Aufruf, Titel ohne Reservierung.
- Je Hintergrunddienst: Aufruf 3-mal abgebrochen → 0 Fehlversuche, keine Pause, beim 4. Mal verarbeitet.

## 6. EC-8 (LLM beendet den abgebrochenen Lauf)
Im Test mit Fake-LLM nachgewiesen: Der Abbruch schließt die Upstream-Verbindung, das Fake-LLM sieht den Abbruch (`llama.aborted`), und die Chat-Anfrage beginnt innerhalb einer Sekunde. Dass llama.cpp den Lauf bei geschlossener Verbindung wirklich beendet, ist dasselbe Verhalten, auf das PROJ-111 beim Abbruch durch den Aufrufer schon baut. Der Live-Nachweis gehört zu AK-21 (`wait_ms` im Log).

## 7. Deploy-Schritte (Mensch)
1. In `/srv/warm/llm-gateway/clients` beim Schlüssel von `alice-agent` (heute `chat-stream`) das Wort `reserve` anhängen. **Vor** dem Neustart des Agenten.
2. Gateway neu bauen/starten, dann `alice-agent`, `alice-image-processing`, `alice-wiki-ingest`, `alice-mail-import`, `alice-document-classify`.
   Reihenfolge ist unkritisch: Ein Agent ohne `reserve`-Recht läuft wie bisher, Hintergrunddienste ohne Anpassung behandeln den neuen Fehler wie einen sonstigen Fehler.
3. Optional `RESERVATION_MAX_SECONDS` in der `.env` des Gateways.

## 8. Live-Messung (AK-20 bis AK-24)
Messung 2026-12-18, 08:45 bis 09:54 UTC, `alice-agent-eval`, 30 Fragen, 3 Läufe, Thinking an, Wiki-Fenster wieder `01:00-06:00`.

**Abweichungen gegenüber der Referenz (60,96 s), die in die Bewertung gehören:**

- Keine Hintergrundlast: Der Bild-Backlog ist seit 2026-12-13 abgearbeitet (letzte Anfrage `image-processing` 21:00 UTC), der Wiki-Ingest lag außerhalb seines Fensters. Im Messfenster kamen alle 353 Gateway-Aufrufe von `chat-stream`, keine einzige Hintergrundanfrage, also auch kein Abbruch. Die Referenz lief mit laufender Bildverarbeitung.
- Der LLM-Server läuft seit 2026-12-09 mit 65.536 Tokens Kontext und `q8_0`-KV-Cache statt 32.768 und f16.

| AK | Ziel | Ergebnis | Bewertung |
| --- | --- | --- | --- |
| AK-20 Median der Antwortzeit | ≤ 30 s | 36,98 s (Läufe: 34,18 / 39,12 / 37,66 s), Maximum im Mittel 150,47 s (Referenz 60,96 s / 159,81 s) | **verfehlt**, schon ohne Hintergrundlast |
| AK-21 Wartezeit Chat-Aufrufe (`wait_ms`) | Median < 1 s | Median 0 ms, 90 % ≤ 770 ms, Maximum 1.129 ms (353 Aufrufe, 90 Reservierungen) | erfüllt, aber ohne Konkurrenz kaum aussagekräftig; unter Last belegt durch den Funktionstest (Abschnitt 9: 0 bis 1 ms statt 8 bis 11 s) |
| AK-22 Qualität | Inhalt ≥ 90 %, Quelle ≥ 85 %, Mail-Inhalt ≥ 75 %, 0 Zahlen ohne Tool | Inhalt 96,7 %, Quelle 96,7 %, Mail-Inhalt 88,9 %, 0 von 90 (jede Antwort mit mindestens einem Tool-Aufruf) | erfüllt |

Werte je Kategorie (Inhalt / Quelle, Median / Maximum der Antwortzeit über alle 3 Läufe):

- Dokument: 100 % / 100 %, 25,5 s / 50,5 s
- Mehrschrittig: 96,7 % / 93,3 %, 25,7 s / 155,0 s (Grundlage PROJ-148)
- Mail: 88,9 % / 94,4 %, 57,5 s / 161,8 s
- Wiki: 100 % / 100 %, 39,7 s / 100,8 s

Fehlschläge: `meh-10` (Lauf 1 Quelle, Lauf 2 Inhalt und Quelle), `mail-4` (Lauf 1 Inhalt), `mail-1` (Lauf 3 Inhalt und Quelle). Langsamste Antworten sind Mail-Fragen mit 6 bis 8 Tool-Aufrufen (bis 161,8 s). 9 Chat-Aufrufe endeten mit `client_abort` (der Agent hat den Stream selbst beendet), keiner davon führte zu einem Messfehler.

**AK-24 (Voice PE, 2026-12-18):** Der erste Versuch (14:20 UTC, Rechnungsfrage) endete nach 46 s mit „Alice antwortet gerade nicht“: Die dritte LLM-Runde las 20.740 Tokens Prompt (zwei `search_emails`-Ergebnisse) 14,5 s lang ein, ohne ein Token auszugeben, und das Speech-Gateway bricht nach 15 s ohne Stream-Daten ab (`AI_TIMEOUT_SECONDS`, Lese-Timeout je Pause, kein Gesamt-Timeout). Kein PROJ-154-Fehler (Wartezeit 0 ms). Abhilfe: `AI_TIMEOUT_SECONDS=60` in der `.env` des Speech-Gateways, Lebenszeichen im Stream als Folge-Feature (PROJ-156). Zweiter Versuch (14:53 UTC, Frage zum Bausparvertrag-Rückstand): richtige Antwort nach 44 s, „Einen Moment“ nach 6 s; **bestanden**. Ob „hörbar schneller als vor dem Deploy“, ist ohne Hintergrundlast und ohne Vergleichswert nicht belegbar. Nebenbefunde im selben Gespräch als eigene Roadmap-Einträge: erfundener Whisper-Text in der Folgefrage (PROJ-157), Timer-Schnellweg ohne Timer-Wort (PROJ-158), Satztrennung an Datumspunkten und Markdown in der Sprachausgabe (PROJ-159).

**Folgerung:** Der Vorrang wirkt (Wartezeit 0), die verbleibende Antwortzeit ist reine Rechenzeit des LLM (Thinking und mehrere Tool-Runden). Das 30-s-Ziel ist mit Vorrang allein nicht erreichbar.

## 9. Deployment (2026-12-09)

- **Reihenfolge** (abweichend vom PR, damit keine Hintergrundanfrage abgebrochen wird, bevor ihr Dienst den neuen Fehler kennt): `sync-compose` → `alice-image-processing`, `alice-wiki-ingest`, `alice-mail-import`, `alice-document-classify` neu gebaut → Mensch hängt `reserve` an die Zeile `chat-stream` der Schlüsseldatei → `alice-llm-gateway` neu gebaut (Schlüssel `chat-stream` mit Reservierungsrecht geladen, `/health` meldet `reserved`) → `alice-agent` neu gebaut, nginx neu geladen. Alle Dienste healthy, keine Migration, keine neuen Variablen.
- **Funktionstest (WebApp, Archivfrage, 21:28 UTC):** `llm_reservation_start` mit `preempted_running: true`; die laufende Wiki-Anfrage endete mit `outcome: preempted`; Wiki-Ingest meldete „aborted for a chat request, handed back“, die Quelle hat danach 0 Fehlversuche und wurde neu übernommen (AK-1, AK-13 live). Beide Chat-Aufrufe warteten 1 ms bzw. 0 ms (vorher 8 bis 11 s). Während der Reservierung lief keine Hintergrundanfrage; die nächste Bildanfrage wartete bis zum Ende (AK-2). Reservierung nach 27,9 s mit 2 LLM-Aufrufen beendet, Ende gemeldet per `DELETE` (AK-3, AK-18). Die anschließende Titelerzeugung lief ohne Reservierung und wartete 8,6 s hinter einer Bildanfrage (AK-7, wie spezifiziert).
- **Abschluss:** AK-24 bestanden am 2026-12-18 (Abschnitt 8). AK-20 bis AK-22 gemessen am 2026-12-18 (Abschnitt 8). AK-23 im Messzeitraum gegenstandslos, weil keine Hintergrundanfrage lief und also nichts abgebrochen wurde.
