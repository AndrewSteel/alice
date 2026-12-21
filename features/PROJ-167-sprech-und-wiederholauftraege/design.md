# PROJ-167: Sprech- und Wiederholaufträge — Design

**Spec:** `spec.md` (Vertrag, unverändert). Kein neuer Container, keine neue Umgebungsvariable.

## Überblick

Neues Modul `alice-agent/app/fixed_reply.py` (reine Textfunktionen, nur Regex, weit unter 300 ms, kein LLM):

- `classify(message, last_said, lang, voice)` liefert eine feste Ausgabe (`verbatim`, `repeat`, `repeat_empty`) oder `None`.
- `is_speech_order(message)` erkennt Sprechaufträge ohne Suchpflicht.

## Ablauf im Agent (`main.py`)

Ganz am Anfang des Stream-Generators, **vor** den Offene-Frage-Abfragen (Kalender/Listen) und vor dem HA-Schnellweg. So bleibt ein offener Dialog bzw. eine offene Bestätigung unberührt (EC-4, EC-5) und der Text eines Wörtlich-Auftrags wird nie ausgeführt (EC-3).

1. Das „zuletzt Gesagte“ ist die letzte nicht leere Assistenten-Nachricht aus dem Arbeitsgedächtnis **der laufenden Sitzung** (`load_working_memory`, nach `session_id`; AK-9). Sie enthält auch Fehler-, Abbruch- und Stall-Meldungen, weil diese wie jede Antwort gespeichert werden (AK-7).
2. Bei einer festen Ausgabe sendet der Agent: `path` = `FIXED`, ein `token` mit dem Text, `done`, `[DONE]`. Keine Thinking- und Schritt-Ereignisse, kein `conversation_end` (ein Dialog darf weiterlaufen).
3. Gespeichert wird sie über den normalen Weg (Pfad `FIXED`, Rolle `assistant`), deshalb liefert ein zweiter Wiederholauftrag denselben Text (AK-11). Die Titel-Erzeugung per LLM wird für `FIXED` übersprungen.
4. Logzeile `fixed output` mit `kind` und `length`, ohne Nutzernachricht und Text (AK-19).

## Erkennung

- **Wörtlich:** Auftragswörter am Nachrichtenanfang (Anrede „Alice“ und „bitte“ davor/dazwischen erlaubt): sag/sage (mir/bitte/mal) + wörtlich/genau, sprich (mir/bitte) nach, repeat after me, say exactly / word for word. Danach werden Komma, Doppelpunkt, Gedankenstrich und umschließende Anführungszeichen entfernt, der Rest bleibt unverändert. Ohne Text → keine feste Ausgabe, das LLM antwortet frei (AK-4).
- **Wiederholung:** Die ganze Nachricht muss nach Entfernen von Floskeln (bitte, danke, Entschuldigung, Alice …) und der Höflichkeitsform („Kannst du …“, „Could you …“) genau einer festen Wendung entsprechen (wiederhole das, noch mal, wie bitte, repeat that …). Alles mit eigenem Inhalt („… über die Rechnung“, „Versuch es noch mal“) ist keine Wiederholung (AK-6).
- **Sprachdialog (`esphome`):** Beim Wiederholen werden Quellenzeile und Markdown-Links entfernt (AK-13); die Sprachaufbereitung (PROJ-159/166) läuft wie immer im Gateway. In der WebApp bleibt der gespeicherte Text samt Quellenzeile erhalten (AK-12).
- **Leere Sitzung:** feste Meldung auf Deutsch/Englisch nach Spracheinstellung (AK-8).

## Suchpflicht (`answer_quality.needs_search`)

Sprechaufträge (sag/say + Wort, das keine Frageform einleitet, sowie Wörtlich-Aufträge ohne Text) → keine Suchpflicht. Frageformen („Sag mir, was …“, „Sag mir, wann …“) bleiben bei der Suchpflicht, ebenso „Tell me what …“, das nicht mit „say“ beginnt. Bewusste Vereinfachung: „Sag mir …“ wird immer wie eine Frage behandelt.

## Speech-Gateway

`pipeline.py`: bei `path=FIXED` entfällt die Begrüßung wie bei `HA_FAST` (AK-14). Der LLM-Weg bleibt unverändert.

## Entscheidungen / Annahmen

- Auch Wörtlich-Aufträge mit Datenwörtern im Text (AK-3) laufen fest, weil `classify` vor jeder Suchlogik greift.
- Wiederholung greift auf die gespeicherte Nachricht zurück; der Wortlaut für die Sprache ist die gespeicherte (ggf. schon bereinigte) Fassung.
