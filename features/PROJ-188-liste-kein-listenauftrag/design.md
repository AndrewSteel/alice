# PROJ-188: Design – Liste oder Archiv?

## Idee
Eine Vorprüfung ohne LLM entscheidet für Nachrichten mit Listen-Auslöser nach der Tabelle der Spec, ob die erste Runde
Listen-Werkzeuge oder die Archiv-Suche erzwingt. Kein neuer Container, keine Migration, SSE-Format und Tool-Schemas bleiben.

## Aufbau
1. **`alice-agent/app/list_intent.py`** (neu, reine Funktionen):
   - `strip_verb`: „Liste/list“ am Satzanfang (mit „mir/alle/meine/my …“ oder mit „auf“ am Ende) und „auflisten“ zählen
     als Verb und werden vor der Auslöser-Prüfung entfernt (EC-5).
   - `decide(message, names, old_kind, …)` → `Intent(target, weak, lists_down)`; erste passende Zeile gilt:
     Auftrag/Aussage mit altem Auslöser → Listen; Ort „Archiv/Dokument/Mail/Wiki“ → Archiv; Listenbegriff oder eigene Liste →
     Listen; Archivwort (`answer_quality._OWN_DATA`) → Archiv; Wort auf „…liste“ ohne eigene Liste → Archiv; sonst wie bisher.
   - Namensabgleich kopiert `list_core`/`match_names` des Listen-Dienstes (getrennte Container, daher Kopie).
2. **`lists_tools.classify`** entfernt das Verb vor der alten Prüfung (auch für den HA-Schnellweg: „Liste alle Lampen auf“
   läuft wie ohne „Liste“). **`refine_kind`** wendet die Entscheidung nach dem Turn-Start an und setzt `intent`,
   `task_fallback`, `lists_down` am `ListsTurn`. Bei Archiv-Ziel wird kein Listen-Werkzeug erzwungen und kein
   „Listen nicht verfügbar“-Text ausgegeben.
3. **`alice-lists` `/internal/turn`** liefert zusätzlich `list_names`: Namen der für den Aufrufer sichtbaren Listen
   (eigene private + gemeinsame). Private Listen anderer Nutzer tauchen nie auf (AK-7).
4. **`streaming.stream_chat`**: `force_search` auch bei `intent == "archive"`. Ist das Archiv vollständig durchsucht,
   ohne Treffer und ohne Fehler, und ist `task_fallback` gesetzt, folgt genau eine erzwungene Runde nur mit
   `lists_query_items` (ohne Vorlagen-Antwort); danach bekommt das LLM `TASK_ANSWER_HINT` (Herkunft „aus den Aufgaben“ bzw.
   „weder Archiv noch Aufgaben“, in der Sprache des Nutzers). Archiv-Treffer oder -Fehler: keine Aufgaben-Abfrage (AK-15, EC-2);
   Nutzer ohne Listenzugriff: `task_fallback` ist aus (EC-3). Listen-Dienst nicht erreichbar: `LISTS_DOWN_HINT` (EC-1).
5. Gäste/unbekannte Sprecher: `decide` liefert ohne Archivzugriff nichts, Verhalten wie bisher (AK-16). Sprache und WebApp
   teilen denselben Code (AK-17).

## Abweichungen / Annahmen
- „Aussage ohne Fragewort mit altem Auslöser“ gilt als Auftrag (AK-9 „Rechnung bezahlen, spätestens Freitag“).
- Die Aufgaben-Abfrage wird vom LLM mit seinen Suchbegriffen gefüllt; ob etwas „passt“, entscheidet das LLM anhand des Hinweises.
