# PROJ-142: n8n-Abschaltung

**Erstellt:** 2026-12-29
**Phase:** 4.5

<!-- Der Status steht nur in features/INDEX.md. Diese Datei schreibt nur der Mensch (/write-spec, /refine). -->

## Abhängigkeiten
- Benötigt: PROJ-138, PROJ-139, PROJ-140 (Ersatz der WebApp-APIs)
- Benötigt: PROJ-173, PROJ-174, PROJ-175 (Ersatz der alten Finanz-App)
- Folge-Feature: PROJ-182 (Altdaten endgültig löschen)

## Ziel
n8n und die abgelösten Altdienste laufen nicht mehr und sind aus Repository, Routing, WebApp und Doku entfernt. Es gehen keine Daten verloren: Alles, was jetzt abgeschaltet wird, lässt sich aus dem vorhandenen Stand wieder starten.

## User Stories
- Als Admin möchte ich, dass nur noch die Dienste laufen, die Alice benutzt, damit ich weniger warten und überwachen muss.
- Als Admin möchte ich im Dashboard keine Kacheln und Links sehen, die ins Leere führen oder veraltete Zahlen zeigen.
- Als Entwickler (auch die Software Factory) möchte ich eine Doku ohne n8n, damit neue Features nicht darauf aufbauen.

## Außerhalb des Umfangs
- Jede Löschung von Daten (PROJ-182): alte Weaviate-Collections, alte Redis-Keys, Spalten in `alice.dms_watched_folders`, Daten- und Ablageordner von n8n auf dem Server, n8n-Datenbank, alte Finanz-Datenbank
- Ersatz für den manuellen PDF-Upload der alten Finanz-App
- Ersatz oder Umbau der entfallenden Dashboard-Kacheln
- Der gitignorierte Quellordner `finance/`
- Die Ansicht „Prüfbedarf“ (PROJ-176)

## Akzeptanzkriterien

### Dienste und Repository
- [ ] AK-1: Angenommen das Repository nach dem Umbau, wenn die Stack-Liste des Makefiles gelesen wird, dann enthält sie n8n und die Altdienste nicht mehr, auch nicht als auskommentierte Einträge.
- [ ] AK-2: Angenommen das Repository nach dem Umbau, wenn nach den Dienstordnern gesucht wird, dann gibt es `docker/compose/automations/` nicht mehr (n8n, `dms-extractor-*`, `alice-dms-thumbnailer`, `alice-mail-reader`).
- [ ] AK-3: Angenommen das Repository nach dem Umbau, wenn `workflows/` geprüft wird, dann enthält es keine n8n-Workflows mehr.
- [ ] AK-4: Angenommen es gibt keine Workflow-Dateien mehr, wenn die in `.factory/setup.json` eingetragenen Prüfungen laufen, dann bestehen alle, ohne dass `.factory/setup.json` geändert wird.
- [ ] AK-5: Angenommen `hassil-parser` wird ohne n8n-Ordner gestartet, wenn sein Healthcheck aufgerufen wird, dann meldet er `healthy`; seine Compose-Datei bindet keinen n8n-Pfad ein.
- [ ] AK-6: Angenommen die Monitoring-Konfiguration, wenn sie gelesen wird, dann gibt es kein Scrape-Ziel für n8n.
- [ ] AK-7: Angenommen die Beispiel-Konfigurationen (`.env.example`, `clients.example`), wenn sie gelesen werden, dann enthalten sie keine Variablen und Schlüssel mehr für n8n oder die entfernten Dienste.

### Routing
- [ ] AK-8: Angenommen die nginx-Konfiguration, wenn sie gelesen wird, dann verweist keine Stelle auf n8n: Die eigene n8n-Adresse, die Pfade `/v1/`, `/vtest/`, `/webhook/`, `/webhook-test/`, `/webhook-waiting/` und `/api/webhook/` sowie die n8n-Herkunft in der CORS-Liste sind entfernt.
- [ ] AK-9: Angenommen die nginx-Konfiguration ohne die Route `/api/dms/thumbnail/` und die alte Finanz-App, wenn nginx ohne laufende Container `n8n` und `alice-dms-thumbnailer` seine Konfiguration prüft, dann ist sie gültig.
- [ ] AK-10: Angenommen die übrigen Routen (`/api/auth/`, `/api/stream/`, `/api/finance/`, Postfach-, Ordner- und Session-API, Wiki, ETL-Status), wenn die Konfiguration mit der vorherigen verglichen wird, dann sind sie unverändert.
- [ ] AK-11: Angenommen das Frontend-Deploy-Skript, wenn es gelesen wird, dann gibt es keine Ausnahme für `finance_upload` mehr.

### WebApp
- [ ] AK-12: Angenommen ein Admin, wenn er das Dashboard öffnet, dann gibt es die Kacheln „Laufende n8n-Prozesse“, „Fehlerhafte n8n-Prozesse“, „DMS-Vollständigkeit“ und „DMS-Qualitäts-Warnungen“ samt ihrer Detailansicht nicht mehr, und die übrigen Kacheln laden ohne Fehler.
- [ ] AK-13: Angenommen ein angemeldeter Nutzer, wenn er Seitenleiste und Dienste-Kachel ansieht, dann gibt es keinen Link zu n8n.
- [ ] AK-14: Angenommen ein Nutzer mit früher gespeicherter Kachel-Anordnung, die entfernte Kacheln enthält, wenn er das Dashboard öffnet, dann werden die übrigen Kacheln ohne Lücke und ohne Fehler angezeigt.
- [ ] AK-15: Angenommen ein angemeldeter Nutzer, wenn er eine Chat-Nachricht sendet, dann geht sie nur an `/api/stream/`; der alte Chat-Weg über `/api/webhook/` ist aus dem Frontend entfernt.
- [ ] AK-16: Angenommen die Sprachdateien, wenn sie gelesen werden, dann gibt es keine ungenutzten Texte der entfernten Kacheln und Links, in Deutsch wie in Englisch.

