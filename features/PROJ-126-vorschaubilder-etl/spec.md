# PROJ-126: Vorschaubilder aus dem neuen ETL

**Erstellt:** 2026-11-30
**Phase:** 4.2

<!-- Der Status steht nur in features/INDEX.md. Diese Datei schreibt nur der Mensch (/write-spec, /refine). -->

## Abhängigkeiten
- Benötigt: PROJ-115 (Quelle-der-Wahrheit-Repo + Quellen-Register) — Stufe `thumbnail` mit Zuständen, Retry/Backoff, `failed_permanent`, Übernahme von Arbeit, Stufen-Rücksetzung bei Feldänderungen
- Benötigt: PROJ-116 (Datei-Erkennung) — Erkennungsliste der Endungen je Art, Fundorte der Originale, Regel „gelöscht und wieder aufgetaucht = Stufen bleiben erledigt“ (AK-13)
- Benötigt: PROJ-117 (Text-Extraktion) — erweiterte Endungsliste für `document` (Office-, OpenDocument-, Präsentationsformate, `rtf`, `csv`)
- Benötigt: PROJ-123 (Mail-Import) — Mail-Markdown mit Betreff (`title`) und Mailtext im Inhaltsteil
- Benötigt: PROJ-124 (Mail-Anhänge) — Anhänge sind normale Quellen der Art `document`/`image`, keine Sonderbehandlung
- Ändert: PROJ-120 (Neuaufbau + Vollständigkeitsabgleich) — neue Abgleich-Ebene „Quelle ↔ Vorschaubild“
- Grundlage für: PROJ-128 (Such-Tools als Service; liefert die Vorschaubilder nach Quell-`id` aus und stellt die WebApp-Anzeige um), PROJ-142 (entfernt den alten Thumbnailer-Container und die alte Ablage)

## Überblick
PROJ-126 erzeugt für jede aktive Quelle der Art `document`, `image` und `email` ein Vorschaubild (400×400 JPEG) als Stufe `thumbnail` des neuen ETL. Die Stufe nimmt fällige Arbeit aus dem Register, liest das Original bzw. die Mail-Markdown, erzeugt das Bild und legt es unter der Quell-`id` außerhalb des Repos der Quelle der Wahrheit ab. Sie ersetzt die Erzeugung durch den n8n-Workflow `alice-dms-thumbnailer` und dessen Backfill. Beide werden mit diesem Feature abgeschaltet.

PROJ-126 ist reiner ETL: keine Auslieferung, keine Oberfläche. Die Auslieferung nach Quell-`id` und die Umstellung der WebApp-Anzeige übernimmt PROJ-128. Bis dahin liefert der alte Container `alice-dms-thumbnailer` die alten Vorschaubilder (Weaviate-UUID) unverändert aus.

Getestet wird mit temporären Testdateien als Originalen, Wegwerf-Postgres/Redis, PROJ-115 mit temporärem Git-Repo und einem temporären Ablageordner.

## User Stories
- Als Haushaltsmitglied möchte ich zu jedem Dokument, jeder Mail und jedem Bild ein Vorschaubild haben, damit ich Treffer in Suche und Galerie auf einen Blick erkenne.
- Als Haushaltsmitglied möchte ich, dass auch Präsentationen und die übrigen neu aufgenommenen Office-Formate ein Vorschaubild bekommen, damit es keine Lücken je Format gibt.
- Als Haushaltsmitglied möchte ich, dass eine frisch abgelegte Datei zeitnah ein Vorschaubild bekommt, auch während der Bestand noch abgearbeitet wird.
- Als Admin möchte ich Fehler bei der Vorschaubild-Erzeugung mit Ursache in der ETL-Status-Ansicht sehen und erneut anstoßen können, damit nichts still fehlt.
- Als Admin möchte ich, dass fehlende Vorschaubild-Dateien nachts erkannt und neu erzeugt werden, damit die Ablage vollständig bleibt.

## Fachliches Modell

