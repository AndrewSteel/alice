# Architektur: PROJ-155 PDF-Passwörter (#69)

**Spec:** [spec.md](spec.md) · **Stand:** 2026-12-18

## A) Betroffene Bausteine
```
alice-source-registry (Container, nur intern erreichbar)
+-- neu: Passwortliste (anlegen, ändern, löschen, lesen), Verschlüsselung, Zähler je Eintrag
+-- neu: interne Abfrage "Passwörter für diese Quelle" (für die Stufen) und Meldung "mit Eintrag X entschlüsselt"
+-- neu: automatischer Neuversuch der Quellen mit "PDF ist passwortgeschützt" + Ereignis je Quelle
alice-etl-status (Container, Admin-Schnittstelle der WebApp, /api/etl/)
+-- neu: Routen /etl/pdf-passwords… (prüft Anmeldung und Recht can_manage_dms_folders, reicht an das Register weiter)
alice-text-extraction
+-- PDF-Reader: probiert bei geschützten PDFs die Passwörter durch, meldet den passenden Eintrag
alice-thumbnails
+-- PDF-Vorschaubild: dasselbe Durchprobieren
Frontend
+-- Einstellungen › DMS: neuer Abschnitt "PDF-Passwörter" (Liste, Dialog, Löschen-Warnung)
+-- ETL-Status › Quellen-Detail: Link "Passwort in den Einstellungen hinzufügen"
+-- i18n-Dateien (de/en)
PostgreSQL (Schema alice)
+-- neu: pdf_passwords (Passwort verschlüsselt, Bezeichnung)
+-- neu: source_pdf_passwords (welche Quelle wurde mit welchem Eintrag entschlüsselt)
```

## B) Datenmodell
- **Passwort-Eintrag:** Passwort (nur verschlüsselt gespeichert), Bezeichnung (optional, ≤100 Zeichen), Erstellt/Geändert. Dubletten werden über einen Fingerprint des Passworts (gesalzener Hash mit festem, aus dem Schlüssel abgeleiteten Salz) verhindert: eine Eindeutigkeitsregel in der Datenbank sorgt dafür, dass bei gleichzeitigem Anlegen genau einer gewinnt (EC-6), ohne dass Klartext in der DB steht. Vergleich exakt (Groß-/Kleinschreibung, Leerzeichen).
- **Zuordnung Quelle → Eintrag:** eine Zeile je Quelle, die zuletzt entschlüsselt wurde. Die Anzahl je Eintrag ist die Zahl dieser Zeilen. Wird ein Eintrag gelöscht, verschwinden seine Zuordnungen; abgeleitete Daten (Markdown, Vorschaubild, RAG, Wiki) bleiben unangetastet.
- Beide Tabellen mit RLS wie die übrigen Register-Tabellen; nur der Register-Dienst greift darauf zu.
- Passwörter erscheinen nie in Ereignissen, Logs, Markdown oder Fehlermeldungen.

## C) Abläufe
1. **Pflege:** Browser → nginx `/api/etl/pdf-passwords` → alice-etl-status (JWT prüfen, Recht `can_manage_dms_folders` in der Datenbank nachsehen: 401/403) → Register (intern). Die Liste liefert nie Klartext; ein eigener Aufruf "Passwort anzeigen" liefert den Klartext eines Eintrags.
2. **Neues oder geändertes Passwort:** Das Register speichert und setzt in derselben Transaktion bei allen nicht gelöschten Quellen, deren Stufe Text-Extraktion bzw. Vorschaubild mit genau "PDF ist passwortgeschützt" endgültig fehlgeschlagen ist, diese Stufen auf wartend (Versuche 0) und schreibt je Quelle das Ereignis "Neuversuch nach neuem PDF-Passwort" mit Admin-Name. Nur-Bezeichnung-ändern löst nichts aus.
3. **Verarbeitung:** Findet eine Stufe ein PDF mit Öffnungspasswort, fragt sie beim Register die Passwortliste ab (der bisher passende Eintrag der Quelle steht vorn), probiert der Reihe nach, und meldet bei Erfolg den Eintrag zurück. Das Register merkt ihn sich und schreibt (nur bei der Text-Extraktion, einmal je Lauf) das Ereignis "Mit PDF-Passwort ‚<Bezeichnung>‘ entschlüsselt". Die Datei wird nur im Speicher geöffnet; das Original bleibt unverändert.
4. **Kein Passwort passt / Liste leer:** wie heute endgültiger Fehler "PDF ist passwortgeschützt".
5. **Schlüssel fehlt oder falsch (EC-8):** Das Register meldet das der Stufe als Dienstproblem; die Stufe behandelt es als vorübergehenden Fehler (Warnung im Log ohne Passwort), die Passwortliste zeigt eine verständliche Fehlermeldung. Nach Behebung läuft alles automatisch weiter.
6. **ETL-Status:** Das Quellen-Detail zeigt die Ereignisse bereits; neu ist nur der Link bei der Fehlermeldung, der auf den Abschnitt im Tab DMS springt.

