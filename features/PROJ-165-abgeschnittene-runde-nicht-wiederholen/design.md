# PROJ-165: Design — Abgeschnittene LLM-Runde nicht wiederholen

## Ansatz
Alle Änderungen liegen im `alice-agent` (`streaming.py`, `answer_quality.py`, `metrics.py`). Kein neuer Container, keine neue Umgebungsvariable.

- **Notversuch:** Endet eine Pflicht-Runde (`tool_choice=required`, egal aus welchem Grund) ohne Tool-Aufruf, wird sie nicht mehr wiederholt. Stattdessen läuft genau eine Notversuch-Runde: dieselben Nachrichten, alle Tools der Rolle (inkl. Kalender/Listen, wie in einer freien Runde), `tool_choice=auto`, `enable_thinking=false`. Der Grund (`length` bei `finish_reason=length`, sonst `no_tool_call`) wird gezählt.
- **Keine Pflicht danach:** Nach dem Notversuch greift die Suchpflicht nicht mehr (`fallback_used`); Kalender/Listen erzwingen nur in Runde 1.
- **Rundenzahl:** Der Notversuch ist eine normale Runde der bestehenden Schleife, die Obergrenze (`TOOL_MAX_ROUNDS` + Abschlussrunde) bleibt. Ist der Notversuch die Abschlussrunde, läuft er ohne Tools mit dem Abschluss-Hinweis.
- **Abbruch:** Liefert der Notversuch keinen Tool-Aufruf und endet mit `length` oder ohne Text, sendet der Agent ein `error`-Event (Code `llm_no_answer`, Meldung Deutsch/Englisch nach Nutzersprache), zählt den Abbruch, loggt eine Warnung und beendet mit `[DONE]`. Das Speech-Gateway bleibt unverändert.
- **Text:** Text aus Pflicht-Runden wird weiter verworfen; nur der Text des Notversuchs wird gestreamt.
- **Floskeln:** `answer_quality.is_pleasantry` erkennt Nachrichten, die vollständig aus Dank-/Abschlusswörtern bestehen (max. 5 Wörter, Liste im Code, gefaltet ohne Umlaute/Satzzeichen). `needs_search` liefert dafür `False`. Jedes weitere Wort (Frage, Thema) hebt die Ausnahme auf, die Suchpflicht bleibt.
- **Log je Runde:** `LLM round: round= tool_choice= duty= tools= finish_reason= tokens= tool_called=`, `duty` ∈ `search|calendar|lists|confirmation|fallback|none`. Keine Nutzernachricht, keine Tool-Ergebnisse.
- **Metriken:** `chat_llm_fallback_total{reason}` und `chat_llm_fallback_aborted_total`.

## Entscheidungen / Annahmen
- Floskelliste als Wortmengen-Abgleich der ganzen Nachricht (statt fester Phrasen), damit Varianten wie „Okay, bye“ erkannt werden; zusätzliche Wörter wie „und“ sind erlaubt, „Danke, und wann kam …“ enthält aber Nicht-Listenwörter und sucht weiter.
- Die Tokenzahl im Log stammt aus dem `usage`-Chunk der Runde (`None`, wenn das LLM keinen sendet).
- Stall-Wächter (PROJ-156) greift unverändert vorher, ohne Notversuch.

## Tests
`tests/test_fallback_round.py` (Mock-LLM: immer `length` → genau 2 Aufrufe + Fehler; Notversuch-Payload; keine Pflicht danach; Floskeln/Frage). Ein bestehender Test (`test_streaming_calendar`) erwartet jetzt `tool_choice=auto` im Notversuch.

## Deployment (2026-12-20)
- PR #81 gemergt, `alice-agent` neu gebaut (Image 2026-12-20 15:55 UTC), healthy. Keine neuen Variablen, keine Migration.
- Logzeile je Runde (AK-14) live vorhanden: `LLM round: round= tool_choice= duty= tools= finish_reason= tokens= tool_called=`; freie Runden erscheinen als `tool_choice=none`.

### Live-Tests
- **AK-17 über die WebApp bestanden (16:15 UTC):** angemeldet „Vielen Dank.“ → eine Runde, `duty=none`, `finish_reason=stop`, 43 Tokens, kurze Antwort, kein Notversuch. Per Sprache nicht prüfbar: Die Sprecher-Erkennung erkannte keinen Sprecher (Gast ohne Archivzugriff, also ohne Suchpflicht), und ein unerkanntes „Vielen Dank.“ verwirft seit PROJ-157 schon das Speech-Gateway. Abhängig von PROJ-103.
- **AK-18 bestanden (16:29 UTC, WebApp):** „Danke, und wann kam die letzte Stromrechnung?“ → Runde 1 `tool_choice=required duty=search` (`search_documents`), Runde 2 frei (`get_source_details`), Runde 3 Antwort mit Quelle; kein Notversuch. Gesamtdauer 62 s, davon Runde 2 rund 40 s (887 Tokens, Thinking): kein Fehler von PROJ-165, Antwortzeit weiter beobachten.
- **AK-19 bestanden:** Lauf des DMS-Testkatalogs mit `alice-agent-eval` durchgeführt und ausgewertet (Nutzer, nachgetragen 2026-12-24).