### Was ein Vorschaubild bekommt
| Art / Endung | Vorschaubild |
|---|---|
| `document`: `pdf` | erste Seite |
| `document`: alle Office- und OpenDocument-Formate der Erkennungsliste (PROJ-116 inkl. Erweiterung durch PROJ-117): Text, Tabelle, Präsentation inkl. Vorlagen-, Makro- und Show-Varianten, `rtf` | erste Seite bzw. erste Folie, nach Umwandlung in PDF |
| `document`: `txt`, `md`, `csv` | Textvorschau (Anfang des Textes als Bild) |
| `image`: alle Endungen der Erkennungsliste inkl. HEIC | das Bild selbst, quadratisch zugeschnitten, richtig gedreht (EXIF-Ausrichtung) |
| `email` | Textkarte aus Betreff (`title`) und Anfang des Mailtexts, gelesen aus der Mail-Markdown |
| `audio`, `video` | Stufe `skipped` (unverändert aus PROJ-115) |

- Format einheitlich: 400×400 Pixel, JPEG, quadratischer Zuschnitt. Dokumente und Mails werden oben zugeschnitten (Kopf der Seite sichtbar), Bilder mittig.
- Grundsatz: Jede Endung, die die Datei-Erkennung als `document` oder `image` registriert, bekommt ein Vorschaubild. Gibt es für eine Endung keinen Weg (z. B. nach späterer Erweiterung der Liste), endet die Stufe mit einem endgültigen Fehler „Format nicht unterstützt“ und nicht still ohne Bild.
- Die Textkarte für Mails enthält nur Inhalte der Mail (Betreff, Text), keine fest eingebauten Beschriftungen. Sie braucht daher keine Übersetzung.
- Kontobuchungen (früher BankTransaction-Karten) bekommen kein Vorschaubild. Sie sind im neuen ETL Zeilen in PostgreSQL (PROJ-119) und keine Quellen.
- Gilt für Quellen aus überwachten Ordnern und für Mail-Anhänge gleichermaßen (PROJ-124).

### Ablage
- Ein Vorschaubild je Quelle, benannt nach der Quell-`id`, in einem eigenen Ablageordner auf dem Server: `/srv/warm/thumbnails`.
- Nicht im Repo der Quelle der Wahrheit: Vorschaubilder sind abgeleitete Daten und jederzeit neu erzeugbar.
- Getrennt von der alten Ablage `/srv/warm/documents/thumbnails`. Die alte Ablage bleibt unverändert und wird mit PROJ-128/PROJ-142 entfernt.
- Ein Vorschaubild wird erst nach vollständiger Erzeugung sichtbar abgelegt: nie eine halb geschriebene Datei, auch nicht nach einem Absturz.

### Fehlerarten
- **Endgültig (sofort `failed_permanent`, klare Ursache im Register):** Format nicht unterstützt, Passwortschutz/Verschlüsselung, strukturell kaputte Datei (nicht öffenbar).
- **Vorübergehend (Backoff aus PROJ-115, nach 5 Fehlversuchen `failed_permanent`):** Zeitüberschreitung, Absturz des Umwandlungsprogramms (z. B. LibreOffice), Speichermangel, unerwarteter Fehler.
- **NAS nicht erreichbar bzw. Einzeldatei fehlt:** Arbeit ohne Fehlversuch zurückgeben (wie PROJ-117). Ob die Datei gelöscht ist, entscheidet die Datei-Erkennung (PROJ-116).
- **Kein Platzhalter:** Scheitert die Erzeugung, wird keine Ersatzdatei abgelegt. Was die Oberfläche dann zeigt, entscheidet die Auslieferung (PROJ-128).
- **Zeitlimit je Quelle**, damit eine einzelne Datei die Stufe nicht blockiert (konfigurierbar; Orientierung: bisher 120 s).
- Fehlermeldungen sind verständlich (z. B. „PDF ist passwortgeschützt“).

### Last, Reihenfolge, Bestand
- **Begrenzte Parallelität:** höchstens N Quellen gleichzeitig (konfigurierbar).
- Kein LLM, keine GPU, kein Aufruf von `alice-llm-gateway`; daher keine Zeitfenster.
- **Bestand:** Alle vorhandenen Quellen bekommen ihr Vorschaubild neu aus dem Original bzw. der Mail-Markdown. Alte Vorschaubilder (Weaviate-UUID) werden nicht übernommen. Der Bestand läuft ohne Stichprobe und ohne Freigabe als Hintergrundlast ab.
- **Vorrang:** Quellen, die nach dem ersten Start der Stufe registriert werden (neu), werden vor dem Bestand bearbeitet.

