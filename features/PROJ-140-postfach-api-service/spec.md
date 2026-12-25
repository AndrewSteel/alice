# PROJ-140: Postfach-API als Service

**Erstellt:** 2026-12-25
**Phase:** 4.5

<!-- Der Status steht nur in features/INDEX.md. Diese Datei schreibt nur der Mensch (/write-spec, /refine). -->

## Abhängigkeiten
- Benötigt: PROJ-121 (Rollenmodell): alle Postfächer sind für `admin` und `haushalt` sichtbar, verwalten darf nur `admin`
- Benötigt: PROJ-123 (Mail-Import): liest die Postfächer, pflegt Status, Fehlerursache, Mail-Anzahl und Zeitpunkt der letzten Synchronisierung, legt die Wirkung des Löschens fest
- Benötigt: PROJ-138 (Session-API als Service): hat `/api/webhook/alice/` wegen der Postfach-API stehen lassen
- Wird benötigt von: PROJ-142 (n8n-Abschaltung): entfernt Workflow-JSON, Code von `alice-mail-reader` und die alte Weaviate-Collection `Email`

## Ausgangslage
Der n8n-Workflow `alice-mail-api` liefert unter `/api/webhook/alice/mailboxes` die Postfach-Verwaltung der WebApp. Zum Verschlüsseln der Passwörter und für den Verbindungstest ruft er den Container `alice-mail-reader` auf. Dieses Feature löst beide ab und behebt dabei folgende Mängel:
- Das JWT wird nur dekodiert, seine Signatur nicht geprüft. `/api/webhook/alice/users` liefert die Nutzerliste ganz ohne Anmeldung.
- Ein Postfach wird auch bei fehlgeschlagenem Verbindungstest gespeichert, erneutes Absenden erzeugt ein Duplikat.
- Beim Ändern gibt es keinen Test, der Status springt ungeprüft auf „Aktiv“.
- Haushaltsmitglieder bekommen Host und Benutzername geliefert, obwohl die WebApp sie verdeckt.
- Der Löschen-Dialog beschreibt nicht, was seit PROJ-123 tatsächlich passiert.

## User Stories
- Als Admin möchte ich ein Postfach nur mit funktionierenden Zugangsdaten speichern, damit ich Tippfehler sofort bemerke und keine Duplikate entstehen.
- Als Admin möchte ich beim Ändern der Zugangsdaten sofort sehen, ob sie stimmen, damit der Import nicht unbemerkt ausfällt.
- Als Admin möchte ich vor dem Löschen eines Postfachs wissen, was mit den Mails in Alice geschieht.
- Als Haushaltsmitglied möchte ich sehen, ob die Postfächer aktuell sind, ohne dass mir Zugangsdaten übermittelt werden.
- Als Nutzer möchte ich Fehlermeldungen und Fehlerursachen in meiner eingestellten Sprache lesen.
- Als Betreiber möchte ich die Postfach-Verwaltung ohne n8n und ohne `alice-mail-reader` betreiben.

## Außerhalb des Umfangs
- Ersatz für `/api/webhook/alice/users` (wird nirgends mehr benutzt, entfällt ersatzlos)
- Änderungen am Mail-Import außer der Fehlerursache als Code
- Sofortiges Entfernen der Mails beim Löschen eines Postfachs
- Aufräumen in der alten Weaviate-Collection `Email`, Löschen des Workflow-JSON und des Codes von `alice-mail-reader` (PROJ-142)
- Postfach deaktivieren, Besitzer ändern, OAuth-Anmeldung, weitere IMAP-Ordner
- Eigener Knopf „Verbindung testen“ oder „Jetzt synchronisieren“
- Bereinigen vorhandener Duplikate
- Fehlertexte anderer Frontend-Dateien (PROJ-177)
- Parallelbetrieb alter und neuer API

## Fehlercodes für die Verbindung
API und Mail-Import verwenden dieselben Codes:

| Code | Bedeutung |
| --- | --- |
| `login_rejected` | Benutzername oder Passwort falsch |
| `server_not_found` | Hostname nicht auflösbar |
| `server_unreachable` | Verbindung abgelehnt oder Netzwerkfehler |
| `connection_timeout` | Zeitüberschreitung |
| `tls_failed` | TLS-Verbindung oder Zertifikat fehlerhaft |
| `connection_lost` | Verbindung während der Arbeit abgebrochen |
| `password_unreadable` | gespeichertes Passwort nicht entschlüsselbar |
| `imap_error` | jeder andere Fehler des Mailservers |

