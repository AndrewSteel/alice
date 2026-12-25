# PROJ-140: Design – Postfach-API als Service

## Überblick
Ein neuer Python-Dienst `alice-mailbox-api` (FastAPI, Port 8027) in `docker/compose/etl/alice-mailbox-api/` (konfiguriert den Mail-Import; von der Factory zuerst in `tools/` gelegt, am 2026-12-25 vor dem Merge verschoben) ersetzt den n8n-Workflow `alice-mail-api` und den Container `alice-mail-reader` (der nur noch zum Verschlüsseln und Testen gebraucht wurde).

**Entscheidung: eigener Container.** `alice-mail-import` ist ein ETL-Dienst ohne Auth und ohne nginx-Route (bewusst intern); die Postfach-API ist ein WebApp-Dienst mit JWT. Beides zu mischen vergrößert die Angriffsfläche des Imports. Ein Container wie `alice-session-api` (Komponente `tools/`, Eintrag im Makefile, startet mit `make up`, kein n8n).

## Endpunkte (nginx: `/api/mail/mailboxes` → `/mailboxes`)
| Methode | Verhalten |
|---|---|
| GET | `admin`: alle 14 Felder; `haushalt`: `id`, `display_name`, `status`, `last_error`, `mails_indexed`, `last_synced_at`; `guest`: 403. Neueste zuerst. `last_error`, das kein Code ist, wird für `haushalt` zu `imap_error` |
| POST | nur `admin`. Prüfen → Duplikat? → Verbindungstest → speichern (Status `active`, Besitzer = Aufrufer, sofort fällig). 201 |
| PUT | nur `admin`. Nur tatsächlich geänderte Felder zählen (die WebApp schickt alle). Test nur bei geändertem Host/Port/Benutzer/SSL oder neuem Passwort; dann Status `active`, `last_error` leer, sofort fällig. Startdatum geändert → sofort fällig. Sonst bleiben Status und Termin |
| DELETE `?id=` | nur `admin`; löscht nur die Zeile in `alice.imap_mailboxes`, 204 |
| GET `/health` | 200, wenn die Datenbank erreichbar ist |

Fehler immer `{"error": "<code>"}`. Prüfreihenfolge: 401 → 403 → `invalid_id` → `no_fields` → Feldprüfung (400) → 404 → 409 → Schlüssel (503) → Verbindungstest (422) → speichern.

## Entscheidungen
- **Rolle** kommt aus dem signierten JWT (`role`), die Nutzer-ID aus `user_id`/`sub`. Signatur und Ablaufzeit werden geprüft (RS256, wie die anderen Dienste); es gibt keine Datenbankabfrage für die Rolle.
- **Verbindungstest** (`imapcheck.py`): `imaplib`, nur Anmelden und Abmelden, TLS mit `ssl.create_default_context()` wie der Import. Läuft in einem Thread (`asyncio.to_thread`), damit andere Anfragen weiterlaufen (EC-7); Gesamtfrist 13 s (< 15 s, AK-8), Socket-Timeout 10 s. Während des Tests wird keine Datenbankverbindung gehalten.
- **Fehlercodes:** `login_rejected`, `server_not_found`, `server_unreachable`, `connection_timeout`, `tls_failed`, `connection_lost`, `password_unreadable`, `imap_error`. `alice-mail-import` (`app/imap.py`) nutzt dieselben Codes: `ImapError.__str__` ist der Code (landet in `last_error`), die technische Einzelheit steht in `ImapError.detail` und nur im Log.
- **Passwort:** gleiches Format wie `alice-mail-import` (AES-256-CBC, Schlüssel = SHA-256 von `MAIL_ENC_KEY`, `<iv hex>:<cipher hex>`). Kein Klartext in Logs oder Antworten; die Spalte `password_enc` wird nie selektiert, außer intern beim Ändern ohne neues Passwort.
- **Duplikate / Gleichzeitigkeit (EC-4):** keine Schemaänderung, daher kein Unique-Index. Die Prüfung (Host + Benutzername, ohne Groß-/Kleinschreibung und Leerzeichen) wiederholt sich in der Schreib-Transaktion unter `pg_advisory_xact_lock`; zwei gleichzeitige Anlegen ergeben genau ein Postfach.
- **Löschen während des Tests (EC-5):** das Speichern sperrt die Zeile (`FOR UPDATE`); fehlt sie, kommt 404.
- **EC-6:** das Ändern schreibt nur die geänderten Spalten (und Status/Termin bei Zugangsdaten); der Import schreibt nur Status-Spalten, keine Passwörter.
- **Passwörter mit Nicht-ASCII-Zeichen:** werden korrekt verschlüsselt (AK-25), aber `imaplib` kann sie beim Anmelden nicht senden (ASCII). Das gilt unverändert für den Import; der Test liefert dann `imap_error`. Nicht Teil dieses Features.

