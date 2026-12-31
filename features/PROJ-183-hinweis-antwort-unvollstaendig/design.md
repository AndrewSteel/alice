# PROJ-183: Design – Hinweis „Antwort unvollständig“ nur, wenn wirklich etwas fehlt

## Idee
Die eigenen Werkzeuge halten das Limit (`TOOL_RESULT_MAX_CHARS`, 12.000) selbst ein. `alice-agent` zeigt den festen
Hinweis nur noch, wenn ein Werkzeug sagt, dass ganze Einträge fehlen (oder – als Rückfall – selbst abschneiden musste).

## Aufbau
1. **Kürz-Helfer `fit.py`** (je ein kleines Modul in `alice-search-tools` und `alice-wiki-view`, beide lesen dieselbe
   Variable `TOOL_RESULT_MAX_CHARS`; es gibt keine zweite Grenze). Gemessen wird wie im Agenten:
   `len(json.dumps(ergebnis, ensure_ascii=False))`, plus eine Reserve je Treffer für die Quellenmarke `ref` (EC-8).
   Reihenfolge, jeweils nur wenn die vorige nicht reicht:
   1. Textausschnitte (für alle Treffer gleich weit, größte passende Länge per Bisektion → Rang-Fairness, „…“)
   2. Zusammenfassungen/Beschreibungen/Schnipsel/Aliase/Rechnungspositionen
   3. ganze Einträge, immer vom schwächsten (Ende der Liste); ein Eintrag bleibt immer, notfalls werden seine
      längsten Texte gekürzt (EC-2).
2. **Meldung an den Agenten:** fehlen Einträge, steht im Ergebnis `incomplete: {shown, found, found_at_least}`.
   Reine Textkürzung setzt nur `texts_shortened: true` (kein Hinweis). Meldungen wie `index_backlog` bleiben (EC-9).
3. **Kacheln (AK-22/23):** wurde etwas gekürzt, legt die Suche die vollständige Trefferliste in `_meta.full_results`
   ab. `_meta` entfernt der Agent vor dem Modell ohnehin; die Kachel-Extraktion liest daraus.
4. **Werkzeuge:**
   - `search_documents/emails/images`, `wiki_search`: Ausschnitte → Zusammenfassung/Schnipsel/Aliase → Treffer.
   - `wiki_read_page`: Seitentext bleibt; zuerst Link-Listen (`page_links`, `linked_from`) kürzen, `*_total` nennen;
     reicht das nicht, kleineres Textbudget (bestehendes „gekürzt, mit section nachladen“, kein Hinweis).
   - `get_source_details`: Rechnungspositionen kürzen (`line_items_shown/total`), Textbudget an den Rest anpassen.
   - `query_*` Liste: bei Rechnungen erst Positionen (passende zur Suche `item` zuerst), dann ganze Einträge;
     Summary: ganze Gruppen weglassen (Monat/Jahr: älteste, sonst kleinste Anzahl); Summen werden vorher berechnet und
     bleiben richtig; `groups_shown/groups_total`.
5. **`alice-agent`:** merkt sich je Werkzeug das letzte Ergebnis (`incomplete`-Zustand). Ein späteres vollständiges,
   nicht leeres Ergebnis ohne Fehler desselben Werkzeugs löscht den Zustand (AK-18). Am Ende: kein Zustand → kein
   Hinweis; genau einer mit Zahlen → Hinweis mit Zahlen (de/en, WebApp lang, Sprache kurz); mehrere oder
   Abschneiden durch den Agenten (MCP, Rückfall) → bisheriger Hinweis ohne Zahlen. Bilder in der WebApp: kein Hinweis.
   Abschneiden im Agenten schreibt Werkzeug und Größe ins Log (AK-28).
