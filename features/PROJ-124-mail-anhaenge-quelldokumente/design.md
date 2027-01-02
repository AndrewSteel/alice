# Architektur: PROJ-124 Mail-Anhänge als Quelldokumente (#19)

**Spec:** [spec.md](spec.md) · **Stand:** 2026-11-27

## A) Betroffene Bausteine
```
alice-mail-import (PROJ-123, Erweiterung, Port 8019, keine nginx-Route)
+-- NEU Schleife „Anhänge“: Mails mit erledigtem extract → Anhänge registrieren, Verweise in der Mail
|   nachtragen, Links bei Umbenennungen nachführen, nicht verarbeitete Endungen zählen
+-- Stufe extract (Mail-Markdown): baut bekannte Anhangs-ids und -Links gleich mit ein (Neuaufbau verliert nichts)
+-- Abgleich-Schnittstelle: neue Ebene 7 „Mail ↔ Anhangs-Quellen“ (prüfen + nachholen)
+-- GET /attachments/runs: gespeicherte Zusammenfassungen der nicht verarbeiteten Anhänge (für PROJ-122)

alice-file-detection (PROJ-116, Erweiterung)
+-- NEU GET /extensions: die wirksame Erkennungsliste (Endung → Art), einzige Stelle, an der sie gepflegt wird

alice-source-registry (PROJ-115, Erweiterung)
+-- `parents` zählt wie `locations` als Register-Feld: ein neuer Elternteil setzt keine Stufe zurück
+-- Dokument schreiben mit `keep_stages` (diese Stufen bleiben, wie sie sind) und eigenem Commit-Text `label`

alice-document-classify (PROJ-118, Änderung)
+-- Quelle mit `parents`: Betreff, Absender, Datum der ältesten Mail als Hinweis im Prompt

alice-etl-rebuild (PROJ-120, Erweiterung)
+-- Ebene 7 aus der Antwort des Mail-Imports übernehmen, Reparatur „Anhänge nachholen“ über den Mail-Import

PostgreSQL (Schema alice):
+-- NEU mail_attachment_mails   je Mail: Stand der Anhangs-Registrierung und der Verweise in der Mail
+-- NEU mail_attachments        je Anhang einer Mail: Endung, Größe, Hash, Ergebnis, Anhangs-Quelle, verlinkter Pfad
+-- NEU mail_attachment_runs    Zusammenfassungen „nicht verarbeitete Anhänge“ je Lauf (mind. 30 Tage)
```
Unverändert: `alice-mail-api`, `alice-mail-tools`, `alice-mail-reader`, Postfach-Verwaltung, Frontend (die ETL-Status-Ansicht zeigt Abgleich-Ebenen dynamisch an), `alice-text-extraction` (holt Anhangs-Dokumente wie jedes Dokument), nginx.

## B) Datenmodell

**Anhangs-Quelle** (Register, PROJ-115): eine ganz normale Quelle der Art aus der Erkennungsliste, Hash `sha256:…` wie bei PROJ-116, Fundort = absoluter Pfad der Archivdatei (`/mnt/nas/ai/mail/<Postfach>/<JJJJ>/<MM>/<Mail-id>.attachments/<Dateiname>`), `parents` = Mail-ids, Titel = Dateiname, Erfassungszeit = Mail-Datum der ersten Mail (daraus `documents/<JJJJ>/<MM>/…`). Keine neue Art, keine neue Markdown-Form.

**Stand je Mail** (`mail_attachment_mails`): wann die Anhänge zuletzt vollständig registriert wurden (verglichen mit dem Zeitpunkt, an dem `extract` der Mail fertig wurde: ist `extract` neuer, z. B. nach einem Neuaufbau, wird die Mail erneut bearbeitet), nächster Versuch nach einer Pause (Archiv nicht lesbar), Stand der Verweise in der Mail (erledigt / offen mit Fehler, Anzahl Versuche, nächster Versuch nach Backoff) und der Pfad der Mail-Markdown, gegen den die Links berechnet wurden.

**Je Anhang** (`mail_attachments`): Position in `attachments`, Dateiname, relativer Archivpfad, Endung, Größe und Änderungszeit der Datei, Hash (einmal berechnet, das Archiv ändert sich nie), Ergebnis (`registered` / `unsupported` / `empty`), id der Anhangs-Quelle und der Pfad der Anhangs-Markdown, auf den der Link in der Mail zeigt. Daraus entstehen ohne erneutes Hashen: Rückverweise, Nachführen der Links, Zählung, Abgleich.