### Agent
- [ ] AK-17: Angenommen ein Admin, wenn er die bisherigen Endpunkte für n8n-Ausführungen, DMS-Abdeckung, DMS-Qualitäts-Warnungen oder deren Detailansicht im `alice-agent` aufruft, dann antwortet der Dienst mit 404.
- [ ] AK-18: Angenommen `alice-agent` ohne `N8N_*`-Variablen, wenn er startet, dann läuft er ohne Fehler und Warnungen zu n8n; die übrigen Dashboard-Endpunkte funktionieren.

### Doku
- [ ] AK-19: Angenommen `README.md`, `CLAUDE.md`, `docs/stack.md`, `.claude/rules/` und die Skills unter `.claude/skills/`, wenn sie gelesen werden, dann beschreiben sie n8n nicht mehr als Teil des Systems (Stack-Pack `n8n`, n8n-Regeln, Logging-Regel für Workflows, Deploy-Anweisungen). Historische Dokumente (`features/`, alte PRDs, Briefings) bleiben unverändert.

### Deploy und Live-Test
- [ ] AK-20: Angenommen das Feature ist gebaut, wenn die „Deploy-Schritte“ des PR gelesen werden, dann nennen sie in Reihenfolge: Voraussetzung prüfen (Lauf von PROJ-173 abgenommen), Container stoppen und entfernen, Server-Dateien abgleichen, nginx, Monitoring, `alice-agent` und Frontend aktualisieren, Gateway-Schlüssel entfernen, und wie man n8n samt alter Finanz-App wieder startet.
- [ ] AK-21: Die Deploy-Schritte löschen keine Datenordner, Datenbanken, Docker-Volumes, Collections oder Redis-Keys.
- [ ] AK-22 (Live-Test nach Deploy): Container von n8n und der Altdienste laufen nicht und starten auch nach `make up` nicht wieder.
- [ ] AK-23 (Live-Test nach Deploy): Chat (WebApp und Sprache), Finanzen, Einstellungen (Postfächer, DMS-Ordner), Wiki und ETL-Status funktionieren.
- [ ] AK-24 (Live-Test nach Deploy): Eine nach dem Deploy eingegangene Mail und eine neue NAS-Datei durchlaufen den ETL, und eine Änderung der freigegebenen Entitäten in Home Assistant wird übernommen.

## Edge Cases
- EC-1: Ein Gerät ruft noch eine entfernte Route auf (z. B. alter Browser-Tab): Der Aufruf schlägt fehl, nginx und die übrigen Dienste bleiben unberührt. Neuladen der WebApp behebt es.
- EC-2: Die Server-Dateien werden abgeglichen, während alte Container noch laufen: Die Deploy-Schritte stoppen sie vorher, damit keine verwaisten Container übrig bleiben.
- EC-3: Der Abgleich der Server-Dateien löscht auf dem Server, was im Repository fehlt: Die Deploy-Schritte nennen, was davor gesichert werden muss (`.env` von n8n und die Dateien der alten Finanz-App), damit ein Zurück möglich bleibt.
- EC-4: Ein bestehender Test setzt n8n-Routen oder entfernte Dateien voraus: Er wird an den neuen Stand angepasst, nicht ersatzlos gestrichen, soweit er anderes mitprüft.

## Technische Anforderungen
- Keine neuen Dienste, keine Schema-Änderungen an der Datenbank.
- Deploy erst, wenn die laufende Neuverarbeitung (PROJ-173, PROJ-181) abgeschlossen und geprüft ist: Der Gateway-Neustart würde sie stören.

## Offene Fragen
- Keine

## Product Decisions
- _Zuschnitt_: Abschaltung (PROJ-142) und Löschung der Altdaten (PROJ-182) sind getrennt, weil die Abschaltung umkehrbar ist und die Löschung nicht. (2026-12-29)
- _DMS-Vollständigkeit_: Kachel wird entfernt statt umgebaut; die ETL-Status-Ansicht (PROJ-122) zeigt den Stand der neuen Pipeline. (2026-12-29)
- _DMS-Qualitäts-Warnungen_: Kachel wird ebenfalls entfernt; sie liest nur die alten Weaviate-Collections, die die neue Pipeline nicht mehr füllt. Unsichere Klassifizierungen zeigt künftig PROJ-176. (2026-12-29)
- _Alte Finanz-App_: wird ohne Ersatz abgeschaltet; neue Abrechnungen kommen über Mail oder NAS-Ordner. (2026-12-29)
- _n8n insgesamt_: wird ganz entfernt, es gibt keine Workflows außerhalb von Alice. (2026-12-29)
- _PROJ-176_: keine Voraussetzung mehr, PROJ-142 braucht die Ansicht nicht. (2026-12-29)
