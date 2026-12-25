# PROJ-139: DMS-Ordner-API als Service

**Erstellt:** 2026-12-25
**Phase:** 4.5

<!-- Der Status steht nur in features/INDEX.md. Diese Datei schreibt nur der Mensch (/write-spec, /refine). -->

## Abhängigkeiten
- Benötigt: PROJ-116 (Datei-Erkennung): liest Pfad und Aktiv-Status aus `alice.dms_watched_folders`, legt die Wirkung von Löschen und Deaktivieren fest
- Benötigt: PROJ-118 (Klassifizierung): wertet den Ordnertyp nicht aus und hat dessen Entfernen hierher verschoben
- Wird benötigt von: PROJ-142 (n8n-Abschaltung): löscht die inaktiven Workflows und die Spalten `suggested_type` und `sort_order`

## Ausgangslage
Der n8n-Workflow `alice-dms-folder-api` liefert unter `/api/webhook/dms/folders` die Ordnerverwaltung der WebApp (auflisten, anlegen, ändern, löschen, umsortieren, NAS durchsuchen). `alice-dms-folder-conflict-check` prüft Überschneidungen. Alles ist nur für `admin`. Dieses Feature löst beide ab und entfernt zwei Einstellungen, die im neuen ETL keine Wirkung mehr haben: Dokumenttyp und Reihenfolge.

## User Stories
- Als Admin möchte ich die überwachten NAS-Ordner nach Pfad sortiert sehen, damit Unterordner bei ihrem Oberordner stehen.
- Als Admin möchte ich einen Ordner über die NAS-Auswahl hinzufügen und dabei Überschneidungen mit erfassten Ordnern erkennen, damit ich nichts versehentlich doppelt erfasse.
- Als Admin möchte ich Pfad und Beschreibung ändern und einen Ordner aktivieren oder deaktivieren, damit die Überwachung zu meiner Ablage passt.
- Als Admin möchte ich vor dem Löschen wissen, was mit den Dokumenten passiert, damit ich sie nicht ungewollt aus Alice entferne.
- Als Admin möchte ich Fehlermeldungen in meiner eingestellten Sprache lesen.
- Als Betreiber möchte ich die Ordnerverwaltung ohne n8n betreiben.

## Außerhalb des Umfangs
- Löschen der Spalten `suggested_type` und `sort_order`, Umbau der DMS-Abdeckungskachel im Admin-Dashboard (PROJ-142)
- Änderungen an der Datei-Erkennung und an der Wirkung von Löschen und Deaktivieren
- Prüfung beim Speichern, ob der Ordner existiert, lesbar oder ein symbolischer Link ist
- Fehlertexte anderer Frontend-Dateien (PROJ-177)
- PDF-Passwörter auf derselben Einstellungsseite (laufen schon über `/api/etl/`)
- Löschen der Workflow-JSONs (PROJ-142)
- Parallelbetrieb alter und neuer API

## Akzeptanzkriterien

### Auflisten
- [ ] AK-1: Angenommen aktive und deaktivierte Ordner, wenn ein Admin `GET /api/dms/folders` aufruft, dann antwortet die API mit 200 und `{"folders": [...]}` mit allen Ordnern, jeweils genau mit `id`, `path`, `description`, `enabled`, `created_at`, `updated_at`.
- [ ] AK-2: Angenommen die Ordner `/mnt/nas/a`, `/mnt/nas/a-b` und `/mnt/nas/a/x`, wenn ein Admin die Liste abruft, dann ist die Reihenfolge `a`, `a/x`, `a-b` (Vergleich je Pfadabschnitt, ohne Groß-/Kleinschreibung).
- [ ] AK-3: Angenommen keine Ordner, wenn ein Admin die Liste abruft, dann antwortet die API mit 200 und `{"folders": []}`.