**Zusammenfassung** (`mail_attachment_runs`): je Lauf (Takt mit bearbeiteten Mails, Abgleich) Art, Start, Ende und nicht verarbeitete Anhänge: gesamt, je Endung, je Postfach (je Endung), davon leer. Aufbewahrung `MAIL_ATTACHMENT_SUMMARY_RETENTION_DAYS` (Standard 90, mindestens 30).

**Mail-Markdown** (Änderung an PROJ-123): `attachments[].id` bei registrierten Anhängen; im Abschnitt „Anhänge“ hinter dem Archiv-Link zusätzlich `→ [Markdown](<relativer Pfad>)`. Nicht registrierte Anhänge bleiben ohne `id` und mit nur dem Archiv-Link.

Alle neuen Tabellen mit Row Level Security und offenen Policies wie die übrigen Dienst-Tabellen (nur der Dienst-Datenbanknutzer, kein Endnutzer-Zugriff). Sichtbarkeit der Quellen wie bisher nach PROJ-121.

## C) Abläufe

1. **Schleife „Anhänge“** (alle `MAIL_ATTACHMENT_POLL_SECONDS`, Standard 30 s, also deutlich unter den 5 Minuten aus AK-9):
   1. Nur eine Instanz arbeitet gleichzeitig (Advisory-Lock in PostgreSQL); eine zweite überspringt den Takt (AK-8). Die Hash-Eindeutigkeit des Registers verhindert Duplikate zusätzlich.
   2. Erkennungsliste von `alice-file-detection` holen (zwischengespeichert, alle paar Minuten neu). Nicht erreichbar und noch keine Liste bekannt, Register oder Archiv nicht erreichbar → Pause mit Warnung, nichts geändert (AK-39, AK-40).
   3. Fällige Mails wählen: `extract` = `done`, Archiv-Eintrag mit Anhängen, noch nicht bzw. vor dem letzten `extract` bearbeitet, keine Pause aktiv; die zuletzt fertig gewordenen zuerst. Neue Mails stehen damit immer vor dem Bestand (AK-36), der Bestand läuft in Paketen von `MAIL_ATTACHMENT_BATCH_SIZE` Mails (AK-35). `deleted`-Mails gehören dazu (AK-31).
   4. Je Mail zuerst alle Anhänge prüfen: Endung (klein geschrieben) in der Liste? Größe 0? Datei lesbar? Hash berechnen bzw. aus `mail_attachments` übernehmen. Ist eine Datei nicht lesbar, bleibt die ganze Mail unverändert und wird nach einer Pause erneut versucht (kein Fehlversuch, AK-39); die übrigen Mails laufen weiter.
   5. Je erkanntem, nicht leerem Anhang `POST /sources` mit Art, Hash, Titel, Fundort, Erfassungszeit der Mail, `parents` = Mail, `detect` erledigt. Neuer Hash → neue Quelle; bekannter Hash → zusätzlicher Fundort + Elternteil an der bestehenden Quelle, erledigte Stufen bleiben (AK-14–16; Ausnahme `database` wegen des neuen Fundorts, siehe Implementierungsnotizen). Gleicher Inhalt zweimal in einer Mail → beim zweiten Mal nur zweiter Fundort. Bei mehr als `MAIL_BATCH_THRESHOLD` Mails im Takt als Sammel-Commit (höchstens 500 Dateien, Grenze des Registers), am Ende des Pakets wird der Sammel-Commit abgeschlossen.
   6. Verweise in der Mail: Mail-Markdown lesen, `attachments[].id` setzen (Zuordnung über den Archivpfad), Abschnitt „Anhänge“ mit Links neu bauen, über das Register schreiben mit eigenem Commit (`attachments: <id> <Betreff>`, Autor Pipeline) und `keep_stages = classify`: `classify` der Mail bleibt `done` (AK-22). Steht der Inhaltsteil in `manual`, lässt das Register ihn stehen, nur das Frontmatter wird ergänzt (AK-21). Ist `attachments` selbst in `manual` oder die Markdown gesperrt/nicht schreibbar → Registrierung bleibt, Nachtragen mit Backoff (1 min … 12 h) erneut, Ereignis an der Mail im Register.
   7. Ohne Änderung (alles schon da) wird nichts geschrieben und nichts committet (AK-7).
   8. **Links nachführen** (jeder Takt): Hat sich der Pfad einer Anhangs-Markdown (Titeländerung, AK-20) oder der Mail-Markdown (z. B. nach `deleted/`) seit dem letzten Schreiben geändert, wird der Abschnitt „Anhänge“ neu geschrieben. Die `id` bleibt.
   9. Nicht verarbeitete Anhänge des Takts nach Endung/Postfach zählen und als Zusammenfassung speichern (nur wenn der Takt Mails bearbeitet hat), ältere über der Aufbewahrung löschen. Informativ: kein Fehler, keine Healthcheck-Warnung (AK-34).
