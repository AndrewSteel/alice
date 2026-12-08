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

Noch offen (Live-Test des Menschen nach dem Deploy).