### Anlegen
- [ ] AK-4: Angenommen ein freier Pfad unterhalb von `/mnt/nas`, wenn ein Admin `POST /api/dms/folders` mit `path` und optional `description` aufruft, dann ist der Ordner aktiv gespeichert und die API antwortet mit 201 und dem Ordner (Felder wie AK-1).
- [ ] AK-5: Angenommen der Pfad `/mnt/nas//a/b/../c/`, wenn ein Admin ihn anlegt, dann wird `/mnt/nas/a/c` gespeichert.
- [ ] AK-6: Angenommen ein Pfad, der bereinigt außerhalb von `/mnt/nas` liegt (`/etc`, `/mnt/nas/../x`, `/mnt/nasx`), wenn ein Admin ihn anlegt, dann antwortet die API mit 400 `outside_mount` und nichts wird gespeichert.
- [ ] AK-7: Angenommen ein leerer oder fehlender Pfad, ein Pfad über 500 Zeichen bzw. `/mnt/nas` selbst, wenn ein Admin ihn anlegt, dann antwortet die API mit 400 `path_required`, `path_too_long` bzw. `path_is_mount`.
- [ ] AK-8: Angenommen der bereinigte Pfad ist schon erfasst (aktiv oder deaktiviert), wenn ein Admin ihn anlegt, dann antwortet die API mit 409 `path_exists`.
- [ ] AK-9: Angenommen der Pfad liegt ober- oder unterhalb eines erfassten Ordners, wenn ein Admin ihn anlegt, dann wird er gespeichert (201).

### Ändern
- [ ] AK-10: Angenommen ein vorhandener Ordner, wenn ein Admin `PUT /api/dms/folders` mit `id` und einem Teil von `path`, `description`, `enabled` aufruft, dann ändern sich nur die gesendeten Felder und die API antwortet mit 200 und dem Ordner; `description: null` leert die Beschreibung.
- [ ] AK-11: Angenommen ein vorhandener Ordner, wenn ein Admin seinen Pfad ändert, dann gelten die Regeln aus AK-5 bis AK-9; der eigene bisherige Pfad zählt nicht als Dublette.
- [ ] AK-12: Angenommen eine unbekannte `id`, eine fehlende oder ungültige `id` bzw. kein änderbares Feld, wenn ein Admin `PUT` aufruft, dann antwortet die API mit 404 `folder_not_found`, 400 `invalid_id` bzw. 400 `no_fields`.
- [ ] AK-13: Angenommen das NAS ist nicht erreichbar, wenn ein Admin Ordner auflistet, anlegt, ändert oder löscht, dann funktioniert das trotzdem.

### Löschen
- [ ] AK-14: Angenommen ein vorhandener Ordner, wenn ein Admin `DELETE /api/dms/folders?id=…` aufruft, dann ist der Eintrag gelöscht und die API antwortet mit 204; Dateien auf dem NAS bleiben unberührt.
- [ ] AK-15: Angenommen eine unbekannte bzw. fehlende oder ungültige `id`, wenn ein Admin `DELETE` aufruft, dann antwortet die API mit 404 `folder_not_found` bzw. 400 `invalid_id`.

### NAS durchsuchen
- [ ] AK-16: Angenommen ein Ordner mit Unterordnern, Dateien und symbolischen Links, wenn ein Admin `GET /api/dms/folders/browse?path=…` aufruft, dann antwortet die API mit 200, `path`, `conflictType` und `entries` (nur direkte Unterordner, nach Name sortiert, je `name`, `path`, `conflictType`); ohne `path` gilt `/mnt/nas`.
- [ ] AK-17: Angenommen aktive erfasste Ordner, wenn ein Admin das NAS durchsucht, dann ist `conflictType` gleich `exact` (selbst erfasst), `ancestor` (liegt unter einem erfassten), `descendant` (enthält einen erfassten) oder null; treffen mehrere zu, gilt diese Rangfolge. Deaktivierte Ordner und der Ordner aus `excludeFolderId` zählen nicht; `/mnt/nas` selbst hat immer null.
- [ ] AK-18: Angenommen ein Pfad, der bereinigt außerhalb von `/mnt/nas` liegt, wenn ein Admin ihn durchsucht, dann antwortet die API mit 400 `outside_mount` und liest kein Verzeichnis.
- [ ] AK-19: Angenommen der Ordner fehlt, ist nicht lesbar bzw. das NAS antwortet nicht, wenn ein Admin ihn durchsucht, dann antwortet die API mit 404 `path_not_found`, 503 `path_not_readable` bzw. 503 `nas_unreachable` (spätestens nach 10 Sekunden).

