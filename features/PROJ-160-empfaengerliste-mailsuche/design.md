# PROJ-160: Design — Empfängerliste in der Mailsuche kürzen

## Ansatz
Nur `search_emails` in `alice-search-tools` (`app/search.py`) ändert das Treffer-Format. Kein neuer Container, keine neue Variable.

Statt `to` (volle Liste) liefert jeder Mail-Treffer:
- `to_count`: Anzahl der To-Empfänger (längere der Namen-/Adressliste)
- `to_preview`: die ersten 3 To-Empfänger (Name, Adresse)
- `to_note`: nur bei mehr als 3 To-Empfängern, Hinweis auf `get_source_details`
- Nur mit `recipient`: `to_matched` (höchstens 10 passende Empfänger aus To und CC, CC-Empfänger mit `cc: true`) und `to_matched_total` (Gesamtzahl der passenden)

## Entscheidungen
- Ein Empfänger „passt“, wenn jedes Wort des Filters (Teilstring, ohne Groß-/Kleinschreibung und Akzente) in Name oder Adresse dieses Empfängers steht. Der Weaviate-Filter selbst bleibt unverändert (AK-8); verteilen sich die Wörter auf Name und Adresse mehrerer Empfänger, ist `to_matched` leer (EC-5).
- Steht ein Empfänger in To und CC, zählt er nur als To (EC-2).
- `cc_names`/`cc_addresses` werden zusätzlich aus Weaviate gelesen.
- `get_source_details` und `TOOL_RESULT_MAX_CHARS` bleiben unverändert.
- Die Tool-Beschreibung von `search_emails` in `alice-agent` (`app/tools.py`) nennt das neue Format und verweist auf `get_source_details`; die Golden-Datei der Tool-Schemas wurde angepasst.

## Deploy
`alice-search-tools` und `alice-agent` neu bauen.

## Deployment (2026-12-20)
- PR #87 gemerged, `alice-search-tools` und `alice-agent` neu gebaut und gestartet, nginx neu geladen. Keine Migration, keine neuen Variablen.
- **AK-14 bestanden:** Frage mit Chor-Rundmails unter den Treffern in der WebApp, Antwort vollständig ohne Hinweis „Diese Antwort ist unvollständig“. Logs von `alice-agent` und `alice-search-tools` ohne Fehler; Alice holte die Empfänger bei Bedarf über `get_source_details` nach.
- **AK-15 bestanden:** „An wen ging die letzte Mail vom Chor?“, keine erfundenen Empfänger.
- **AK-16 bestanden:** DMS-Testkatalog (`alice-agent-eval`), Mittel über 3 Läufe: Inhalt 96,7 % (96,7 / 100,0 / 93,3), Quelle 92,2 % (90,0 / 96,7 / 90,0). Je Kategorie: Dokument 100,0 / 95,8, mehrschrittig 96,7 / 90,0, Mail 94,4 / 94,4, Wiki 94,4 / 88,9. Antwortzeit Median im Mittel 43,21 s, Maximum im Mittel 143,00 s.