2. **Stufe extract der Mail** (bestehend): baut die Markdown wie bisher und übernimmt zusätzlich die bekannten Anhangs-ids und Links aus `mail_attachments`. Ein Neuaufbau ab `extract` (PROJ-120) verliert die Verweise also nicht; danach bearbeitet die Schleife die Mail erneut (Hash-Dedup: keine Duplikate, gleiche ids, AK-37).
3. **classify mit Mail-Kontext** (alice-document-classify): Hat die Quelle `parents`, liest der Dienst über das Register die Mail-Markdowns, nimmt die mit dem ältesten Mail-Datum und gibt Betreff, Absender und Datum als markierten Hinweis an Klassifizierung und Feld-Extraktion (der Dokumenttext bleibt maßgeblich, kein Mailtext, AK-24/25). Nicht lesbar → ohne Hinweis, kein Fehler (AK-26). Ohne `parents` ist der Prompt unverändert (AK-27).
4. **Löschen:** PROJ-124 setzt nie `deleted` und entfernt keine Fundorte. Wird die Mail `deleted`, bleibt der Archivpfad Fundort der Anhangs-Quelle (AK-30). Der Nachtlauf von PROJ-116 entfernt nur Fundorte, die er selbst in überwachten Ordnern gefunden hat, nie Archivpfade (AK-33). Fehlt eine Archivdatei, meldet das der Abgleich (Ebenen 6 und 7) als Lücke (AK-32).
5. **Abgleich (PROJ-120), Ebene 7:** `alice-etl-rebuild` bekommt sie mit der bestehenden Abfrage `POST /reconcile/check` des Mail-Imports. Geprüft wird je Anhang mit erkannter Endung: Quelle vorhanden, `parents` enthält die Mail, Archivpfad ist Fundort, `id` in der Mail-Markdown (über `mail_attachments`). Lücken: `attachment_unregistered` (Reparatur `attachment_register`: die Mail sofort wie im Takt bearbeiten, zählt zur Reparaturgrenze), `attachment_file_missing` (nur gemeldet), `attachment_changed` (Datei hat andere Größe/Änderungszeit und anderen Hash als registriert, EC-4: nur gemeldet, nicht übernommen). Der Abgleich speichert ebenfalls eine Zusammenfassung der nicht verarbeiteten Anhänge (über alle Mails).

**Fehlerverhalten:** Register/Repo, Archiv oder Datei-Erkennung nicht erreichbar → Takt pausiert ohne Änderung, holt danach alles nach. Abbruch mitten in einer Mail → im Register ist jede Registrierung für sich vollständig (PROJ-115), die Mail gilt erst nach allen Schritten als bearbeitet und wird beim Neustart wiederholt; Hash-Dedup verhindert doppelte Quellen (AK-41). Logs nennen nur Mail-id, Quell-id, Dateiname-Endung und Zähler, nie Mailtexte oder Passwörter (AK-42).

