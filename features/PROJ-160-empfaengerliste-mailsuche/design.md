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
