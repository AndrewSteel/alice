# Architektur: PROJ-130 Wiki-Lint nächtlich (#47)

**Spec:** [spec.md](spec.md) · **Stand:** 2026-12-02

## A) Betroffene Bausteine
```
alice-wiki-ingest (PROJ-129, erweitert — kein neuer Container)
+-- app/lintmech.py   Klasse 1: mechanische Reparaturen ohne LLM + nur gemeldete Befunde (Dubletten-Verdacht, Verwaiste)
+-- app/lintllm.py    Klasse 2: Seitengruppen, Anfrage an das LLM, harte Prüfung der Antwort, Änderungen anwenden
+-- app/lintreport.py Bericht wiki/LINT.md (Deutsch/Englisch nach Wiki-Sprache)
+-- app/lint.py       Ablauf eines Laufs, Zustand in PostgreSQL, Zeitplan
+-- POST /lint[?mechanical_only=true]   Einzel-Anstoß (202; 409 wenn schon einer läuft)
+-- GET  /lint/status                   letzter Lauf (Zeitpunkt, Status, Anzahlen), nächster Start
+-- /health meldet „unhealthy“ mit Grund, wenn Repo/Register/PostgreSQL beim Lauf nicht erreichbar waren
PostgreSQL: alice.wiki_lint_pages (geprüfter Inhalts-Hash je Seite = „vorgemerkt“-Zustand), alice.wiki_lint_state (letzter Lauf)
alice-llm-gateway: eigener Schlüssel `wiki-lint` (Stufe background, WIKI_LINT_GATEWAY_KEY; ohne Angabe der Schlüssel des Ingests)
Register, nginx, Frontend, n8n: keine Änderung (keine nginx-Route)
```
Der Lint läuft **im Ingest-Dienst**, weil Ingest und Lint damit denselben Schreib-Lock (`WikiStore.lock`) und denselben Schreibweg (Register) teilen: Serialisierung ohne neue Infrastruktur.

## B) Ablauf eines Laufs
1. **Mechanischer Teil** (Lock gehalten, ein Commit `wiki-lint: n mechanical repairs`): Seiten aktuell einlesen, Quellen-Status aus `alice.sources` (nur lesen) holen, dann der Reihe nach: Quellenlinks auf unbekannte/gelöschte Quellen entfernen (Aussage ohne Rest-Quelle entfällt) → `sources` neu berechnen → leere Seiten löschen → Seiten gleichen Typs mit gleicher Kennung (`idents`) zusammenführen → kaputte Seitenlinks zu Klartext, Links auf `merged_ids` umschreiben → Index-Seiten und Startseite neu erzeugen. Seiten mit ungültigem Frontmatter oder Aussage ohne Quellenlink werden nie verändert, nur gemeldet.
2. **LLM-Teil** (nur wenn kein Neuaufbau ab `wiki` läuft, `SCHEMA.md` lesbar ist und kein reiner Einzel-Anstoß): vorgemerkt = Seiten, deren Inhalts-Hash nicht dem zuletzt geprüften entspricht (erster Lauf: alle). Je vorgemerkter Seite eine Seitengruppe (Seite + verlinkte + quellengleiche Seiten, max. 8), ein LLM-Aufruf, Antwort prüfen, Änderungen unter dem Lock auf die **aktuellen** Seiten anwenden (Änderungen, die nicht mehr passen, entfallen, die Seiten bleiben vorgemerkt), ein Commit je Gruppe. Zeitbudget wird vor jeder neuen Gruppe geprüft.
3. **Bericht** `wiki/LINT.md` (im Commit des mechanischen Teils, wenn kein LLM-Teil folgt, sonst ein eigener Commit am Ende). Der Bericht ist als feste Datei im Store geführt, keine Wiki-Seite.

## C) Harte Grenzen für die LLM-Antwort (vom Dienst durchgesetzt)
Erlaubt sind nur `mark` (Zustand Widerspruch/Veraltet; Gegenseite und Quellen-/Seitenlinks setzt der Dienst selbst) und `add` (Querverweis im Abschnitt „Verwandte Seiten“, belegt mit einer Quelle, die auf **beiden** Seiten steht). Alles andere (löschen, umformulieren, neue Seite, Titel/Aliase/Kennungen, Quelle außerhalb der Gruppe, Veraltet ohne zwei Datumsangaben) verwirft die ganze Gruppe; der Bericht nennt Gruppe und Grund.

## D) Entscheidungen / Annahmen
- **„Ältere Seite“ bei Gleichstand** = Seite mit der ältesten Quelle (`alice.sources.created_at`), dann Seiten-ID. Seiten haben kein eigenes Erstellungsdatum.
- **Widerspruchs-Markierung** hängt den Gegenaussagen-Link an den Aussagentext (Original bleibt Präfix); Zustand `contradiction`/`outdated` bleibt, wenn schon gesetzt.
- **Neuaufbau ab `wiki`** = laufender Lauf in `alice.rebuild_runs` mit `start_stage = 'wiki'` (running/paused/waiting), geprüft vor jeder Gruppe.
- **Dubletten-Verdacht** (nur Bericht): gleicher Typ, ähnliche Namen/Aliase (gleiche oder enthaltene Wörter ohne Rechtsform, Kürzel wie „SWM“), keine gemeinsame Kennung; zwei Seiten mit je eigenen, verschiedenen Kennungen gelten nie als Verdacht.
- **Ingest-Rennen:** Ein Ingest, der eine inzwischen zusammengeführte Seite ändern wollte, wird auf die verbleibende Seite umgelenkt (`WikiStore.merged_target`), damit nichts verloren geht.
- Während des mechanischen Teils gibt die Schleife den Event-Loop regelmäßig frei (Healthcheck bleibt erreichbar).

## E) Deploy-Schritte
`sql/migrations/2026-12-02_PROJ-130_wiki_lint.sql` einspielen; Eintrag `wiki-lint` (Stufe background) in der Clients-Datei des LLM-Gateways und `WIKI_LINT_GATEWAY_KEY` in der `.env` des Dienstes; Container `alice-wiki-ingest` neu bauen. `wiki/README.md` aktualisiert der Dienst beim Start selbst (`merged_ids`).

## Deployment (2026-12-04)

- Vom Menschen erledigt (vor dem 2026-12-04): Migration `2026-12-02_PROJ-130_wiki_lint.sql` (Tabellen `wiki_lint_pages`, `wiki_lint_state`), Eintrag `wiki-lint` im LLM-Gateway, `.env` von `alice-wiki-ingest`, Compose-Sync.
- 2026-12-04 09:00 UTC: `alice-wiki-ingest` neu gebaut und gestartet (zusammen mit dem Wiki-Reset und dem zweiten Stichprobenlauf von PROJ-129), Health `healthy`. `/lint/status`: `enabled`, nächster Lauf 2026-12-05 00:30 (Europe/Berlin).
- **Offen:** AK-45 bis AK-47 nach dem ersten nächtlichen Lauf. Das Wiki enthält dann nur die Stichprobe aus PROJ-129 AK-50 und die neue Arbeit seit dem Reset; aussagekräftig wird der Lint erst mit dem freigegebenen Bestand.