### Anmeldung und Fehlerformat
- [ ] AK-20: Angenommen ein fehlendes, abgelaufenes oder falsch signiertes JWT, wenn damit ein Endpunkt aufgerufen wird, dann antwortet er mit 401, ohne Daten zu lesen oder zu ändern.
- [ ] AK-21: Angenommen ein gültiges JWT einer anderen Rolle als `admin`, wenn damit ein Endpunkt aufgerufen wird, dann antwortet er mit 403 `forbidden`, ohne Daten zu lesen oder zu ändern.
- [ ] AK-22: Angenommen ein Fehler, wenn die API antwortet, dann hat die Antwort die Form `{"error": "<code>"}` ohne Anzeigetext, Datenbankmeldung oder Stacktrace.

### WebApp
- [ ] AK-23: Angenommen die DMS-Einstellungen, wenn ein Admin sie öffnet, dann gibt es in Tabelle (Desktop und mobil), Anlegen- und Bearbeiten-Dialog keinen Dokumenttyp und keinen Griff zum Verschieben mehr; nicht mehr benötigte Texte, Funktionen und Pakete sind entfernt.
- [ ] AK-24: Angenommen die geöffnete Liste, wenn ein Ordner angelegt oder sein Pfad geändert wird, dann steht er ohne Neuladen an der richtigen Stelle der Sortierung (AK-2).
- [ ] AK-25: Angenommen Sprache Deutsch bzw. Englisch, wenn die API einen Fehlercode liefert oder nicht erreichbar ist, dann erscheint die Meldung in dieser Sprache; `dms.ts` und `useDmsFolders.ts` enthalten keine fest verdrahteten Anzeigetexte. Ein unbekannter Code ergibt eine allgemeine übersetzte Meldung.
- [ ] AK-26: Angenommen der Löschen-Dialog, wenn ein Admin ihn öffnet, dann nennt er in beiden Sprachen den Pfad und sagt: Der Ordner wird aus der Überwachung entfernt; beim nächsten Nachtlauf gelten seine Dokumente in Alice als gelöscht, sofern sie nicht auch in einem anderen überwachten Ordner liegen; die Dateien auf dem NAS bleiben unverändert; sollen die Dokumente in Alice bleiben, den Ordner stattdessen deaktivieren.
- [ ] AK-27: Angenommen die Ordnerauswahl, wenn ein Admin darin navigiert, dann bleiben Navigation und Hinweise unverändert; nur `exact` und `/mnt/nas` selbst sperren die Auswahl.

### Routing und Betrieb
- [ ] AK-28: Angenommen die nginx-Konfiguration, wenn `/api/dms/folders` oder `/api/dms/folders/browse` aufgerufen wird, dann führt der Aufruf zum neuen Dienst (GET, POST, PUT, DELETE, OPTIONS mit CORS wie die übrigen API-Locations); die Location `/api/webhook/dms/` ist entfernt und `/api/dms/thumbnail/` bleibt unverändert.
- [ ] AK-29: Angenommen das gebaute Frontend, wenn die Ordnerverwaltung benutzt wird, dann ruft es `/api/webhook/dms/` nicht mehr auf.
- [ ] AK-30: Angenommen kein laufendes n8n, wenn `make up` ausgeführt wird, dann läuft der Dienst mit und alle Endpunkte funktionieren.
- [ ] AK-31: Angenommen vorhandene Werte in `suggested_type` und `sort_order`, wenn ein Ordner über die neue API geändert wird, dann bleiben diese Werte erhalten.
- [ ] AK-32: Angenommen die Deploy-Schritte im PR, dann nennen sie das Deaktivieren der n8n-Workflows `alice-dms-folder-api` und `alice-dms-folder-conflict-check` durch den Menschen; die JSONs bleiben in `workflows/`.