## D) Technische Entscheidungen
- **Register als Eigentümer der Liste**, weil Text-Extraktion und Vorschaubilder keinen Datenbankzugang haben, das Register aber Stufenzustände, Ereignisse und Neuversuch schon kennt; so entsteht kein neuer Container.
- **etl-status als Tür nach außen**, weil dort Anmeldung und Admin-Rechte der Weboberfläche schon gelöst sind; das Register bleibt nur intern erreichbar. Die Rechteprüfung dort nutzt `can_manage_dms_folders` (nicht nur die Rolle).
- **Verschlüsselung** mit authentifizierter symmetrischer Verschlüsselung (Fernet aus dem Paket `cryptography`), Schlüssel aus der Umgebung des Registers. Ein falscher oder fehlender Schlüssel wird beim Entschlüsseln erkannt (EC-8).
- **Durchprobieren im PDF-Reader** über die bestehende PDF-Bibliothek (PyMuPDF `authenticate`); Besitzer- oder Benutzerpasswort genügt (EC-3). Passwörter werden als Text (UTF-8) unverändert verwendet (EC-4).
- **Passwort für das Vorschaubild-Kindprozess** wird über die Job-Datei im privaten Temp-Ordner übergeben, der nach dem Lauf gelöscht wird; nie in Argumenten oder Logs.
- **Neuversuch nur für die zwei Stufen** und nur bei exakt dieser Fehlermeldung (AK-25).

## E) Abhängigkeiten
- Pakete: `cryptography` im Register.
- Neue Umgebungsvariablen (Platzhalter in `.env.example` des Registers): `PDF_PASSWORD_KEY` (Fernet-Schlüssel).

## F) Test- und Deploy-Plan
| AK | Nachweis | Art |
|---|---|---|
| AK-2, AK-3 | 403 ohne Recht, 401 ohne Token an etl-status | Unit (Attrappe) |
| AK-4, AK-5, AK-10, AK-11 | Liste/Anlegen/Ändern, kein Klartext in der Liste | Integration (Test-DB), Unit Frontend-Build |
| AK-6, AK-1, AK-34 | Anzeigen-Knopf, Abschnitt, i18n-Schlüssel | Browser / `tsc` |
| AK-7–9, EC-6 | Validierung, Dubletten, exakte Schreibweise, Parallel-Anlegen | Integration (Test-DB) |
| AK-12 | Rohe DB-Zeile enthält Passwort nicht | Integration |
| AK-13–20, EC-3, EC-4 | geschützte Test-PDFs (vom Test erzeugt, auch Umlaut-Passwort) durch Text-Extraktion und Vorschaubild | Unit/e2e der Dienste |
| AK-21–26 | Neuversuch, Ereignis, nur Bezeichnung ohne Neuversuch, andere Fehler unberührt | Integration (Test-DB) |
| AK-27–29 | Löschen mit Anzahl, abgeleitete Daten bleiben | Integration + Browser |
| AK-30–32 | Ereignistexte, Link | Integration + Browser |
| AK-33 | Logs/Ereignisse/Markdown nach Testlauf durchsucht | Integration |
| EC-8 | falscher Schlüssel → vorübergehender Fehler | Unit |
| AK-35 | Live-Test nach Deploy | nur Produktion |

Nicht ohne Produktivsysteme testbar: die ~100 echten PDFs → Attrappe: selbst erzeugte, verschlüsselte Test-PDFs.

Deploy-Schritte für den Menschen:
1. Neue Variable `PDF_PASSWORD_KEY` in der `.env` des Registers (Schlüssel einmal erzeugen und sichern).
2. Migration `sql/migrations/…PROJ-155…sql` auf die Datenbank anwenden.
3. `./scripts/sync-compose.sh`, Container neu bauen: `alice-source-registry`, `alice-etl-status`, `alice-text-extraction`, `alice-thumbnails`.
4. Frontend: `./scripts/deploy-frontend.sh`.
5. Live-Test AK-35.