## nginx und Frontend
Neue Location `= /api/mail/mailboxes` (GET, POST, PUT, DELETE, OPTIONS, CORS wie die anderen); `/api/webhook/alice/` entfällt. Frontend: `mailApi.ts` ohne Anzeigetexte (wirft `MailApiError` mit Code), die Komponenten übersetzen über `settings.mail.errors.*`. Dialoge bleiben bei Fehlern mit allen Eingaben offen; Knopf zeigt „Verbindung wird geprüft…“. Haushalt sieht keine Spalten Host/Besitzer/Aktionen; neue Spalte „Letzte Synchronisierung“. `getAllUsers` und die n8n-Antwortformat-Helfer sind entfernt. Löschen-Dialog nach PROJ-123 korrigiert.

## Abweichungen von der Spec
Zusätzliche Fehlercodes, die die Spec nicht nennt: `invalid_request` (kein gültiges JSON-Objekt, `ssl_enabled` kein Boolean), `not_found`, `method_not_allowed`, `unauthorized`, `auth_unavailable`.

## Umsetzungsnotizen
- Tests: Unit (Auth, Rollen, Validierung, Fehlerformat), Verbindungstest gegen eine nachgestellte IMAP-Gegenstelle (`tests/fakeimap.py`), Integration gegen Wegwerf-Postgres, Container-Rauchtest. `alice-mail-import`: `tests/test_error_codes.py`, bestehende Tests auf Codes angepasst.
- Workflow-JSON `alice-mail-api` und Code von `alice-mail-reader` bleiben im Repo (PROJ-142).

## Deployment
Deployt am 2026-12-25 (PR #110). `alice-mailbox-api` und `alice-mail-import` neu gebaut, `alice-mail-reader` gestoppt, nginx und Frontend aktualisiert. Der n8n-Workflow `alice-mail-api` ist deaktiviert (JSON bleibt bis PROJ-142). Der Pfad `tools/alice-mailbox-api` in den Deploy-Schritten des PR ist veraltet, richtig ist `etl/alice-mailbox-api`.

- AK-39 (Postfächer mit Status in den Einstellungen, Import läuft mit den vorhandenen Passwörtern weiter): bestanden (Test durch den Nutzer); das gespeicherte Passwort ist mit `MAIL_ENC_KEY` lesbar, erster Abruf nach dem Neubau um 16:48 UTC ohne Fehler.
- AK-40 (falsches Passwort abgewiesen, Anzeigename ohne Verbindungstest geändert): bestanden (Test durch den Nutzer); im Dienst-Log PUT 200 und dreimal PUT 422, bei 422 wird nichts gespeichert. Der Abruf nach den Fehlversuchen lief um 17:03 UTC ohne Fehler (Status `active`, `last_error` leer).
- AK-41 (Aufrufe nur über `/api/mail/mailboxes`, Haushalt ohne Host und Benutzername): bestanden; Aufrufe im nginx-Log geprüft, Felder durch Aufruf der Listenfunktion im Container mit der Rolle `haushalt` (nicht über eine Anmeldung im Browser). `guest` erhält 403.