## D) Technische Entscheidungen
- **Erweiterung von `alice-mail-import` statt neuer Dienst**, weil dort Archiv, Archiv-Einträge, Mail-Markdown und Abgleich-Ebenen 5/6 schon liegen; kein weiterer Container, kein zweiter Zugriff aufs Archiv.
- **Erkennungsliste über `GET /extensions` von `alice-file-detection`**, weil sie dort (Standard + `DETECT_EXT_*`) gepflegt wird; eine Kopie würde auseinanderlaufen (AK-4).
- **Auslöser per Abfrage in PostgreSQL** („`extract` fertig nach letzter Bearbeitung“), nicht per Aufruf aus der extract-Stufe: deckt neue Mails, Bestand, Neustart und Neuaufbau mit einer Regel ab und braucht keine Queue.
- **Hash je Anhang gespeichert**: Archivdateien ändern sich nie (PROJ-123); wiederholte Läufe, Links und Abgleich müssen große Anhänge nicht erneut lesen. Abweichungen erkennt der Abgleich an Größe/Änderungszeit.
- **`parents` setzt keine Stufen zurück** (Register): Ein neuer Elternteil ändert nichts am Inhalt; sonst liefen `database`/`rag`/`wiki` einer DMS-Quelle neu (AK-14 verlangt „erledigte Stufen bleiben done“).
- **`keep_stages` beim Schreiben der Mail-Markdown**: `classify` der Mail hängt am Inhaltsteil; die Links ändern ihn, die Bedeutung der Mail aber nicht (AK-22).
- **Links über gespeicherte Pfade nachführen** statt Register-Hook: Der Mail-Import erkennt Umbenennungen per Vergleich mit `alice.sources.path`; das Register bleibt frei von Mail-Wissen.
- **Mail-Kontext in Klassifizierung und Feld-Extraktion** (beide gehören zur Stufe `classify`), damit auch der Titel von `scan0001.pdf` profitiert.
- **Ebene 7 im bestehenden Prüf-Aufruf des Mail-Imports**: eine Abfrage, ein Dienst kennt Archiv und Anhänge; Ebenen 1–9 sind in den Ergebnistabellen erlaubt.

## E) Abhängigkeiten
- Pakete: keine neuen.
- Neue Umgebungsvariablen `alice-mail-import` (Platzhalter in `.env.example`, alle mit Standardwert): `DETECTION_URL` (Standard `http://alice-file-detection:8013`), `MAIL_ATTACHMENTS_DISABLED`, `MAIL_ATTACHMENT_POLL_SECONDS` (30), `MAIL_ATTACHMENT_BATCH_SIZE` (50), `MAIL_ATTACHMENT_SUMMARY_RETENTION_DAYS` (90).

## F) Test- und Deploy-Plan
| AK | Nachweis | Art |
|---|---|---|
| AK-1–3, AK-5, AK-6, AK-10–13, AK-29 | Testmails (PDFs, JPG/PNG, mp3/mp4, cid-Bilder, zip/ics/eml, 0 Byte) über Fake-IMAP importieren, extract, Schleife „Anhänge“; Register, Pfade, Stufen, Fundorte prüfen | Integration (Test-DB, Temp-Repo, Temp-Archiv) |
| AK-4 | Erkennungsliste der Attrappe um eine Endung erweitert → Anhang wird Quelle | Integration |
| AK-7, AK-8, AK-41 | zweiter Lauf ohne Änderung (Commits zählen), zwei Schleifen parallel, Abbruch zwischen Registrierung und Verweis | Integration |
| AK-9, AK-36 | neue Mail während Bestandslauf → nach einem Takt registriert | Integration |
| AK-14–17 | DMS-Quelle mit gleichem Hash (Register direkt), zwei Mails, zwei Dateinamen; Datei-Erkennung danach mit gleicher Datei | Integration |
| AK-18–22 | `attachments[].id`, Links (relativer Pfad existiert), Titeländerung → Link nachgeführt, `manual: [content]`, classify bleibt `done`, Commit-Autor | Integration |
| AK-23, AK-28 | bleibt bei PROJ-117 unverändert: Anhangs-Quelle `document` wird von `extract` geholt wie jede andere | Integration (Claim im Register) |
| AK-24–27 | Klassifizierung mit LLM-Attrappe: Prompt mit/ohne Mail-Kontext, älteste Mail, Mail-Markdown nicht lesbar | Unit + Integration |
| AK-30–33 | Mail `deleted` (Fundort entfernen) → Anhang aktiv; deleted-Mail → registriert; Archivdatei fehlt → Ebene 7 meldet; Datei-Erkennung nach Löschen der DMS-Kopie | Integration |
| AK-34 | Lauf mit 3 zip, 2 ics, 1 eml → Zusammenfassung, Health ohne Warnung | Integration |
| AK-35 | 60 Mails Bestand, Paketgröße 20, Abbruch nach erstem Paket → Fortsetzung, Sammel-Commits | Integration |
| AK-37, AK-38 | Neuaufbau-Freigabe `extract` für Mails → ids unverändert; Ebene 7 meldet und repariert, Ebene 7 in `alice-etl-rebuild` | Integration |
| AK-39, AK-40 | Archiv weg, Register nicht erreichbar → nichts geändert, danach weiter | Integration |
| AK-42–44 | Log-Prüfung, keine nginx-Route, Deploy-Schritte | Test + Prüfung |
| AK-45/46 | Live nach Deploy | Mensch |