### Live-Test nach Deploy
- [ ] AK-33 (Live-Test nach Deploy): Die Einstellungen zeigen die produktiven Ordner nach Pfad sortiert, und die Auswahl zeigt alle NAS-Freigaben, die auch die Datei-Erkennung sieht.
- [ ] AK-34 (Live-Test nach Deploy): Ein leerer Testordner lässt sich anlegen, bearbeiten, deaktivieren und löschen; in der Browser-Netzwerkansicht laufen alle Aufrufe über `/api/dms/folders`.

## Edge Cases
- EC-1: PostgreSQL nicht erreichbar → 503 `database_unavailable`.
- EC-2: Zwei Admins legen gleichzeitig denselben Pfad an → einer bekommt 201, der andere 409 `path_exists`.
- EC-3: Ordner wurde in einem anderen Tab gelöscht → Ändern und Löschen liefern 404, die WebApp zeigt die übersetzte Meldung.
- EC-4: Hängende NAS-Freigabe → nur das Durchsuchen läuft in den Timeout, die übrigen Endpunkte antworten normal.
- EC-5: Ordnername ist kein gültiges UTF-8 → der Eintrag wird beim Durchsuchen ausgelassen, die übrigen erscheinen.
- EC-6: Pfad mit Leerzeichen, Umlauten oder SQL-Sonderzeichen → wird wörtlich als Wert behandelt.
- EC-7: Altes Frontend im Browser-Cache sendet noch `suggested_type` → das Feld wird ignoriert.

## Technische Anforderungen
- Python-Dienst nach `docs/stack.md`; ob eigener Container oder Teil eines bestehenden Dienstes, entscheidet die Factory in `design.md`.
- JWT-Prüfung mit dem RS256-Public-Key wie bei `alice-agent` (Signatur und Ablaufzeit).
- Datenbankzugriffe nur mit gebundenen Parametern.
- NAS-Zugriff nur lesend, über dieselben zentral gepflegten Freigaben wie die Datei-Erkennung.
- Keine Schemaänderung.

## Offene Fragen
- Keine

## Product Decisions
- Dokumenttyp entfällt in API und WebApp: Der ETL wertet ihn seit PROJ-118 nicht aus, eine Auswahl ohne Wirkung führt in die Irre. Die Spalte bleibt bis PROJ-142, weil die DMS-Abdeckungskachel sie liest (2026-12-25)
- Drag & Drop und Reorder-Endpunkt entfallen, Sortierung nach Pfad: Die Reihenfolge wirkt seit PROJ-116 nicht mehr; nach Pfad stehen Unterordner bei ihrem Oberordner (2026-12-25)
- Beim Speichern wird zusätzlich nur geprüft, dass der Pfad unterhalb von `/mnt/nas` liegt: Die Auswahl liefert gültige Pfade, verschwundene Ordner behandelt die Datei-Erkennung; der Server verlässt sich aber nicht auf den Browser (2026-12-25)
- Fehlercodes statt Texte in der API, Übersetzung in der WebApp: Meldungen folgen der Spracheinstellung, und PROJ-177 muss die API nicht erneut ändern (2026-12-25)
- Löschen-Dialog korrigiert, Verhalten unverändert: Der alte Text („Bereits gescannte Dokumente bleiben erhalten“) widersprach PROJ-116 (2026-12-25)
- Überschneidungen mit Ober- und Unterordnern bleiben erlaubt, deaktivierte Ordner werden in der Auswahl nicht markiert: Verhalten wie bisher (2026-12-25)
- Fehler beim Durchsuchen liefern 404 oder 503 statt immer 500, Abbruch nach 10 Sekunden: Der Admin sieht, ob der Ordner fehlt oder das NAS hängt (2026-12-25)
- Neuer Pfad `/api/dms/folders`, kein Parallelbetrieb: wie bei PROJ-138 (2026-12-25)
- Die nginx-Location `/api/webhook/dms/` entfällt schon mit diesem Feature: Nur diese API nutzt sie (2026-12-25)