6. **Test für künftige Werkzeuge:** `alice-agent/tests/test_tool_limits.py` geht alle Werkzeuge der Registry durch.
   Jedes braucht einen Eintrag in `LIMIT_PROOFS` (Verweis auf einen Worst-Case-Test im Dienst, wird auf Existenz
   geprüft) oder in `EXEMPT` (mit Begründung). Fehlt beides → Test schlägt fehl und nennt das Werkzeug.
7. **Regel:** Abschnitt in `.claude/rules/backend.md`.

## Annahmen
- `_meta` (Kacheln) wird nur gesetzt, wenn gekürzt wurde, sonst ändert sich nichts (AK-1).
- Zusammenführung der Nachsuche mit Nutzerbegriffen (`merge_results`, PROJ-151) bleibt; passt das Ergebnis danach
  nicht mehr, greift der Rückfall.

## Umsetzungsnotizen
- `fit.py` ist je Dienst eine identische Kopie (getrennte Container). Der Platz für `incomplete` und seine Notiz (≈420
  Zeichen) und für `texts_shortened` wird beim Messen vorab reserviert.
- `get_source_details`: Rechnungspositionen werden gekürzt (`line_items_shown`/`line_items_total`), danach das Textbudget.
- `wiki_read_page`: Link-Listen werden gekürzt (`page_links_total`, `linked_from_total`, `links_shortened`).
- Abweichung: keine. Live-Tests AK-30 bis AK-33 macht der Mensch nach dem Deploy.

## Deployment
Deployt am 2026-12-30 (PR #138), Nachbesserung am 2026-12-31 (Commit 61b3b2a, nur `alice-agent` neu gebaut).

**Live-Tests**
- **AK-30 bestanden:** Übersichtsfrage mit 116 Treffern, 27 davon im Ergebnis; der Hinweis nennt beide Zahlen und ist berechtigt, kein Notschnitt im Log.
- **AK-31 bestanden:** Wiki-Seite mit 328 Quellen, kein Hinweis, kein Notschnitt.
- **AK-32 bestanden:** 36 Buchungen einzeln gezeigt, Hinweis „nur 36 von mehr als 100 Einträgen“.
- **AK-33 bestanden, knapp** (2026-12-31, ein Lauf, vor der Nachbesserung): Inhalt 90,0 %, Quelle 93,3 %, beim Durchlesen keine erfundene Antwort. Alle drei Inhaltsfehler sind Summen über Kontobuchungen, die wegen doppelt erfasster Buchungen zu hoch waren (PROJ-187), nicht wegen PROJ-183.

**Befund und Nachbesserung**
- Drei richtige Antworten des Testkatalogs trugen trotzdem den alten Hinweis ohne Zahlen. Formuliert das Modell die Suchbegriffe um, sucht der Agent zusätzlich mit den Begriffen des Nutzers (PROJ-151) und führt beide Ergebnisse zusammen. Jedes hält das Limit ein, zusammen waren es 13.600 bis 18.400 Zeichen, und der Rückfall schnitt ab. Die Annahme oben („greift der Rückfall“) gilt damit nicht mehr.
- `merge_results` führt jetzt die ungekürzten Trefferlisten zusammen und kürzt das Ergebnis einmal nach den Regeln der Werkzeuge. Dafür liegt `fit.py` als dritte identische Kopie in `alice-agent`; ein Test prüft, dass die Kopien gleich sind.
- **Wiederholung bestanden** (2026-12-31): alle drei Fragen mit richtigem Inhalt und richtiger Quelle, kein „Tool result cut“ im Log, der alte Hinweis erscheint nicht mehr. Eine Mail-Frage trägt jetzt den Hinweis mit Zahlen („nur 20 von mehr als 25 Einträgen“): Fünf ganze Treffer passten nicht ins Limit, das entspricht AK-14, auch wenn die Antwort hier vollständig war.
- **Mögliche Verbesserung:** Jeder Treffer belegt auch ohne Texte rund 290 Zeichen, zum großen Teil leere Felder. Ohne diese passten mehr Treffer ins Limit, und der Hinweis erschiene seltener.
