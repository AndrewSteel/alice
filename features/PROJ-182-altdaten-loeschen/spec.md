# PROJ-182: Altdaten löschen

**Erstellt:** 2026-12-30
**Phase:** 4.5

<!-- Der Status steht nur in features/INDEX.md. Diese Datei schreibt nur der Mensch (/write-spec, /refine). -->

## Abhängigkeiten
- Benötigt: PROJ-142 (n8n, alte Finanz-App und Altdienste sind abgeschaltet)
- Benötigt: PROJ-173 (Finanzdaten in Alice, Lauf geprüft)
- Ändert: PROJ-125 (Ortsübernahme aus der alten Collection `Image` entfällt)

## Ziel
Alle Daten des alten Systems sind vom Server entfernt, und kein Dienst und kein Skript erwartet sie noch oder legt sie neu an. Was sich nicht neu erzeugen lässt, liegt vorher in einer geprüften Sicherung. Das Löschen ist nicht umkehrbar, deshalb startet es nur der Mensch, und ein Probelauf zeigt vorher, was gelöscht würde.

## User Stories
- Als Admin möchte ich vor dem Löschen sehen, was mit welcher Anzahl und Größe gelöscht würde, damit ich keinen Fehler mache, den ich nicht zurücknehmen kann.
- Als Admin möchte ich die nicht wiederherstellbaren Altdaten vorher gesichert haben, damit ich später noch hineinsehen kann.
- Als Admin möchte ich Speicherplatz und Übersicht zurückgewinnen, damit auf dem Server nur liegt, was Alice benutzt.
- Als Entwickler (auch die Software Factory) möchte ich nur die gültigen Collections, Spalten und Schlüssel vorfinden, damit neue Features nicht auf Altdaten aufbauen.

## Umfang der Löschung

| Bereich | Wird gelöscht | Bleibt | Sicherung |
| ------- | ------------- | ------ | --------- |
| Weaviate | `Document`, `Invoice`, `BankStatement`, `BankTransaction`, `Contract`, `SecuritySettlement`, `Email`, `Image` | `DocumentChunk`, `EmailChunk`, `ImageChunk`, `HAIntent`, `AliceMemory` | nein |
| Redis | alle Schlüssel mit Präfix `alice:dms:` | alle anderen, insbesondere `sot:*` | nein |
| Spalten | `suggested_type`, `sort_order` in `alice.dms_watched_folders`, samt Index auf `sort_order` | alle übrigen Spalten und Zeilen | nein |
| Datenbanken | `n8nmemory`, `finance`, `kanboard`; Datenbanknutzer `kanboard` | `alice`, `postgres`; Datenbanknutzer `n8n` (EC-5) | ja |
| Ordner | `/srv/warm/n8n`, `/srv/warm/kanboard` | alle übrigen unter `/srv/warm` | ja (ohne Zwischenspeicher, AK-11) |
| Alte Vorschaubilder | `/srv/warm/documents/thumbnails` | `/srv/warm/thumbnails` (neue Vorschaubilder) | nein |
| Docker-Images | `n8nio/n8n`, `kanboard/kanboard` | alle übrigen | nein |

## Außerhalb des Umfangs
- Weitere Tabellen im Schema `alice`, auch wenn sie leer sind oder kein Dienst sie direkt anspricht (`auth_sessions`, `webauthn_challenges`, `permissions_home_assistant`)
- Kürzen wachsender Tabellen, die noch benutzt werden (z. B. `ha_sync_log`, `reconcile_gaps`)
- Weitere Ordner unter `/srv/warm` (z. B. `ollama-3090`, `dockge`) und nicht zugeordnete Docker-Volumes
- Automatisches Löschen der Sicherung
- Wiederherstellen per Skript; der Weg zurück steht nur als Anleitung in den Deploy-Schritten
- Automatisches oder zeitgesteuertes Löschen durch einen Dienst

## Akzeptanzkriterien

### Vorarbeit in Diensten und Schema
- [ ] AK-1: Angenommen ein neues Bild mit GPS-Koordinaten und ein Weaviate ohne die Collection `Image`, wenn der Ort ermittelt wird, dann fragt die Bildverarbeitung direkt Geoapify, und der Ort steht in der Quell-Markdown.
- [ ] AK-2: Angenommen die Bildverarbeitung, wenn Code und Beispiel-Konfiguration gelesen werden, dann gibt es die Ortsübernahme aus der alten Collection samt ihren Einstellungen nicht mehr. Tageslimit und Wiederholungen von Geoapify verhalten sich wie vorher.
- [ ] AK-3: Angenommen ein leeres Weaviate, wenn das Skript zum Anlegen der Collections läuft, dann entstehen genau die fünf Collections der Spalte „Bleibt“; die Schemadateien der gelöschten Collections sind aus dem Repository entfernt.
- [ ] AK-4: Angenommen eine leere Datenbank, wenn das Schema eingespielt wird, dann hat `alice.dms_watched_folders` die Spalten `suggested_type` und `sort_order` nicht.
- [ ] AK-5: Angenommen eine Datenbank ohne die beiden Spalten, wenn ein Admin DMS-Ordner auflistet, anlegt, ändert und löscht, dann funktioniert alles wie vorher; ein mitgeschicktes `suggested_type` wird weiterhin ignoriert.
- [ ] AK-6: Angenommen das Repository nach dem Umbau, wenn Dienste, Skripte und Frontend durchsucht werden, dann liest oder schreibt keine Stelle die gelöschten Collections, Spalten oder Redis-Schlüssel, außer dem Löschskript selbst. Gleichnamige Dokumenttypen (z. B. `Invoice`) sind davon nicht betroffen.