## Akzeptanzkriterien

### Auflisten
- [ ] AK-1: Angenommen vorhandene Postfächer, wenn ein Admin `GET /api/mail/mailboxes` aufruft, dann antwortet die API mit 200 und `{"mailboxes": [...]}`, neueste zuerst, jeweils genau mit `id`, `display_name`, `imap_host`, `imap_port`, `imap_username`, `ssl_enabled`, `sync_interval`, `start_date`, `owner_name`, `status`, `last_error`, `mails_indexed`, `last_synced_at`, `created_at`.
- [ ] AK-2: Angenommen vorhandene Postfächer verschiedener Besitzer, wenn ein Nutzer der Rolle `haushalt` die Liste abruft, dann bekommt er alle Postfächer, jeweils genau mit `id`, `display_name`, `status`, `last_error`, `mails_indexed`, `last_synced_at`.
- [ ] AK-3: Angenommen `last_error` enthält noch einen alten Satz statt eines Codes aus der Tabelle, wenn ein Nutzer der Rolle `haushalt` die Liste abruft, dann liefert die API `imap_error` statt des Satzes (er kann den Hostnamen enthalten); ein Admin bekommt den Satz unverändert.
- [ ] AK-4: Angenommen keine Postfächer, wenn die Liste abgerufen wird, dann antwortet die API mit 200 und `{"mailboxes": []}`.
- [ ] AK-5: Angenommen ein beliebiger Endpunkt, wenn er antwortet, dann enthält die Antwort nie ein Passwort, auch nicht verschlüsselt.

### Anlegen
- [ ] AK-6: Angenommen gültige Angaben und ein IMAP-Server, der die Anmeldung annimmt, wenn ein Admin `POST /api/mail/mailboxes` aufruft, dann ist das Postfach mit Status `active` und dem aufrufenden Admin als Besitzer gespeichert, zum Import fällig, und die API antwortet mit 201 und dem Postfach (Felder wie AK-1).
- [ ] AK-7: Angenommen der Verbindungstest schlägt fehl, wenn ein Admin ein Postfach anlegt, dann antwortet die API mit 422 und dem passenden Code aus der Tabelle, und nichts wird gespeichert.
- [ ] AK-8: Angenommen ein IMAP-Server, der nicht antwortet, wenn ein Admin ein Postfach anlegt, dann antwortet die API nach spätestens 15 Sekunden mit 422 `connection_timeout`.
- [ ] AK-9: Angenommen fehlende oder leere Pflichtangaben (`display_name`, `imap_host`, `imap_username`, `password`), wenn ein Admin ein Postfach anlegt, dann antwortet die API mit 400 `display_name_required`, `imap_host_required`, `imap_username_required` bzw. `password_required`, ohne den Mailserver zu kontaktieren.
- [ ] AK-10: Angenommen ein Port außerhalb 1–65535, ein Intervall außerhalb 1–1440, ein ungültiges Startdatum bzw. ein Textfeld über 255 Zeichen (`display_name`, `imap_host`, `imap_username`), wenn ein Admin ein Postfach anlegt, dann antwortet die API mit 400 `invalid_port`, `invalid_sync_interval`, `invalid_start_date` bzw. `field_too_long`, ohne den Mailserver zu kontaktieren.
- [ ] AK-11: Angenommen `imap_port`, `ssl_enabled`, `sync_interval` und `start_date` fehlen, wenn ein Admin ein Postfach anlegt, dann gelten 993, `true`, 15 und kein Startdatum.
- [ ] AK-12: Angenommen es gibt schon ein Postfach mit gleichem Host und Benutzernamen (ohne Groß-/Kleinschreibung und umgebende Leerzeichen), wenn ein Admin es anlegt, dann antwortet die API mit 409 `mailbox_exists`, ohne den Mailserver zu kontaktieren.