### Neu erzeugen und Löschen
- **Dokumente und Bilder:** Das Vorschaubild entsteht einmal. Ein geändertes Original ist eine neue Quelle (neuer Hash). Weitere Fundorte, Verschieben und Umbenennen lösen nichts aus.
- **Mails:** Ändern sich Betreff (`title`) oder Inhaltsteil der Mail-Markdown (z. B. durch Hand-Korrektur), geht `thumbnail` für diese Mail auf `pending`, und die Karte wird neu erzeugt. Andere Frontmatter-Änderungen (z. B. Kategorie) lösen nichts aus.
- **Neuaufbau (PROJ-120):** Die Stufe `thumbnail` lässt sich wie jede Stufe neu ausführen. Das vorhandene Vorschaubild wird dabei ersetzt.
- **Gelöschte Quelle (`deleted`):** Das Vorschaubild bleibt liegen. Taucht die Datei wieder auf, bleibt die Stufe erledigt (PROJ-116 AK-13), und das Bild ist noch da.

### Vollständigkeitsabgleich (Ergänzung PROJ-120)
Neue Ebene **„Quelle ↔ Vorschaubild“** im nächtlichen Abgleich und im Abgleich auf Abruf:
- Quelle (aktiv oder `deleted`) mit `thumbnail` = `done`, aber ohne Vorschaubild-Datei → Reparatur: `thumbnail` zurück auf `pending`.
- Vorschaubild-Datei ohne Quelle im Register (verwaist) → nur gezählt und gemeldet, nicht gelöscht.
- Ergebnis wie die anderen Ebenen im Abgleich-Ergebnis, sichtbar in PROJ-122 ohne Änderung an PROJ-122.

### Ablösung der alten Erzeugung
- Mit dem Deploy werden die n8n-Workflows `alice-dms-thumbnailer` und `alice-dms-thumbnailer-backfill` deaktiviert. Dokumente, die das alte System danach verarbeitet, bekommen dort kein Vorschaubild mehr. Das ist akzeptiert, weil Alice aktuell nur rudimentär genutzt wird.
- Container `alice-dms-thumbnailer` (Auslieferung `GET /thumbnail/{uuid}`, `DELETE /thumbnail/{uuid}`), die nginx-Route `/api/dms/thumbnail/` und die alte Ablage bleiben unverändert. Die WebApp zeigt für den Altbestand weiter Vorschaubilder. Entfernt werden sie mit PROJ-128 bzw. PROJ-142.

## Außerhalb des Umfangs
- Auslieferung der Vorschaubilder nach Quell-`id` (Endpunkt, JWT, Rollenprüfung) und Umstellung der WebApp-Anzeige (PROJ-128)
- Platzhalterbild bei fehlendem Vorschaubild (Sache der Auslieferung, PROJ-128)
- Entfernen des Containers `alice-dms-thumbnailer`, der nginx-Route und der alten Ablage `/srv/warm/documents/thumbnails` (PROJ-128/PROJ-142)
- Änderung der Workflows `alice-dms-lifecycle` und `alice-mail-reconcile`, die `DELETE /thumbnail/{uuid}` aufrufen
- Übernahme alter Vorschaubilder aus `/srv/warm/documents/thumbnails`
- Vorschaubilder für Kontobuchungen, Audio und Video
- Endgültiges Löschen von Vorschaubildern gelöschter Quellen oder verwaister Dateien
- Mehrere Größen oder Formate je Quelle (nur 400×400 JPEG)
- Oberfläche für Fehler und „erneut versuchen“ (PROJ-122, vorhanden)

## Akzeptanzkriterien

### Ablauf
- [ ] AK-1: Angenommen eine aktive Quelle `kind: document`, `image` oder `email` mit Stufe `thumbnail` auf `pending`, wenn die Stufe läuft, dann übernimmt sie die Arbeit (Stufe `running`), legt ein 400×400-JPEG unter der Quell-`id` im Ablageordner ab und setzt `thumbnail` auf `done`.
- [ ] AK-2: Angenommen Quellen `kind: audio` und `video`, wenn die Stufe läuft, dann übernimmt sie diese nicht und legt kein Vorschaubild ab; ihre Stufe steht auf `skipped`.
- [ ] AK-3: Angenommen eine Quelle im Zustand `deleted` mit `thumbnail` auf `pending`, wenn die Stufe läuft, dann bekommt sie diese Quelle nicht.
- [ ] AK-4: Angenommen zwei gleichzeitig laufende Instanzen, wenn dieselbe Quelle fällig ist, dann wird sie nur einmal verarbeitet.
- [ ] AK-5: Angenommen eine erfolgreiche Erzeugung, wenn sie abgeschlossen ist, dann ist das Repo der Quelle der Wahrheit unverändert (keine Binärdatei, kein Commit durch diese Stufe).