### Sicherung
- [ ] AK-7: Angenommen ein vom Admin angegebener Zielordner, wenn die Sicherung läuft, dann enthält er die drei Datenbanken sowie die Ordner von n8n und Kanboard als komprimiertes Archiv, dazu eine Liste mit Name, Größe und Prüfsumme je Datei.
- [ ] AK-8: Angenommen eine fertige Sicherung, wenn sie geprüft wird, dann stimmen alle Prüfsummen, jedes Archiv ist lesbar, und jede gesicherte Datenbank lässt sich in eine leere Datenbank einspielen und hat dort dieselben Tabellen und Zeilenzahlen.
- [ ] AK-9: Angenommen der Zielordner liegt in einem von Alice überwachten Ordner, wenn die Sicherung gestartet wird, dann bricht sie mit einer verständlichen Meldung ab und schreibt nichts.
- [ ] AK-10: Angenommen die Sicherung ist geschrieben, wenn die Dateirechte geprüft werden, dann kann nur der ausführende Nutzer sie lesen.
- [ ] AK-11: Angenommen der n8n-Ordner, wenn er gesichert wird, dann fehlen im Archiv der Zwischenspeicher (`cache`) und die Datei mit dem Verschlüsselungsschlüssel (`data/config`). Die Workflows bleiben lesbar, die gespeicherten Zugangsdaten nicht.

### Probelauf
- [ ] AK-12: Angenommen das Löschskript wird ohne weitere Angaben gestartet, wenn es durchläuft, dann zeigt es je Bereich, was gelöscht würde, mit Anzahl und, wo verfügbar, Größe, und verändert nichts.
- [ ] AK-13: Angenommen in Weaviate gibt es eine Collection oder in PostgreSQL eine Datenbank, die weder unter „Wird gelöscht“ noch unter „Bleibt“ steht, wenn der Probelauf läuft, dann nennt er sie als unbekannt; sie wird nie gelöscht.
- [ ] AK-14: Angenommen im n8n-Eingangsordner liegt eine Datei, deren Prüfsumme in Alice nicht als Quelle bekannt ist, wenn der Probelauf läuft, dann nennt er sie und meldet, dass der Bereich „Ordner“ gesperrt ist.

### Löschen
- [ ] AK-15: Angenommen der ausdrückliche Lösch-Schalter fehlt, wenn das Skript gestartet wird, dann löscht es nichts, auch wenn ein Bereich angegeben ist.
- [ ] AK-16: Angenommen der Lösch-Schalter und ein Bereich sind angegeben, wenn das Skript läuft, dann löscht es nur diesen Bereich, und alles unter „Bleibt“ ist danach unverändert vorhanden.
- [ ] AK-17: Angenommen es gibt keine Sicherung oder ihre Prüfung schlägt fehl, wenn Datenbanken oder Ordner gelöscht werden sollen, dann bricht das Skript vorher ab, nennt den Grund und löscht nichts.
- [ ] AK-18: Angenommen auf eine der drei Datenbanken gibt es noch eine Verbindung, oder ein Container bindet einen der Ordner ein, wenn der Bereich gelöscht werden soll, dann bricht das Skript ab und nennt Verbindung oder Container. Es trennt und stoppt nichts selbst.
- [ ] AK-19: Angenommen eine Datei im n8n-Eingangsordner ist in Alice nicht bekannt, wenn der Bereich „Ordner“ gelöscht werden soll, dann bricht das Skript ab und löscht keinen Ordner.
- [ ] AK-20: Angenommen ein Bereich ist schon gelöscht, wenn er noch einmal gelöscht wird, dann meldet das Skript „nichts zu tun“ und endet ohne Fehler.
- [ ] AK-21: Angenommen ein Bereich wurde bearbeitet, wenn das Skript endet, dann zeigt es, was gelöscht wurde und was noch vorhanden ist, und endet nur dann mit Erfolg, wenn vom Bereich nichts übrig ist.
- [ ] AK-22: Angenommen in Redis liegen über 50.000 Schlüssel mit dem Präfix, wenn sie gelöscht werden, dann bleibt Redis dabei für andere Dienste benutzbar (keine blockierende Gesamtabfrage).