### Ändern
- [ ] AK-13: Angenommen ein vorhandenes Postfach, wenn ein Admin `PUT /api/mail/mailboxes` mit `id` und einem Teil der Felder aufruft, dann ändern sich nur die gesendeten Felder und die API antwortet mit 200 und dem Postfach (Felder wie AK-1); `start_date: null` entfernt das Startdatum, ein fehlendes oder leeres `password` lässt das Passwort unverändert. Es gelten die Prüfungen aus AK-9 und AK-10 für die gesendeten Felder.
- [ ] AK-14: Angenommen Host, Port, Benutzername oder SSL weichen vom gespeicherten Wert ab oder ein Passwort wurde gesendet, wenn ein Admin speichert, dann testet die API zuerst die Verbindung mit den neuen Werten (ohne neues Passwort mit dem gespeicherten). Erst nach Erfolg wird gespeichert, der Status ist `active` und `last_error` leer.
- [ ] AK-15: Angenommen dieser Test schlägt fehl, wenn ein Admin speichert, dann antwortet die API wie in AK-7 und AK-8, und das Postfach bleibt vollständig unverändert.
- [ ] AK-16: Angenommen nur Anzeigename, Intervall oder Startdatum weichen vom gespeicherten Stand ab, auch wenn die WebApp alle Felder mitsendet, wenn ein Admin speichert, dann gibt es keinen Verbindungstest, und `status` und `last_error` bleiben unverändert.
- [ ] AK-17: Angenommen Zugangsdaten (wie AK-14) oder Startdatum wurden geändert, wenn gespeichert wurde, dann ist das Postfach sofort zum Import fällig. Bei anderen Änderungen bleibt der nächste Termin unverändert.
- [ ] AK-18: Angenommen Host und Benutzername würden denen eines anderen Postfachs entsprechen, wenn ein Admin sie ändert, dann antwortet die API mit 409 `mailbox_exists`. Das Postfach selbst zählt nicht, und bei unveränderten Zugangsdaten wird nicht geprüft (vorhandene Duplikate bleiben bearbeitbar).
- [ ] AK-19: Angenommen eine unbekannte `id`, eine fehlende oder ungültige `id` bzw. kein änderbares Feld, wenn ein Admin `PUT` aufruft, dann antwortet die API mit 404 `mailbox_not_found`, 400 `invalid_id` bzw. 400 `no_fields`.

### Löschen
- [ ] AK-20: Angenommen ein vorhandenes Postfach, wenn ein Admin `DELETE /api/mail/mailboxes?id=…` aufruft, dann ist nur der Postfach-Eintrag gelöscht und die API antwortet mit 204. Quellen-Register, Mail-Archiv, Weaviate und Mailserver werden dabei nicht verändert.
- [ ] AK-21: Angenommen eine unbekannte bzw. fehlende oder ungültige `id`, wenn ein Admin `DELETE` aufruft, dann antwortet die API mit 404 `mailbox_not_found` bzw. 400 `invalid_id`.

### Anmeldung, Fehlerformat und Schutz der Passwörter
- [ ] AK-22: Angenommen ein fehlendes, abgelaufenes oder falsch signiertes JWT, wenn damit ein Endpunkt aufgerufen wird, dann antwortet er mit 401, ohne Daten zu lesen oder zu ändern.
- [ ] AK-23: Angenommen ein gültiges JWT, wenn `haushalt` anlegen, ändern oder löschen will oder `guest` irgendeinen Endpunkt aufruft, dann antwortet die API mit 403 `forbidden`, ohne Daten zu ändern oder den Mailserver zu kontaktieren.
- [ ] AK-24: Angenommen ein Fehler, wenn die API antwortet, dann hat die Antwort die Form `{"error": "<code>"}` ohne Anzeigetext, Meldung des Mailservers, Datenbankmeldung oder Stacktrace.
- [ ] AK-25: Angenommen ein über die neue API gespeichertes Passwort (auch mit Umlauten, Leerzeichen und Sonderzeichen), wenn `alice-mail-import` es liest, dann entschlüsselt er genau den eingegebenen Wert. Vorhandene Passwörter bleiben gültig.
- [ ] AK-26: Angenommen erfolgreiche und fehlgeschlagene Aufrufe, wenn man die Logs des Dienstes durchsucht, dann enthalten sie weder Passwörter noch den Schlüssel.

### Mail-Import
- [ ] AK-27: Angenommen der Mail-Import kann ein Postfach nicht nutzen, wenn er den Status `error` setzt, dann steht in `last_error` der passende Code aus der Tabelle statt eines Satzes. Einzelheiten stehen im Log. Das übrige Verhalten des Imports bleibt unverändert.

