# PROJ-151: Antwortqualität des Chats — Design

**Spec:** [spec.md](spec.md) · **Stand:** 2026-12-08

Änderungen in `alice-chat-stream` und `alice-search-tools`. Kein neuer Container, keine Migration, SSE-Format und WebApp unverändert, Tool-Namen und Schemas unverändert.

## 1. Überblick

| Baustein | Was sich ändert | Ort |
| --- | --- | --- |
| Vorabentscheidung „eigene Daten?“ | Regelbasiert (reguläre Ausdrücke, kein LLM, Mikrosekunden): Wörter zu Rechnungen, Mails, Verträgen, Geld, Wiki usw. → suchen; klar andere Anliegen (Gruß, Rechnen, Allgemeinwissen, Licht/Heizung, Kalender, Listen, Timer) → nicht suchen; alles andere → suchen. Eigene-Daten-Wörter gewinnen (gemischte Anfrage, EC-3) | `alice-chat-stream/app/answer_quality.py` (`needs_search`) |
| Suchpflicht | In Runde 1 wird `tool_choice=required` mit nur den Such-/Abfrage-Tools (Mails, Dokumente `search_*`/`query_*`, Wiki) gesetzt, wie bei Kalender/Listen. Nur mit Archivzugriff (Gäste unverändert, AK-5); Kalender-/Listen-Pflicht hat Vorrang | `app/streaming.py` |
| „Nichts gefunden“ erst nach allen Beständen | Solange nichts gefunden wurde und keine Suche fehlschlug (EC-1), erzwingt die Schleife je Runde eine Suche in einem noch nicht durchsuchten Bestand (Mails, Dokumente, Wiki) — nur mit den Tools dieser Bestände. Das Rundenlimit gilt weiter. Der Prompt verlangt, in der Antwort zu nennen, wo gesucht wurde | `answer_quality.SearchState`, `app/memory.py` |
| Kennungen (AK-8) | Jeder Treffer von Archiv-/Wiki-Tools bekommt `ref` (`S1`, `S2` …); gleiche Quelle = gleiche Kennung innerhalb der Anfrage (EC-4) | `answer_quality.SourceBook` |
| Belege bei Summen (AK-9) | `query_*` mit `mode=summary` liefert zusätzlich `evidence` (höchstens 10 `{source_id, title}`) und `evidence_total` (Anzahl verschiedener Dokumente) | `alice-search-tools/app/structured.py` |
| Quellenzeile (AK-10..14) | Das LLM markiert `[S1]`; ein Filter im Token-Strom (`MarkerFilter`, hält unfertige Markierungen zurück) entfernt alle Markierungen (auch unbekannte) und merkt die Reihenfolge. Nach der Antwort hängt das System `Quellen:`/`Sources:` an (als `token`-Ereignis, gespeichert wird dasselbe). Wiki-Seiten verlinkt `/wiki/<id>`, sonst nur der Titel; je Titel einmal (EC-7). Ohne Markierung: Rückfall auf höchstens 3 stärkste Treffer (Rang im Ergebnis, dann Reihenfolge der Aufrufe). Keine Treffer/Fehler: keine Zeile. Sprache (`esphome`): Markierungen entfernt, keine Zeile | `answer_quality.py`, `app/streaming.py` |
| Originalbegriffe (AK-17) | Begriffe des Nutzers = Text in Anführungszeichen, Wörter mit Ziffern, großgeschriebene Wörter nicht am Satzanfang (ohne Frage-/Füllwörter). Enthält der Suchtext einer Textsuche (`search_documents`, `search_emails`, `wiki_search`) keinen davon, läuft zusätzlich eine Suche nur mit diesen Begriffen; die Treffer werden angefügt (ohne Doppelte) und gehen gemeinsam ans LLM | `answer_quality.user_terms`, `streaming.py` |
| Akzente/Umlaute (AK-15) | Die Suche läuft mit dem Text wie getippt **und** mit der akzentfreien Schreibweise (`Café-Treffen` → `cafe-treffen`, `ä` → `a` bzw. `ae`); Treffer werden je Chunk mit dem besten Score zusammengeführt | `alice-search-tools/app/weaviate.py` (`query_variants`), `search.py` (`_rows`) |
| Weiterleitungen (AK-16) | Absenderfilter der Mail-Suche = Absender (Name/Adresse) **oder** (Betreff mit `Fwd`/`Fw`/`WG`/`weitergeleitet`/`forwarded` **und** Text nennt den Absender); auch in akzentfreier Schreibweise | `search.py` (`_sender_filter`) |