### Formate
- [ ] AK-6: Angenommen eine mehrseitige PDF, deren erste Seite sich deutlich von der zweiten unterscheidet, wenn das Vorschaubild erzeugt wird, dann zeigt es die erste Seite, oben zugeschnitten.
- [ ] AK-7: Angenommen je eine Testdatei in `docx`, `doc`, `xlsx`, `xls`, `odt`, `ods`, `rtf`, `docm`, `dotx`, `ott`, `xlsm`, `ots`, wenn die Vorschaubilder erzeugt werden, dann zeigt jedes die erste Seite des umgewandelten Dokuments, und enthaltene Makros wurden nicht ausgeführt.
- [ ] AK-8: Angenommen je eine Präsentation in `pptx`, `pptm`, `ppt`, `ppsx`, `pps`, `odp`, `otp` mit mehreren Folien, wenn die Vorschaubilder erzeugt werden, dann zeigt jedes die erste Folie.
- [ ] AK-9: Angenommen je eine `txt`-, `md`- und `csv`-Datei, wenn die Vorschaubilder erzeugt werden, dann zeigt jedes den Anfang des Textes (Umlaute korrekt bei UTF-8 und ISO-8859-1).
- [ ] AK-10: Angenommen je ein Bild in `jpg`, `jpeg`, `png`, `webp`, `heic`, `tif`, `tiff`, darunter ein Hochformat-Foto mit EXIF-Drehung, wenn die Vorschaubilder erzeugt werden, dann ist jedes mittig quadratisch zugeschnitten und das gedrehte Foto aufrecht.
- [ ] AK-11: Angenommen eine Mail-Quelle mit Betreff und Mailtext in der Mail-Markdown, wenn das Vorschaubild erzeugt wird, dann zeigt die Karte Betreff und Anfang des Mailtexts; die Erzeugung liest dafür nur die Mail-Markdown (keine Abfrage an Weaviate oder IMAP).
- [ ] AK-12: Angenommen eine Mail mit sehr langem Text (z. B. 100.000 Zeichen), wenn das Vorschaubild erzeugt wird, dann gelingt es ohne Fehler, und die Karte enthält nur den Anfang.
- [ ] AK-13: Angenommen ein Mail-Anhang (Quelle mit `parents`) der Art `document` bzw. `image`, wenn die Stufe läuft, dann bekommt er sein Vorschaubild auf demselben Weg wie eine Datei aus einem überwachten Ordner.
- [ ] AK-14: Angenommen die Endungsliste für `document` wird per Konfiguration um eine Endung ohne Darstellungsweg erweitert und eine solche Quelle ist fällig, wenn die Stufe läuft, dann steht `thumbnail` sofort auf `failed_permanent` mit der Ursache „Format nicht unterstützt“, und es liegt kein Vorschaubild ab.

### Fehler und Retry
- [ ] AK-15: Angenommen eine passwortgeschützte PDF und eine strukturell kaputte Bilddatei, wenn die Stufe sie verarbeitet, dann steht `thumbnail` jeweils sofort (ohne weitere Versuche) auf `failed_permanent` mit verständlicher Ursache, und es liegt kein Vorschaubild ab.
- [ ] AK-16: Angenommen die Umwandlung einer Datei überschreitet das konfigurierte Zeitlimit (in Tests: kurzes Limit bzw. Fake-Umwandlung), wenn die Stufe sie verarbeitet, dann wird die Umwandlung abgebrochen, die Stufe steht auf `failed` mit nächstem Retry-Zeitpunkt nach dem Backoff aus PROJ-115, und andere Quellen werden währenddessen weiter bearbeitet.
- [ ] AK-17: Angenommen ein vorübergehender Fehler tritt fünfmal hintereinander auf, wenn der fünfte Versuch scheitert, dann steht die Stufe auf `failed_permanent` mit der letzten Fehlermeldung.
- [ ] AK-18: Angenommen das Original einer fälligen Quelle ist nicht lesbar, weil die Freigabe fehlt oder die Einzeldatei fehlt, wenn die Stufe sie übernimmt, dann gibt sie die Arbeit ohne Fehlversuch zurück, und die Quelle wird nicht als Fehler markiert.
- [ ] AK-19: Angenommen die Erzeugung bricht mitten im Schreiben ab (z. B. Prozess beendet), wenn der Ablageordner geprüft wird, dann gibt es unter der Quell-`id` keine halb geschriebene Datei; nach dem Neustart wird die Quelle erneut verarbeitet.
- [ ] AK-20: Angenommen eine Quelle mit `thumbnail` auf `failed_permanent`, wenn der Admin sie über „erneut versuchen“ (PROJ-115/PROJ-122) zurücksetzt und die Ursache behoben ist, dann wird das Vorschaubild erzeugt und die Stufe steht auf `done`.