### WebApp
- [ ] AK-28: Angenommen der Dialog zum Anlegen oder Bearbeiten, wenn der Verbindungstest fehlschlägt oder das Postfach schon existiert, dann bleibt der Dialog mit allen Eingaben offen und zeigt die übersetzte Ursache. Erneutes Absenden nach einer Korrektur ergibt genau ein Postfach.
- [ ] AK-29: Angenommen ein laufender Verbindungstest, wenn der Admin wartet, dann ist der Speichern-Knopf gesperrt und zeigt an, dass die Verbindung geprüft wird.
- [ ] AK-30: Angenommen ein Nutzer der Rolle `haushalt`, wenn er die Postfächer öffnet, dann sieht er Anzeigename, Status mit Fehlerursache, Anzahl der Mails und Zeitpunkt der letzten Synchronisierung, aber keine Spalten „Host“, „Besitzer“ und „Aktionen“.
- [ ] AK-31: Angenommen ein Admin, wenn er die Postfächer öffnet, dann sieht er zusätzlich zu den bisherigen Spalten den Zeitpunkt der letzten Synchronisierung (im Format der eingestellten Sprache, ohne Synchronisierung „—“).
- [ ] AK-32: Angenommen Sprache Deutsch bzw. Englisch, wenn die API einen Fehlercode liefert, nicht erreichbar ist oder `last_error` einen Code enthält, dann erscheint die Meldung in dieser Sprache. Ein unbekannter API-Code ergibt eine allgemeine übersetzte Meldung, ein alter Satz in `last_error` erscheint unverändert. `mailApi.ts` und `useMailboxes.ts` enthalten keine fest verdrahteten Anzeigetexte.
- [ ] AK-33: Angenommen der Löschen-Dialog, wenn ein Admin ihn öffnet, dann nennt er in beiden Sprachen Name und Host und sagt: Das Postfach wird nicht mehr importiert; nach dem nächsten Nachtlauf gelten seine Mails in Alice als gelöscht, sofern sie nicht auch in einem anderen Postfach liegen; Mail-Archiv und Mails auf dem Mailserver bleiben erhalten.
- [ ] AK-34: Angenommen das Frontend, wenn man es durchsucht, dann sind die nicht mehr benötigte Nutzerabfrage in `mailApi.ts` und die Sonderbehandlung der n8n-Antwortformate entfernt.

### Routing und Betrieb
- [ ] AK-35: Angenommen die nginx-Konfiguration, wenn `/api/mail/mailboxes` aufgerufen wird, dann führt der Aufruf zum neuen Dienst (GET, POST, PUT, DELETE, OPTIONS mit CORS wie die übrigen API-Locations). Die Location `/api/webhook/alice/` ist entfernt, und `/api/webhook/alice/users` erreicht n8n nicht mehr.
- [ ] AK-36: Angenommen das gebaute Frontend, wenn die Postfach-Verwaltung benutzt wird, dann ruft es `/api/webhook/alice/` nicht mehr auf.
- [ ] AK-37: Angenommen weder n8n noch `alice-mail-reader` laufen, wenn `make up` ausgeführt wird, dann läuft der neue Dienst mit, alle Endpunkte funktionieren, und `alice-mail-reader` wird nicht gestartet.
- [ ] AK-38: Angenommen die Deploy-Schritte im PR, dann nennen sie das Deaktivieren des n8n-Workflows `alice-mail-api`, das Stoppen von `alice-mail-reader`, das Neubauen von `alice-mail-import` und das Setzen des vorhandenen Schlüssels `MAIL_ENC_KEY` für den neuen Dienst durch den Menschen. Workflow-JSON und Code von `alice-mail-reader` bleiben im Repo.

### Live-Test nach Deploy
- [ ] AK-39 (Live-Test nach Deploy): Die Einstellungen zeigen die produktiven Postfächer mit aktuellem Status. Der Import läuft mit den vorhandenen Passwörtern weiter.
- [ ] AK-40 (Live-Test nach Deploy): Beim produktiven Postfach wird ein falsches neues Passwort mit „Anmeldung abgelehnt“ zurückgewiesen, und der Import läuft danach unverändert weiter. Das Ändern des Anzeigenamens gelingt ohne Verbindungstest.
- [ ] AK-41 (Live-Test nach Deploy): In der Browser-Netzwerkansicht laufen alle Aufrufe über `/api/mail/mailboxes`. Die Antwort für ein Haushaltsmitglied enthält weder Host noch Benutzername.