## 2. Entscheidungen und Annahmen

- Vorabentscheidung ist eine Heuristik (Annahme aus der Prüfung). Die Listen der Beispielsätze (21 „eigene Daten“, 22 „keine“, AK-3) stehen in `tests/test_answer_quality.py`.
- Die Pflicht-Runde 1 enthält bewusst nur Such-Tools: bei gemischten Anfragen (Licht + Rechnung) läuft der HA-Teil in der nächsten, nicht erzwungenen Runde.
- Wurde nach dem ersten Bestand etwas gefunden, ist kein weiterer Bestand erzwungen (die Spec verlangt es nur bei leeren Ergebnissen).
- Die Akzentfaltung gilt für den **Suchtext**. Steht ein Akzent nur in den indizierten Daten und nicht im Suchtext (Daten „Café“, Suche „Cafe“), hilft weiter nur die Vektorsuche des Hybrid-Index; die Daten werden nicht neu indiziert.
- Weiterleitungen werden im Index nur über Betreff-Kennzeichen und Text erkannt (keine neue Spalte).
- Für `get_source_details`/`wiki_read_page` und Bild-Suche gibt es keine Kennungen (Treffer-Listen und Summen sind die Quellen).
- Eine bestehende Prüfung wurde angepasst: `test_archive_tools.py::test_every_archive_tool_goes_to_the_new_service` erwartet jetzt die vom System angehängte Quellenzeile (AK-11) statt exakt „Fertig.“.
- AK-19 bis AK-21 sind Live-Tests des Menschen (Messwerte unten nachtragen).

## 3. Deploy-Schritte (Mensch)

1. PR mergen, `./scripts/sync-compose.sh`.
2. `alice-search-tools` und `alice-chat-stream` neu bauen (`docker compose -f /srv/compose/automations/<dienst>/compose.yml up -d --build --force-recreate`), danach nginx neu laden (`nginx -s reload`, wegen geänderter Container-IP).
3. Keine Migration, keine neuen Umgebungsvariablen, WebApp unverändert.
4. Live-Tests AK-19 bis AK-21.

## 4. Messwerte (AK-19 bis AK-21)

Messung am 2026-12-09 mit `alice-agent-eval`, 3 Läufe über den Katalog mit 30 Fragen. Bedingungen wie bei PROJ-134: `OLLAMA_THINK=false`, Hintergrunddienste angehalten, Modell unverändert.

| Kriterium | Ziel | Gemessen (PROJ-134 zum Vergleich) | Ergebnis |
|---|---|---|---|
| AK-19 Inhalt | ≥ 90 % | 92,2 % (96,7 / 90,0 / 90,0), vorher 80,0 % | erfüllt |
| AK-19 Mail-Inhalt | ≥ 80 % | 83,3 %, vorher 44 % | erfüllt |
| AK-19 Quelle | ≥ 80 % | offiziell 72,2 % (70,0 / 76,7 / 70,0), nach Titelprüfung 88,9 %; vorher 32,2 % | siehe unten |
| AK-19 Median-Antwortzeit | ≤ 17,3 s | 22,8 s, Maximum im Mittel 106 s (Ausreißer bis 134 s) | **verfehlt** |
| AK-20 Antworten ohne Tool-Aufruf | 0/90 | 0/90, keine Fehler | erfüllt |
| AK-21 Smalltalk/HA/Kalender | ohne Suche und ohne Quellen | „Hallo, wie geht es?“: LLM_ONLY, kein Tool. „Mach das Licht im Büro an.“: HA_FAST, 156 ms. „Was steht morgen im Kalender?“: nur `calendar_list_events`. Keine Quellenzeile | erfüllt |