### Last, Reihenfolge, Bestand
- [ ] AK-21: Angenommen Parallelität N = 2 und 10 fällige Quellen mit verlangsamter Fake-Umwandlung, wenn die Stufe läuft, dann sind zu keinem Zeitpunkt mehr als 2 Quellen gleichzeitig in Bearbeitung.
- [ ] AK-22: Angenommen 100 fällige Bestandsquellen und eine danach registrierte neue Quelle, wenn die Stufe die nächste Arbeit holt, dann kommt die neue Quelle vor den noch offenen Bestandsquellen dran.
- [ ] AK-23: Angenommen vorhandene alte Vorschaubilder unter `/srv/warm/documents/thumbnails` (Test: temporärer Ordner), wenn die Stufe den Bestand abarbeitet, dann liest, ändert und löscht sie dort nichts und erzeugt jedes Vorschaubild neu.
- [ ] AK-24: Angenommen die Stufe läuft, wenn eine Quelle verarbeitet wird, dann gibt es keinen Aufruf an `alice-llm-gateway` oder ein LLM.

### Neu erzeugen und Löschen
- [ ] AK-25: Angenommen eine Mail-Quelle mit `thumbnail` = `done`, wenn ihr `title` oder ihr Inhaltsteil per Hand-Korrektur geändert wird, dann steht `thumbnail` wieder auf `pending`, und nach der Verarbeitung zeigt die Karte den neuen Betreff bzw. Text.
- [ ] AK-26: Angenommen eine Mail-Quelle mit `thumbnail` = `done`, wenn nur ihre Kategorie im Frontmatter geändert wird, dann bleibt `thumbnail` auf `done`.
- [ ] AK-27: Angenommen eine Dokument-Quelle mit `thumbnail` = `done`, wenn sie einen weiteren Fundort bekommt, verschoben oder umbenannt wird, dann bleibt `thumbnail` auf `done`, und das Vorschaubild unter derselben Quell-`id` bleibt unverändert.
- [ ] AK-28: Angenommen ein Neuaufbau-Lauf (PROJ-120) ab Stufe `thumbnail` für eine Quelle mit vorhandenem Vorschaubild, wenn er läuft, dann wird das Vorschaubild neu erzeugt und ersetzt; es gibt danach genau eine Datei unter der Quell-`id`.
- [ ] AK-29: Angenommen eine Quelle mit Vorschaubild wird `deleted`, wenn der Nachtlauf der Datei-Erkennung sie löscht, dann bleibt das Vorschaubild liegen; taucht die Datei wieder auf, steht `thumbnail` weiter auf `done` und das Vorschaubild ist vorhanden.

### Vollständigkeitsabgleich
- [ ] AK-30: Angenommen eine Quelle mit `thumbnail` = `done`, deren Vorschaubild-Datei fehlt, wenn der Abgleich läuft, dann meldet die Ebene „Quelle ↔ Vorschaubild“ die Lücke, setzt `thumbnail` auf `pending` (Reparatur im Ergebnis vermerkt), und nach der Verarbeitung ist die Datei wieder da.
- [ ] AK-31: Angenommen eine Vorschaubild-Datei, deren Name keiner Quelle im Register entspricht, wenn der Abgleich läuft, dann wird sie als verwaist gezählt und gemeldet, aber nicht gelöscht.
- [ ] AK-32: Angenommen eine Quelle mit `thumbnail` = `failed_permanent` oder `skipped` ohne Vorschaubild, wenn der Abgleich läuft, dann wird sie auf dieser Ebene nicht als Lücke gemeldet.
- [ ] AK-33: Angenommen ein Abgleich-Ergebnis mit der neuen Ebene, wenn es über die Schnittstelle von PROJ-120 abgerufen wird, dann enthält es die Ebene „Quelle ↔ Vorschaubild“ mit Anzahl und Liste der Lücken, Reparaturen und verwaisten Dateien, ohne Änderung an PROJ-122.