## Edge Cases
- EC-1: PostgreSQL nicht erreichbar → 503 `database_unavailable`.
- EC-2: `MAIL_ENC_KEY` fehlt → Anlegen und Ändern von Zugangsdaten liefern 503 `encryption_unavailable`, nichts wird gespeichert. Auflisten, Löschen und Änderungen ohne Zugangsdaten funktionieren.
- EC-3: Das gespeicherte Passwort lässt sich nicht entschlüsseln → Ändern von Host, Port, Benutzername oder SSL ohne neues Passwort liefert 422 `password_unreadable`. Mit neuem Passwort funktioniert es.
- EC-4: Zwei gleichzeitige Anfragen legen dasselbe Postfach an → eine bekommt 201, die andere 409 `mailbox_exists`, es gibt genau ein Postfach.
- EC-5: Das Postfach wurde in einem anderen Tab gelöscht, auch während des Verbindungstests → 404 `mailbox_not_found`, die WebApp zeigt die übersetzte Meldung.
- EC-6: Zugangsdaten werden geändert, während ein Import mit den alten läuft → die Änderung geht nicht verloren. Status und Termin darf der laufende Import noch einmal überschreiben, spätestens nach einem Intervall gelten die neuen Daten.
- EC-7: Ein Verbindungstest hängt → andere Anfragen antworten währenddessen normal.
- EC-8: Der Admin schließt den Dialog oder Browser während des Tests → das Postfach ist entweder vollständig oder gar nicht gespeichert.
- EC-9: Der Mailserver ist beim Anlegen vorübergehend nicht erreichbar → das Postfach kann erst später angelegt werden (bewusst, siehe Product Decisions).
- EC-10: Ein gelöschtes Postfach wird neu angelegt → der Import ordnet wiedergefundene Mails nach den Regeln aus PROJ-123 ihren bisherigen Quellen zu.

## Technische Anforderungen
- Python-Dienst nach `docs/stack.md`; ob eigener Container oder Teil eines bestehenden Dienstes, entscheidet die Factory in `design.md`.
- JWT-Prüfung mit dem RS256-Public-Key wie bei `alice-agent` (Signatur und Ablaufzeit).
- Format und Schlüssel der verschlüsselten Passwörter bleiben unverändert. Passwörter liegen im Klartext nur im Arbeitsspeicher vor.
- Der Verbindungstest meldet sich nur an und wieder ab und prüft TLS-Zertifikate genauso wie der Mail-Import, damit beide zum selben Ergebnis kommen.
- Datenbankzugriffe nur mit gebundenen Parametern.
- Keine Schemaänderung.
- Tests mit einem nachgestellten IMAP-Server, nicht mit echten Postfächern.

## Offene Fragen
- Keine

## Product Decisions
- `alice-mail-reader` wird vollständig abgelöst: Nur `alice-mail-api` nutzt ihn noch, zum Verschlüsseln und Testen (2026-12-25)
- Erst testen, dann speichern, beim Anlegen und beim Ändern der Zugangsdaten: So stehen nur funktionierende Zugangsdaten in der Datenbank, und wiederholtes Absenden erzeugt keine Duplikate. Dass bei einem Ausfall des Mailservers nichts angelegt werden kann, ist akzeptiert (2026-12-25)
- Kein Test und kein Statuswechsel, wenn nur Anzeigename, Intervall oder Startdatum geändert werden: Der Status soll zeigen, was der letzte Import oder Test ergab (2026-12-25)
- Verhalten beim Löschen unverändert, nur der Dialogtext wird korrigiert: PROJ-123 regelt das Entfernen im Nachtlauf, und ein versehentliches Löschen lässt sich bis dahin durch Neuanlegen auffangen (2026-12-25)
- Haushaltsmitglieder bekommen nur Anzeigename, Status, Fehlerursache, Mail-Anzahl und letzte Synchronisierung: Die bisherige Maskierung des Hosts war reine Optik (2026-12-25)
- Fehlercodes statt Texte, auch in `last_error` des Mail-Imports: Meldungen folgen der Spracheinstellung, und beide Stellen teilen sich Codes und Übersetzungen (2026-12-25)
- Gleicher Host und Benutzername gelten als Duplikat: Ein zweiter Eintrag desselben Postfachs bringt keinen Nutzen (2026-12-25)
- Neue Zugangsdaten oder ein neues Startdatum lösen den Import sofort aus: Der Admin sieht das Ergebnis, ohne das Intervall abzuwarten (2026-12-25)
- Der Zeitpunkt der letzten Synchronisierung wird angezeigt: PROJ-123 (AK-49) sah das vor, die Tabelle zeigt ihn bisher nicht (2026-12-25)
- Neuer Pfad `/api/mail/mailboxes`, kein Parallelbetrieb: wie bei PROJ-138 und PROJ-139 (2026-12-25)
- Die nginx-Location `/api/webhook/alice/` entfällt schon mit diesem Feature statt mit PROJ-142: Nach PROJ-138 nutzt sie nur noch diese API (2026-12-25)