Werte je Kategorie: Dokument 100 % Inhalt / 91,7 % Quelle, mehrschrittig 86,7 / 53,3, Mail 83,3 / 83,3, Wiki 100 / 66,7.

**Quellenquote:** Alle 25 als falsch gewerteten Antworten haben eine Quellenzeile. Der Bewerter erkennt nur die Kennungen und Stichworte aus dem Katalog im Antworttext, die Quellenzeile nennt aber Titel. Die erwarteten Kennungen wurden über `get_source_details` nachgeschlagen:
- Bei meh-3, meh-4, meh-9, wiki-4 und wiki-5 nennt die Zeile in allen 3 Läufen genau die erwarteten Dokumente (15 Fälle). Ohne diese Fälle sind es 80 von 90, also 88,9 %.
- meh-10 (3 Läufe) und dok-7 (1 Lauf) nennen die erwarteten Wertpapierkäufe in anderer Schreibweise. Rechnet man sie dazu, sind es etwa 94 %.
- Tatsächlich falsch sind 6 Fälle: mail-3 (2×), mail-1, dok-1, meh-5 und meh-1.

Folge: Der Katalog auf dem Server sollte die Dokumenttitel als erwartete Quellen enthalten.

**Antwortzeit:** Im Schnitt ruft Alice 2,7 Tools pro Frage auf, maximal 7. Gründe sind die Suchpflicht, die zusätzliche Suche mit den Begriffen des Nutzers und die Regel, erst nach der Suche in Mails, Dokumenten und Wiki „nichts gefunden“ zu antworten. Die Antworten sind also gründlicher und dadurch langsamer.

## 5. Deployment (2026-12-09)

- **Ausgerollt:** PR #62 nach `sync-compose` gemäß Deploy-Schritten. `alice-search-tools` und `alice-chat-stream` neu gebaut, nginx neu geladen.
- **Smoke-Test:** Frage zu einer Rechnung → `query_invoices` in der ersten Runde, Betrag und Quellenzeile richtig. Smalltalk → ohne Tool-Aufruf und ohne Quellenzeile.
- **Datenverlust beim Sync:** `sync-compose` (rsync `--delete`) hat die Messdateien von PROJ-134 unter `alice-agent-eval/results/` auf dem Server gelöscht. Messergebnisse liegen deshalb jetzt außerhalb von `/srv/compose`.
- **Entscheidung des Menschen:** Der Deploy bleibt. Inhalt, Mail-Treffer und erfundene Antworten sind deutlich besser. Die verfehlte Antwortzeit kommt als Folge-Feature auf die Roadmap.

## 6. Fix: Termin aus einer Mail (2026-12-22)

- **Befund (live):** „In den Mails ist eine Auftragsbestätigung von Köhler. Trage den darin enthaltenen Termin in meinen Kalender ein.“ Das Wort „Termin“ hat in Runde 1 die Kalenderpflicht ausgelöst (`calendar_tools.force_decision`, `tool_choice=required`, nur Kalender-Tools). Die Suchpflicht greift nur ohne andere Pflicht, `search_emails` wurde also nie angeboten. Das LLM musste `calendar_create_event` ohne Mail aufrufen und hat Datum und Uhrzeit erfunden. Nach der Vorlagenantwort des Kalenders endet die Schleife, eine Suche folgte auch in den Nachfragen nicht.
- **Änderung:** `force_decision(message, open_question, archive_access)` gibt keine Kalenderpflicht zurück, wenn der Nutzer Archivzugriff hat und `needs_search` die Nachricht als Frage zu eigenen Daten erkennt (Mail, Rechnung, Vertrag …). Runde 1 ist dann die Suchpflicht, ab Runde 2 stehen die Kalender-Tools frei zur Wahl. Eine offene Rückfrage des Kalenders hat weiter Vorrang. Reine Kalenderanfragen („Wann ist mein nächster Termin?“) sind unverändert, weil `needs_search` dort `False` liefert.
- **Folge:** Kalenderanfragen mit einem Archivwort („Termin wegen der Versicherung eintragen“) suchen zuerst. Das kostet einige Sekunden.
- **Tests:** `test_calendar_tools.py` (die drei Live-Sätze, reine Kalenderanfragen, offene Rückfrage), `test_answer_quality.py::test_appointment_from_a_mail_searches_first_then_creates` (Runde 1 nur Suche, Runde 2 legt den Termin mit dem Datum aus der Mail an). Alle 856 Tests grün.