### Doku und Deploy
- [ ] AK-23: Angenommen `CLAUDE.md`, `README.md` und `docs/stack.md`, wenn sie gelesen werden, dann nennen sie die gelöschten Collections, Spalten, Datenbanken und Ordner nicht mehr als Teil des Systems. Historische Dokumente bleiben unverändert.
- [ ] AK-24: Angenommen das Feature ist gebaut, wenn die „Deploy-Schritte“ des PR gelesen werden, dann nennen sie in dieser Reihenfolge: geänderte Dienste aktualisieren und prüfen, Sicherung anlegen und prüfen, Probelauf, Löschen je Bereich, Abschlussprüfung. Dazu steht dort, wie man eine Datenbank aus der Sicherung zurückholt, und der Hinweis, dass nur der Mensch löscht.
- [ ] AK-25 (Live-Test nach Deploy): Der Probelauf auf dem Server nennt nur die Bestände aus der Tabelle „Umfang der Löschung“.
- [ ] AK-26 (Live-Test nach Deploy): Nach dem Löschen bekommt ein neues Foto mit GPS seinen Ort und ist im Chat auffindbar.
- [ ] AK-27 (Live-Test nach Deploy): Nach dem Löschen funktionieren Chat (Dokumente, Mails, Bilder, Wiki), Finanzen, DMS-Ordner, ETL-Status und Vorschaubilder; eine neue NAS-Datei und eine neue Mail durchlaufen den ETL.
- [ ] AK-28 (Live-Test nach Deploy): Am Tag nach dem Löschen sind keine alten Collections und keine `alice:dms:`-Schlüssel neu entstanden.

## Edge Cases
- EC-1: Das Löschen bricht mittendrin ab (Verbindung weg, Strg+C): Ein neuer Lauf macht dort weiter, der schon gelöschte Teil stört nicht (AK-20).
- EC-2: Weaviate, Redis oder PostgreSQL ist nicht erreichbar: Das Skript nennt das System und endet mit Fehler. Es wertet „nicht erreichbar“ nie als „nichts vorhanden“.
- EC-3: Der Zielordner der Sicherung hat zu wenig Platz oder ist nicht beschreibbar: Die Sicherung bricht mit Meldung ab, und eine unvollständige Sicherung gilt nicht als vorhanden.
- EC-4: Dem ausführenden Nutzer fehlen Rechte an einem Ordner: Das Skript meldet das vor dem ersten Löschen und nicht erst nach der Hälfte.
- EC-5: Der Datenbanknutzer `n8n` ist der bei der Einrichtung angelegte Administrator von PostgreSQL und kann nicht gelöscht werden. Er bleibt bestehen; der Probelauf weist darauf hin.
- EC-6: Bilder werden nach dem Löschen komplett neu verarbeitet: Orte kommen dann nur noch von Geoapify, das Tageslimit verteilt sie auf mehrere Tage. Das ist akzeptiert.
- EC-7: Ein alter Browser-Tab schickt beim Speichern eines DMS-Ordners noch `suggested_type`: Der Wert wird ignoriert, das Speichern klappt (AK-5).

## Technische Anforderungen
- Kein neuer Dienst und kein neuer Container; Sicherung und Löschen laufen als Skript, das der Admin auf dem Server startet.
- Keine Zugangsdaten im Skript oder in seiner Ausgabe; sie kommen aus der Umgebung der vorhandenen Dienste.
- Ausgaben des Skripts nennen keine Dokumentinhalte.
- Tests laufen gegen Wegwerf-Instanzen von PostgreSQL, Redis und Weaviate sowie temporäre Ordner; die Pfade und Adressen sind dafür einstellbar.

## Offene Fragen
- Keine

## Product Decisions
- _Sicherung_: Datenbanken und Ordner von n8n, alter Finanz-App und Kanboard werden einmalig gesichert, weil sie sich nicht neu erzeugen lassen. Der Admin bestimmt Zielordner und Aufbewahrung. (2026-12-30)
- _Keine Sicherung_ für Weaviate, Redis, Spalten, alte Vorschaubilder und Images: Der neue Bestand stammt aus den Originalen, die Images lassen sich neu laden. (2026-12-30)
- _Skript mit Probelauf_ statt einzelner Befehle in den Deploy-Schritten: von der Factory testbar, und ein Tippfehler kann nichts Falsches löschen. (2026-12-30)
- _Alte Vorschaubilder und Docker-Images_ sind aufgenommen: Kein Container benutzt sie noch. (2026-12-30)
- _Tabellen zu Anmeldung und Rechten_ bleiben: Sie gehören nicht zum Altbestand. (2026-12-30)
- _Ortsübernahme bei Bildern_ entfällt: Der Ort-Schritt ist für alle vorhandenen Bilder abgeschlossen, und ohne die alte Collection würden neue Bilder sonst hängen bleiben. (2026-12-30)
- _Verschlüsselungsschlüssel von n8n_ kommt nicht in die Sicherung: Die Workflows bleiben nachlesbar, alte Zugangsdaten liegen aber nicht entschlüsselbar auf dem NAS. (2026-12-30)