### Ablösung und Betrieb
- [ ] AK-34: Angenommen die Workflow-Dateien `workflows/alice-dms-thumbnailer.json` und `workflows/alice-dms-thumbnailer-backfill.json`, wenn das Feature fertig ist, dann sind beide als inaktiv markiert, und die Deploy-Schritte nennen ihre Deaktivierung in n8n.
- [ ] AK-35: Angenommen der Container `alice-dms-thumbnailer`, seine Compose-Datei, die nginx-Route `/api/dms/thumbnail/` und die Workflows `alice-dms-lifecycle` und `alice-mail-reconcile`, wenn das Feature fertig ist, dann sind sie unverändert.
- [ ] AK-36: Angenommen der Dienst der Stufe, wenn sein Healthcheck abgefragt wird, dann meldet er „gesund“, solange Register und Ablageordner erreichbar sind, und sonst „ungesund“.
- [ ] AK-37 (Live-Test nach Deploy): Angenommen die produktiven Quellen, wenn die Stufe gestartet ist, dann liegen innerhalb weniger Minuten Vorschaubilder für neue Quellen unter `/srv/warm/thumbnails` vor (Stichprobe: je eine PDF, eine Präsentation, ein HEIC-Foto, eine Mail, alle optisch korrekt), der Bestand wird sichtbar abgearbeitet (ETL-Status-Ansicht), und die WebApp zeigt für Altbestand weiterhin Vorschaubilder über den alten Container.
- [ ] AK-38 (Live-Test nach Deploy): Angenommen der erste nächtliche Abgleich nach Deploy, wenn er gelaufen ist, dann enthält sein Ergebnis die Ebene „Quelle ↔ Vorschaubild“ mit plausiblen Zahlen.

## Edge Cases
- EC-1: PDF mit leerer erster Seite (z. B. Deckblatt ohne Inhalt) → die erste Seite wird trotzdem gezeigt (keine Suche nach einer „besseren“ Seite), Stufe `done`.
- EC-2: Sehr großes Bild (z. B. Panorama mit über 100 Megapixeln) → Vorschaubild entsteht ohne Speicherüberlauf; scheitert es dennoch, gilt die Fehlerregel (vorübergehend bzw. Zeitlimit), nie Absturz des ganzen Dienstes.
- EC-3: Bild mit Transparenz (PNG/WebP mit Alphakanal) oder CMYK-TIFF → sauberes RGB-JPEG mit hellem Hintergrund statt schwarzer Flächen.
- EC-4: Mehrseitiges TIFF → erste Seite.
- EC-5: Mail ohne Betreff (`title` „(ohne Betreff)“) oder mit leerem Text → Karte mit dem, was da ist, Stufe `done`.
- EC-6: Leere Textdatei oder leere Tabelle → Vorschaubild einer leeren Seite, Stufe `done`, kein Fehler.
- EC-7: Datei mit falscher Endung (z. B. PDF als `.txt`) → kein Bild aus Binärmüll; endgültiger Fehler „nicht lesbar“ oder Darstellung nach Inhalt.
- EC-8: Mehrere Fundorte derselben Quelle → genau ein Vorschaubild; es genügt, dass einer der Fundorte lesbar ist.
- EC-9: Hand-Korrektur einer Mail, während ihr Vorschaubild gerade erzeugt wird → danach steht `thumbnail` wieder auf `pending` (Regeln PROJ-115), die Karte wird mit dem neuen Stand erzeugt.
- EC-10: Ablageordner nicht beschreibbar oder voll → Arbeit ohne Fehlversuch zurück, Stufe pausiert, Healthcheck „ungesund“; nichts wird `failed_permanent`.
- EC-11: Restart des Dienstes mitten im Bestand → hängende `running`-Stufen fängt PROJ-115 ab, der Bestand läuft an derselben Stelle weiter.
- EC-12: LibreOffice hängt oder hinterlässt Prozesse → werden mit dem Zeitlimit beendet, keine Prozesse sammeln sich an.