Nicht ohne Produktivsysteme testbar: NAS-Archiv, echte Postfächer, LLM → Temp-Ordner, Fake-IMAP, Gateway-Attrappe. AK-45/46 prüft der Mensch.

Deploy-Schritte für den Menschen:
1. Migration `sql/migrations/2026-11-27_PROJ-124_mail_attachments.sql`.
2. `./scripts/sync-compose.sh`, `make rebuild s=automations/alice-source-registry`, `make rebuild s=automations/alice-file-detection`, `make rebuild s=automations/alice-mail-import`, `make rebuild s=automations/alice-document-classify`, `make rebuild s=automations/alice-etl-rebuild`.
3. Keine neuen Pflicht-Variablen; die `.env` von `alice-mail-import` bleibt gültig.

## Decision Log
| Entscheidung | Alternative | Abwägung |
|---|---|---|
| Erweiterung `alice-mail-import` | neuer Dienst `alice-mail-attachments` | Archiv-Wissen an einer Stelle, ein Container weniger |
| `GET /extensions` der Datei-Erkennung | Liste kopieren bzw. in die Datenbank | nur eine Pflegestelle (Spec); Datenbank-Liste hätte PROJ-116 stärker geändert |
| Abfrage „extract fertig nach letzter Bearbeitung“ | Aufruf direkt aus extract | gleiche Regel für Bestand, Neuaufbau, Neustart, Pausen |
| `parents` als Register-Feld ohne Stufen-Reset | wie bisher alles zurücksetzen | AK-14 verlangt unveränderte Stufen; Inhalt ändert sich nicht |
| `keep_stages` beim Schreiben | Mail-Markdown mit Stufenname `classify` schreiben | sauberer: Commit-Text und Stufe stimmen, keine Täuschung des Registers |
| Links per Pfadvergleich nachführen | Register benachrichtigt bei Umbenennung | Register bleibt generisch; Verzögerung höchstens ein Takt |
| Ebene 7 im bestehenden Prüf-Aufruf | eigener Endpunkt | weniger Aufrufe, gleiche Fehlerbehandlung wie 5/6 |