## Decision Log
| Entscheidung | Alternative | Abwägung |
|---|---|---|
| Liste im Register | eigener neuer Dienst | kein neuer Container, Ereignisse/Neuversuch liegen schon dort |
| Zugriff über etl-status | n8n-Workflow wie Ordner-API | n8n entfällt in Phase 4; Python-Dienst mit Rechteprüfung ist testbar |
| Fernet-Verschlüsselung, Schlüssel aus Env | pgcrypto mit Schlüssel in SQL | Schlüssel würde in SQL/Logs der Datenbank auftauchen |
| Fingerprint für Dubletten | Klartextvergleich nach Entschlüsseln | Eindeutigkeit in der DB auch bei Parallelität |

## Umsetzungsnotizen (Stand Bau)
- Gebaut wie geplant. Abweichung: Das Register legt die Tabellen `alice.pdf_passwords` und `alice.source_pdf_passwords` an (Migration `sql/migrations/2026-12-18_PROJ-155_pdf_passwords.sql`, auch in `sql/init-schema.sql`, Abschnitt 27).
- etl-status bekommt die Methoden PUT/DELETE; deshalb erlaubt der nginx-Block `/api/etl/` jetzt zusätzlich PUT und DELETE.
- Vorschaubild: Der Kindprozess bekommt die Passwörter nur im zweiten Durchlauf (erst ohne, dann mit Liste) über die Job-Datei im privaten Temp-Ordner und meldet den passenden Eintrag über eine Datei neben dem Ergebnis zurück.
- Schlüssel-Problem (EC-8): Register antwortet 503 mit `pdf_key_unavailable`; Text-Extraktion und Vorschaubild melden einen vorübergehenden Fehler "PDF ist passwortgeschützt" (Backoff), die Liste zeigt eine Warnung.
- Das Ereignis "Mit PDF-Passwort … entschlüsselt" schreibt das Register nur für die Stufe Text-Extraktion (ein Ereignis je Lauf).

## Deployment (2026-12-18)
- Deploy auf `dev` nach Merge von PR #70. Die Migration schlug zuerst fehl, weil `BEGIN` ohne Semikolon stand (psql las `BEGIN … CREATE TABLE` als ein Statement). Behoben in `fix(PROJ-155)`; danach lief die Migration sauber. Die Factory-Tests laden `sql/init-schema.sql` und prüfen die Migrationsdatei nicht.
- `PDF_PASSWORD_KEY` ist im Register gesetzt. `alice-source-registry`, `alice-etl-status`, `alice-text-extraction` und `alice-thumbnails` sind neu gebaut und gesund. nginx ist neu geladen (`alice.conf`: PUT/DELETE für `/api/etl/`), das Frontend ist deployt.
- **AK-35 bestanden:** Vor dem Deploy standen 103 Quellen in Text-Extraktion und Vorschaubild mit „PDF ist passwortgeschützt“ auf `failed_permanent`. Der Admin hat 3 Passwörter angelegt; danach wurden 99 Quellen entschlüsselt und sind in beiden Stufen `done`. 4 Quellen bleiben gesperrt, weil für sie noch kein Passwort vorliegt. Die Stichprobe hat der Admin abgenommen.
- Noch offen: das `.pptx`-Vorschaubild nach dem Image-Neubau von `alice-thumbnails` (leere Folien mit LibreOffice 26.8.3.1, siehe PR #70). Bisher nicht an einer echten Datei geprüft.
  - Stand 2026-12-18 (ETL-Status, Bilder): nichts wartend, kein Prozess aktiv; 62.511 erledigt, 0 fehlgeschlagen, 65 endgültig fehlgeschlagen, 2.739 übersprungen. Unter den endgültig fehlgeschlagenen und übersprungenen ist keine `.pptx`-Datei. Die `.pptx`-Dateien im Bestand wurden also vor dem Image-Neubau verarbeitet. Das sagt nichts über das aktuelle Image, zumal leere Folien kein Fehler sind, sondern als `done` durchlaufen.
  - Prüfung zurückgestellt: braucht eine neu eingespielte Test-`.pptx`. Vorschaubild danach auf sichtbaren Folieninhalt prüfen.