## Technische Anforderungen
- Testbar ohne NAS: temporäre Testdateien als Originale, Wegwerf-Postgres/Redis, PROJ-115 mit temporärem Git-Repo, temporärer Ablageordner. LibreOffice darf in Tests für Zeitlimit und Absturz durch Fakes ersetzt werden; die Format-Kriterien (AK-6 bis AK-10) laufen mit echten Testdateien.
- Der alte Container `alice-dms-thumbnailer` bleibt unverändert und läuft für die Auslieferung weiter. Seine Darstellungslogik darf wiederverwendet werden, der Container nicht. Ob ein neuer Dienst entsteht oder ein bestehender ETL-Dienst die Stufe übernimmt, entscheidet `design.md`.
- Ablage auf dem Server: `/srv/warm/thumbnails`, getrennt von `/srv/warm/documents/thumbnails`; nicht im Repo der Quelle der Wahrheit.
- Zugriff auf Originale wie bei den anderen ETL-Diensten über `nas-volumes.yml`, nur lesend. Mail-Markdowns nur über PROJ-115 bzw. lesend aus dem Repo, nie schreibend.
- Parallelität, Zeitlimit je Quelle und Länge des Textanfangs (Textvorschau, Mail-Karte) konfigurierbar; neue Variablen nur als Platzhalter in `.env.example`.
- Kein LLM, keine GPU, kein Aufruf von `alice-llm-gateway`.
- Schnittstelle nur intern im Docker-Netz, keine nginx-Route.
- Keine echten Pfade (außer den genannten Ablageordnern), Hostnamen oder personenbezogenen Daten im Code oder in Testdaten.

## Offene Fragen
- Keine

## Product Decisions
- PROJ-126 ist reiner ETL ohne Auslieferung: keine Vermischung von Anforderungen; Auslieferung nach Quell-`id` und WebApp-Umstellung gehören zu PROJ-128 (2026-11-30)
- Arten und Darstellung wie im alten Thumbnailer, erweitert um alle von PROJ-117 neu aufgenommenen Office-, OpenDocument- und Präsentationsformate; Mails als Textkarte aus der Mail-Markdown statt aus Weaviate (2026-11-30)
- Grundsatz „jede registrierte `document`/`image`-Endung bekommt ein Vorschaubild“; eine Endung ohne Darstellungsweg ist ein sichtbarer Fehler statt stiller Lücke (2026-11-30)
- BankTransaction-Karten entfallen: Buchungen sind im neuen ETL DB-Zeilen (PROJ-119) und keine Quellen (2026-11-30)
- Format bleibt 400×400 JPEG (2026-11-30)
- Fehler nach PROJ-115 mit Backoff, sicher dauerhafte Fehler sofort `failed_permanent`; kein Platzhalter im ETL, Zeitlimit je Quelle (2026-11-30)
- Bestand komplett neu aus den Originalen, keine Übernahme alter Vorschaubilder; keine Zeitfenster und keine Stichprobe, weil weder LLM noch GPU beteiligt sind; neue Quellen haben Vorrang (2026-11-30)
- Neu erzeugt wird nur bei Mails nach Änderung von Betreff oder Text, sonst nur per Neuaufbau; Vorschaubilder gelöschter Quellen bleiben liegen, damit wieder auftauchende Quellen vollständig sind (2026-11-30)
- Neue Abgleich-Ebene „Quelle ↔ Vorschaubild“: fehlende Dateien werden repariert, verwaiste nur gemeldet (2026-11-30)
- Alte Erzeugung (Workflow + Backfill) wird mit PROJ-126 abgeschaltet, weil Alice aktuell nur rudimentär genutzt wird; der alte Container bleibt nur für die Auslieferung, bis PROJ-128 umstellt (2026-11-30)
- Neue Ablage `/srv/warm/thumbnails` statt Weiterverwendung von `/srv/warm/documents/thumbnails`: klare Trennung von Alt und Neu, die alte Ablage lässt sich später komplett löschen; Binärdateien nicht im Git-Repo der Quelle der Wahrheit (2026-11-30)