## Umsetzung (Bau, 2026-11-27)
- Gebaut wie oben. Neue Schleife `docker/compose/automations/alice-mail-import/app/attachments.py` (Anhänge registrieren, Verweise schreiben, Links nachführen, Zusammenfassungen, Ebene 7), Schema Abschnitt 21 in `sql/init-schema.sql` + Migration `sql/migrations/2026-11-27_PROJ-124_mail_attachments.sql`.
- `alice-mail-import`: neue Endpunkte `GET /attachments/runs`; `POST /reconcile/check` liefert zusätzlich `attachments` (Ebene 7), `POST /reconcile/repair` kennt den Typ `attachment_register`. Die Stufe extract übernimmt bekannte Anhangs-ids und Links in die neu gebaute Mail-Markdown. Health: Pause der Anhangs-Registrierung als Warnung, die Zählung nicht verarbeiteter Anhänge nie.
- Registrierung der Anhänge einer Mail als Sammel-Commit, wenn ein Takt mehr als `MAIL_BATCH_THRESHOLD` (20) Mails bearbeitet; danach wird der Sammel-Commit des Registers sofort abgeschlossen (`POST /maintenance/flush`). Einzelne neue Mails: ein Commit je neuer Quelle und ein Commit `attachments: <id> <Betreff>` für die Mail.
- Wird die Erkennungsliste um eine Endung erweitert, nimmt die Schleife auch bereits bearbeitete Mails mit Anhängen dieser Endung erneut auf (AK-4 gilt damit auch für den Bestand).
- Eine nicht lesbare Anhangsdatei pausiert die ganze Mail für `MAIL_ATTACHMENT_PAUSE_SECONDS` (900 s), damit nie nur ein Teil ihrer Anhänge registriert ist; fehlt die Datei dauerhaft, meldet der Abgleich die Lücke.
- Leere Anhänge werden in der Zusammenfassung unter ihrer Endung gezählt und zusätzlich als `empty` ausgewiesen.
- Die Links stehen hinter dem Archiv-Link als `→ [Markdown](<relativer Pfad>)`.
- `alice-source-registry`: `parents` gehört jetzt zu den Register-Feldern ohne Stufen-Reset (wie `locations`); `database` läuft für eine DMS-Quelle wegen des neuen Archiv-Fundorts trotzdem neu (die Fundorte stehen in der Datenbank, PROJ-119), alle übrigen Stufen bleiben `done`.
- Bewusste Ausnahme zu AK-14 (vom Menschen im Issue #19 am 2026-11-27 entschieden, Option a): AK-14 verlangt, dass die erledigten Stufen der DMS-Quelle `done` bleiben. Die Stufe `database` geht durch den neuen Archiv-Fundort nach der PROJ-119-Regel auf `pending` und läuft kurz neu, damit die Fundorte in der Dokument-Tabelle aktuell bleiben (kein LLM, kein OCR). `extract`, `classify`, `rag` und `wiki` bleiben `done`.
- Nachbesserung nach Abnahme Runde 1 (EC-4/AK-37): Ist für eine Anhangsposition mit gleichem Archivpfad schon ein Hash gespeichert und liefert die Datei jetzt einen anderen Hash (Datei im Archiv ersetzt), wird nichts registriert. Die bisherige Quelle, ihre `id` in der Mail und der gespeicherte Dateistand bleiben; Ebene 7 meldet weiter `attachment_changed`. Vorher wurde die geänderte Datei bei einem Neuaufbau ab `extract` still als neue Quelle übernommen.
- Ebene 7: Ist `attachments` der Mail von Hand geschützt (`manual`), wird `attachment_reference_missing` nur gemeldet (keine Reparatur, die ohnehin scheitern würde).

## Deployment

**Datum:** 2026-11-27, von `dev` (Phase 4, Merge PR #20). Kein Staging. Abschluss der Live-Tests am 2026-11-29.

**Schritte:**
1. Migration `sql/migrations/2026-11-27_PROJ-124_mail_attachments.sql` (durch den Nutzer).
2. Keine neuen Variablen; die optionalen `MAIL_ATTACHMENT_*` laufen mit Standardwerten.
3. `./scripts/sync-compose.sh`, dann `make rebuild` + `health` für `alice-source-registry`, `alice-file-detection`, `alice-document-classify`, `alice-etl-rebuild` und zuletzt `alice-mail-import`; alle `healthy`.
4. Nicht angefasst: `alice-mail-api`, `alice-mail-tools`, `alice-mail-reader`, nginx, Frontend.

**Bestandslauf:** abgeschlossen. `/status` → `attachments`: 2.261 Mails, 3.740 Anhänge registriert, 2.723 neue Quellen (der Rest per Hash-Dedup als Fundort an bestehende Quellen), 267 nicht verarbeitete Anhänge (nur gezählt), 4.097 Links geschrieben, 0 Link-Fehler, 0 pausierte Mails.

**Live-Tests:**
- AK-45 ✅ Testmail mit PDF-Rechnung: Anhang als Quelle mit `parents` im Repo, extrahiert und klassifiziert, die Mail verlinkt die Anhangs-Markdown.
- AK-46 ✅ Abgleich auf Abruf (Ergebnis 6, 2026-11-29, `complete`, Schutz nicht ausgelöst): Ebene 7 „Mail ↔ Anhangs-Quellen“ ohne Lücken, Ebenen 2–6 ebenso. Die Nachtläufe vom 2026-11-28 und 2026-11-29 hatten ebenfalls 0 Lücken in Ebene 7. Chat und Sprache: keine Beeinträchtigung gemeldet.

**Beobachtungen:**
- `extract` auf `failed_permanent` wie in der Spec vorgesehen: einige passwortgeschützte PDF-Anhänge („PDF ist passwortgeschützt.“).
- Zwei Mails aus 08/2014 „Mail nicht zerlegbar“ (PROJ-123, AK-42): bereits beim Absender kaputt (abgeschnittene bzw. fehlende Multipart-Boundary). Rohmail liegt unverändert im Archiv, korrektes Verhalten.
- Die archivierten `.eml` sind für einen Standard-Parser lesbar (7.559 geprüft). Mails mit Anhängen enthalten statt der Binärdaten Verweise `message/external-body; access-type=local-file` (RFC 2017). Thunderbird löst diese Verweise nicht auf und zeigt den Anhang nicht an; die Datei liegt unter `<id>.attachments/`.
- Ebene 1 meldete im Abgleich 6 (nicht im Nachtlauf davor) 593 `file_missing` unter `/mnt/nas/pictures/{Backup,Bilder}`: dort tatsächlich entfernte Bilddateien, betrifft PROJ-116, nicht PROJ-124. Bereinigung durch den nächsten Nachtlauf der Datei-Erkennung (20-%-Grenze beachten).

## Erweiterung 2026-12-30: Anhänge folgen ihrer gelöschten Mail (Issue #143)

**Ersetzt:** Abschnitt C.4 „Löschen“ (Anhang bleibt aktiv, AK-30) und die Zeile AK-30–33 im Testplan. Alles andere gilt unverändert.

### Betroffene Bausteine
```
alice-mail-import (Schleife „Anhänge“, attachments.py)
+-- NEU Schritt „Löschen folgen“ je Takt: gelöschte Mail → Archiv-Fundorte ihrer Anhangs-Quellen entfernen;
|   zurückgeholte Mail → Archiv-Fundorte wieder setzen
+-- Auswahl der fälligen Mails: gelöschte Mails werden nicht mehr registriert (AK-31)
+-- Ebene 7 (Abgleich): gelöschte Mails und ihre Anhänge sind keine Lücke (AK-56)
PostgreSQL: mail_attachment_mails bekommt `detached_at` (Archiv-Fundorte dieser Mail sind entfernt)
```
Unverändert: Register (`alice-source-registry`), Datei-Erkennung, Folgestufen, Nachtlauf von PROJ-123, Neuaufbau (`alice-etl-rebuild`), Frontend, nginx. Keine neuen Variablen.

### Idee
Der Archivpfad einer Anhangsdatei ist ein ganz normaler Fundort im Register. Das Register setzt eine Quelle **automatisch `deleted`, wenn kein Fundort mehr vorhanden ist**, und wieder aktiv, sobald ein Fundort hinzukommt (PROJ-115/116). PROJ-124 muss deshalb nur die Archivpfade der Mail-Anhänge entfernen bzw. wieder setzen. Die Ausnahmen ergeben sich von selbst:
- Anhang an zwei Mails → zwei Archivpfade, die zweite Mail hält die Quelle aktiv (AK-49).
- Fundort in einem DMS-Ordner → bleibt Fundort, hält die Quelle aktiv; fällt er später weg (Nachtlauf PROJ-116), ist der letzte Fundort weg und die Quelle `deleted` (AK-50).
- DMS-Datei erscheint später → PROJ-116 registriert denselben Hash, die `deleted`-Quelle wird mit gleicher `id` aktiv (AK-51, schon vorhanden).
- Die Markdown wandert durch das Register nach `deleted/…`, die Folgestufen räumen Datenbank, Suche und Wiki auf (AK-47/48); `.eml` und Archivdateien werden nie angefasst.

### Ablauf „Löschen folgen“ (je Takt, unter dem Lock der Schleife)
1. **Mail gelöscht** (`sources.deleted`) und `detached_at` leer → je registriertem Anhang `POST /locations/gone` mit dem Archivpfad (schon entfernt = in Ordnung), danach `detached_at` setzen. Bricht der Dienst mittendrin ab, wird der Rest beim nächsten Takt nachgeholt (EC-13).
2. **Mail wieder aktiv** und `detached_at` gesetzt → je Anhang `POST /locations` (Fundort zurück, Quelle mit gleicher `id` wieder aktiv, erledigte Stufen bleiben, AK-52), `detached_at` leeren. Die Links der Mail nachführen macht der vorhandene Schritt (Markdown zurück am regulären Platz).
3. **Nicht gefolgt wird**, wenn
   - der Nachtlauf von PROJ-123 für das Postfach die Bestands-Prüfung „nur archiviert, nicht gelöscht“ noch nicht abgeschlossen hat (Status `reactivate-archived:<Postfach>`): verhindert, dass im Bestand Anhänge nur archivierter Mails entfernt werden (AK-57, AK-53). Danach gilt die Regel auch für den Bestand.
   - die Mail durch das **Entfernen des Postfachs** gelöscht wurde: der zuletzt weggefallene Fundort der Mail gehört zu einem Postfach, das in den Settings nicht mehr existiert (nicht erst `removed_at`: das wird erst nach dem Entfernen der Fundorte gesetzt) (AK-54, EC-14: liegt die Mail noch in einem anderen Postfach, ist sie nicht gelöscht; wird sie dort später gelöscht, folgen die Anhänge). Anhänge, die schon vorher gefolgt waren, bleiben `deleted`.
   - die 20-%-Grenze das Entfernen blockiert hat: die Mail ist dann gar nicht `deleted` (AK-55, kein eigener Code).
4. **Registrierung:** `deleted`-Mails sind nicht mehr „fällig“ (AK-31). Wird die Mail wieder aktiv, gilt sie als fällig (nie bearbeitet) und ihre Anhänge werden registriert. Hat sie schon Anhangs-Quellen (`detached_at` gesetzt), kommen sie durch Schritt 2 zurück.
5. **Abgleich, Ebene 7:** Mails mit `deleted` sowie Anhänge mit entfernten Archivpfaden (`detached_at`) werden nicht geprüft und nicht nachgeholt (AK-56). Der Neuaufbau (PROJ-120) gibt `deleted`-Quellen nicht frei (Bestand des Registers), die Mail-Schleife registriert gelöschte Mails nicht.

### Entscheidungen
| Entscheidung | Alternative | Abwägung |
|---|---|---|
| Archiv-Fundort entfernen/setzen | direkt `deleted` setzen | Register kennt die Regeln Mehrfach-Mail und DMS-Fundort schon (Fundorte zählen); keine neue Schnittstelle |
| Zustandsabgleich je Takt statt Ereignis aus dem Nachtlauf | Aufruf aus `_remove` | deckt Bestand, Neustart (EC-13) und Zurückholen ab; Mail-Import-Nachtlauf bleibt unverändert |
| Tor über `reactivate-archived:<Postfach>` | sofort folgen | AK-57: sonst verlieren archivierte Bestands-Mails kurz ihre Anhänge samt Wiki-Aussagen |
| Postfach-Entfernung über „zuletzt weggefallener Fundort“ | Markierung beim Entfernen | zustandslos, gilt auch für Bestand und nach Neustart |

### Tests (ersetzen AK-30–33 im Plan oben)
AK-31, AK-32, AK-33, AK-47 bis AK-57 als Integrationstests in `tests/test_attachments.py` (Fake-IMAP, echter Registry-Code, Test-Postgres, Temp-Repo). AK-58 prüft der Mensch.

### Deploy-Schritte (Ergänzung)
Keine Migration nötig außer `sql/migrations/2026-12-31_PROJ-124_detached.sql` (eine Spalte). Nur `alice-mail-import` neu bauen.
**Reihenfolge:** erst ausrollen, wenn im Nachtlauf von PROJ-123 `reactivation` und `removal` bestätigt sind (sonst ohne Wirkung gegen Bestands-Mails, aber Tor prüft es; trotzdem abwarten). Danach im ersten Nachtlauf: Bestand der Anhänge gelöschter Mails folgt (AK-57).

### Umsetzung (Bau, 2027-01-02, #143)
- `attachments.py`: `follow_deletion()` (je Takt vor der Registrierung) entfernt die Archiv-Fundorte der Anhangs-Quellen einer gelöschten Mail (`POST /locations/gone`) bzw. setzt sie bei einer wieder aktiven Mail zurück (`POST /locations`); `mail_attachment_mails.detached_at` merkt den Zustand. Fundorte sind für das Register die einzige Lösch-Regel, daher gelten AK-49/50/51 ohne Sonderfall.
- `_due` und `reconcile_check` überspringen gelöschte Mails, `reconcile_repair` meldet sie als nicht repariert (AK-31, AK-56).
- Tor: gefolgt wird erst, wenn `reactivate-archived:<Postfach>` (PROJ-123, AK-70) abgeschlossen ist (AK-57), und nicht, wenn der zuletzt weggefallene Fundort der Mail zu einem in den Settings entfernten Postfach gehört (AK-54).
- Schema: Spalte `detached_at` (Migration `sql/migrations/2026-12-31_PROJ-124_detached.sql`, auch in `init-schema.sql`).
- Register, Datei-Erkennung und alle anderen Dienste unverändert.