## 7. Fix: Absenderfilter und Hinweis in der Suchrunde (2026-12-22)

- **Befund (live, Nachtest von Abschnitt 6):** `search_emails` mit einem Absender mit Umlaut dauerte 14,5 s. Mit der Schreibweise ae/oe/ue lief die Suche in die Weaviate-Zeitüberschreitung (5 s je Anfrage, Antwort „Suche nicht verfügbar“). Ohne Absender: 0,2 s. Gemessen gegen Weaviate: Ein `Like *wort*` auf dem Mailtext kostet etwa 0,5–0,8 s je Schreibform, ein `Like wort*` etwa 0,01 s bei gleichen Treffern. Der Weiterleitungszweig von `_sender_filter` hatte bis zu 8 Schreibformen auf `text`, und der ganze Filter stand doppelt drin (`dict.fromkeys([sender, fold(sender)])` mit unterschiedlicher Groß-/Kleinschreibung).
- **Befund:** Mit dem Absender in Umlaut-Schreibweise fehlten 2 von 3 Mails, weil `word_forms` die ausgeschriebene Form (ö → oe) nicht erzeugte. Absenderadressen schreiben Umlaute aus.
- **Befund:** In der Pflicht-Suchrunde sah das Modell keine Kalender-Tools und plante, dem Nutzer zu sagen, der Kalender sei nicht verfügbar.
- **Änderungen:**
  - `word_forms` erzeugt zusätzlich die ausgeschriebene Form (ä/ö/ü/ß → ae/oe/ue/ss). Das gilt für alle `like_words`-Filter.
  - `like_words(..., prefix=True)` vergleicht `wort*`. `_sender_filter` nutzt das für den Mailtext. Name und Adresse bleiben bei `*wort*`, das ist dort günstig. Die zweite Schleife über `fold(sender)` entfällt, die Formen decken das ab.
  - Folge: Im Mailtext einer Weiterleitung passt der Absender nur noch am Wortanfang („Köhler Nord“ ja, „Nichtköhler“ nein). Ohne Suchbegriff durchsucht `_list` wie bisher nur die Kopfabschnitte (Betreff, Zusammenfassung, Absender).
  - `streaming.SEARCH_ROUND_HINT`: In einer Pflicht-Suchrunde bekommt das Modell den Hinweis, dass die übrigen Tools in der nächsten Runde wieder bereitstehen. Die Ausweichrunde (PROJ-165) bekommt ihn nicht.
- **Tests:** `test_search.py::test_sender_with_umlaut_finds_spelled_out_addresses`, `test_accent_variants.py` (ausgeschriebene Form, Filter ohne doppelte Formen, Mailtext nur per Präfix), Hinweis in `test_answer_quality.py` und `test_fallback_round.py`. Die Fake-Weaviate unterscheidet jetzt `wort*` und `*wort*`. Firmen- und Personennamen in den Tests sind erfunden.
- **Live-Test:** Hinweis in der Suchrunde im Chat geprüft, erledigt (Nutzer, nachgetragen 2026-12-24).
