# PROJ-130: Wiki-Lint nächtlich — Wiki-Gesundheitsprüfung mit Reparatur

**Erstellt:** 2026-12-02
**Phase:** 4.3

<!-- Der Status steht nur in features/INDEX.md. Diese Datei schreibt nur der Mensch (/write-spec, /refine). -->

## Abhängigkeiten
- Benötigt: PROJ-129 (Wiki-Ingest) — Wiki-Format (Seiten-Frontmatter mit `type`, `id`, `title`, `aliases`, `sources`, `idents`; Aussagen mit Zustand und Quellenlinks `src:`, Seitenlinks `page:`), `wiki/SCHEMA.md`, `wiki/README.md`, Index-Seiten, Schreibweg ins Repo, Neuaufbau ab `wiki`
- Benötigt: PROJ-115 (Quelle-der-Wahrheit-Repo + Quellen-Register) — Auflösen von Quell-IDs, Git-Commits unter dem Pipeline-Autor
- Benötigt: PROJ-120 (Neuaufbau) — Erkennen eines laufenden Neuaufbaus ab `wiki`
- Benötigt: PROJ-111 (LLM-Gateway mit Prioritäten, `features/old/`) — Hintergrund-Priorität
- Grundlage für: PROJ-131 (Wiki-Ansicht) — zeigt `wiki/LINT.md` und löst zusammengeführte Seiten-IDs auf; PROJ-132 (Wiki-Tool) — löst zusammengeführte Seiten-IDs auf

## Überblick
PROJ-129 pflegt das Wiki je Quelle und darf dabei seitenübergreifende Unordnung hinterlassen: leere Seiten, Dubletten, Links auf verschwundene Seiten oder Quellen, unmarkierte Widersprüche zwischen zwei Seiten. PROJ-130 räumt das jede Nacht auf.

Grundsatz: **Menschliche Korrekturen gibt es nur in der Quell-Markdown, nie im Wiki.** Der Lint trifft keine inhaltlichen Entscheidungen. Er arbeitet in drei Klassen:

| Klasse | Was | Wie |
|---|---|---|
| 1. Mechanisch, ohne LLM, automatisch behoben | kaputte Seitenlinks, Quellenlinks auf unbekannte oder gelöschte Quellen, `sources` im Frontmatter, Index-Seiten, leere Seiten, Dubletten mit gleicher harter Kennung | jede Nacht über das ganze Wiki |
| 2. LLM-gestützt, automatisch, nur markierend oder ergänzend | Widersprüche zwischen Seiten, veraltete Aussagen über Seiten hinweg, fehlende Querverweise, Verlinkung verwaister Seiten | inkrementell mit Zeitbudget |
| 3. Nur gemeldet | Dubletten-Verdacht ohne gemeinsame Kennung, kaputte Seiten, verwaiste Seiten ohne möglichen Querverweis | im Lint-Bericht `wiki/LINT.md` |

Das Feature hat keine Oberfläche. Getestet wird mit temporärem Git-Repo mit Test-Wiki, Wegwerf-Postgres/Redis und LLM-Mock.

## User Stories
- Als Haushaltsmitglied möchte ich, dass jeder Link im Wiki zu einer existierenden Seite bzw. Quelle führt.
- Als Haushaltsmitglied möchte ich zu jeder Firma, jedem Konto und jedem Wertpapier genau eine Seite finden, nicht zwei halbe.
- Als Haushaltsmitglied möchte ich sehen, wenn sich Aussagen auf verschiedenen Seiten widersprechen, statt dass eine stillschweigend „gewinnt“.
- Als Admin möchte ich jeden Morgen einen Bericht lesen, was der Lint behoben, markiert und mir zur Prüfung übrig gelassen hat.
- Als Admin möchte ich bei einem Dubletten-Verdacht sehen, welche Quellen zu den beiden Seiten geführt haben, damit ich die Korrektur in der Quelle vornehmen kann.
- Als Admin möchte ich, dass der Lint den Chat nicht verlangsamt und den nächtlichen Bestands-Ingest nicht verdrängt.
- Als Admin möchte ich jede Lint-Änderung in Git nachvollziehen und zurücknehmen können.

## Fachliches Modell

### Ablauf und Zeitplan
- **Mechanischer Teil** (Klasse 1): jede Nacht zu einer konfigurierbaren Uhrzeit (Standard 00:30) über das **ganze** Wiki, ohne LLM.
- **LLM-Teil** (Klasse 2): direkt im Anschluss, mit konfigurierbarem Zeitbudget (Standard 30 min).
  - **Inkrementell:** geprüft werden Seiten, die sich seit dem letzten abgeschlossenen Lint geändert haben (durch Ingest, Lint oder Hand-Änderung), jeweils zusammen mit den Seiten, die mit ihnen verlinkt sind oder mindestens eine Quelle mit ihnen teilen (Seitengruppe).
  - **Kein Verlust:** Reicht das Zeitbudget nicht, macht der nächste Lauf dort weiter. Keine geänderte Seite fällt durch; der Rückstand (Anzahl ungeprüfter Seiten) steht im Bericht.
  - Eine laufende Seitengruppe darf nach Ablauf des Budgets zu Ende geprüft werden; danach beginnt keine neue.
  - Beim allerersten Lauf gelten alle Seiten als geändert (der Rückstand baut sich über mehrere Nächte ab).
- **Während eines Neuaufbaus ab `wiki`** (PROJ-120/129) läuft nur der mechanische Teil; der LLM-Teil wird übersprungen, und die geänderten Seiten bleiben für spätere Läufe vorgemerkt.
- **Einzel-Anstoß:** Über die interne Schnittstelle lässt sich ein Lauf jederzeit starten (ganz oder nur der mechanische Teil). Läuft bereits ein Lint, startet kein zweiter.
- Ein Lauf, der beim Start der nächsten geplanten Uhrzeit noch läuft, wird nicht doppelt gestartet.

### Klasse 1: Mechanische Reparaturen (ohne LLM)
- **Kaputte Seitenlinks:** Ein Link auf eine Seiten-ID, die nicht existiert (und keine zusammengeführte ID einer existierenden Seite ist), wird zu Klartext (Linktext bleibt, Link entfällt).
- **Links auf zusammengeführte Seiten:** Ein Link auf eine in `merged_ids` einer Seite geführte ID wird auf die verbleibende Seite umgeschrieben.
- **Quellenlinks auf unbekannte oder gelöschte Quellen:** Ein Quellenlink auf eine Quell-ID, die das Register nicht kennt oder die `deleted` ist, wird entfernt. Eine Aussage ohne verbleibenden Quellenlink entfällt.
- **Frontmatter `sources`:** wird aus den Quellenlinks der Aussagen neu berechnet.
- **Index-Seiten:** Index je Seitentyp und Startseite werden aus dem tatsächlichen Seitenbestand neu erzeugt (keine fehlenden, keine überzähligen Einträge, aktuelle Titel).
- **Leere Seiten:** Eine Seite ohne Aussagen wird gelöscht; Links anderer Seiten auf sie werden nach der Regel „kaputte Seitenlinks“ behandelt.
- **Dubletten mit gleicher harter Kennung:** Zwei oder mehr Seiten **desselben Typs** mit derselben harten Kennung (ISIN/WKN, IBAN bzw. Konto-/Depotnummer, Vertrags- oder Kundennummer, soweit an der Seite als Kennung geführt; vgl. `idents` aus PROJ-129) werden zusammengeführt:
  - Es bleibt die Seite mit den meisten belegten Quellen, bei Gleichstand die ältere.
  - Alle Aussagen mit Zustand und Quellenlinks, alle Aliase, Kennungen und der Titel der aufgelösten Seite (als Alias) wandern auf die verbleibende Seite. Keine Aussage und kein Quellenlink geht verloren; inhaltsgleiche Aussagen dürfen zusammengefasst werden, wenn dabei alle Quellenlinks erhalten bleiben.
  - Die ID der aufgelösten Seite steht danach im Frontmatter der verbleibenden Seite als zusammengeführte ID (`merged_ids`); PROJ-131/132 lösen Links darüber auf. Wird eine Seite mit `merged_ids` selbst zusammengeführt, wandern ihre `merged_ids` mit.
  - Links im Wiki auf die aufgelöste Seite werden umgeschrieben, die aufgelöste Seite wird gelöscht.
  - Seiten verschiedenen Typs mit gleicher Kennung (z. B. Konto und Organisation) werden nie zusammengeführt.
  - Spätere Ingests (PROJ-129) finden die verbleibende Seite über Kennung und Aliase; die Dublette entsteht daher nicht neu.
- **Nicht angefasst, nur gemeldet:** Seiten mit ungültigem Frontmatter und Aussagen ohne Quellenlink (beides nur nach Hand-Änderung möglich). Links auf solche Seiten bleiben stehen.

### Klasse 2: LLM-gestützte Prüfung (nur markieren und ergänzen)
- **Widerspruch zwischen Seiten:** Nennen zwei Seiten zum selben Sachverhalt Unterschiedliches (z. B. Vertragsseite: Kündigungsfrist 3 Monate laut Quelle A; Organisationsseite: 1 Monat laut Quelle B), werden **beide** Aussagen als „Widerspruch“ markiert; jede bekommt zusätzlich den Quellenlink der Gegenaussage und einen Seitenlink auf die andere Seite. Nichts wird entfernt oder aufgelöst.
- **Veraltet statt Widerspruch:** Ist der Unterschied eindeutig zeitlich (beide Aussagen datiert, die neuere ersetzt die ältere), wird die ältere als „Veraltet“ markiert mit Verweis auf die neuere — wie im Ingest innerhalb einer Seite.
- **Querverweise:** Zwischen zwei verwandten Seiten ohne gegenseitigen Link ergänzt der Lint einen Querverweis (Aussage im Abschnitt für verwandte Seiten), nur wenn beide Seiten mindestens eine gemeinsame Quelle haben; der Querverweis ist mit dieser Quelle belegt.
- **Verwaiste Seiten** (von keiner Seite außer Index-Seiten verlinkt): Der Lint versucht einen Querverweis nach derselben Regel. Gibt es keine Seite mit gemeinsamer Quelle, bleibt die Seite stehen und erscheint im Bericht.
- **Bereits markierte Widersprüche** bzw. bereits als veraltet markierte Aussagen werden nicht erneut markiert oder gemeldet.
- **Harte Grenzen, vom Dienst durchgesetzt** (unabhängig vom Inhalt von `SCHEMA.md` und von der LLM-Antwort):
  - Quellenlinks nur auf Quellen, die auf einer der Seiten der geprüften Seitengruppe bereits belegt sind.
  - Seitenlinks nur auf existierende Seiten.
  - Keine Aussage löschen, umformulieren oder ihren Text ändern; erlaubt sind nur Zustandsänderung zu „Widerspruch“ bzw. „Veraltet“, das Anhängen von Quellen-/Seitenlinks an diese Aussagen und neue Querverweis-Aussagen.
  - Keine neuen Seiten, keine Änderungen an Titel, Aliasen, Kennungen.
  - Eine regelwidrige oder unbrauchbare LLM-Antwort wird für diese Seitengruppe verworfen (Wiki dort unverändert) und im Bericht vermerkt; die Seiten bleiben für den nächsten Lauf vorgemerkt.
- Jeder LLM-Aufruf bekommt den aktuellen Inhalt von `wiki/SCHEMA.md` (Regeln, epistemische Zustände) mit.
- Format der Markierungen, Links und Querverweis-Aussagen wie in `wiki/README.md` (PROJ-129); ein neues Frontmatter-Feld (`merged_ids`) wird dort dokumentiert.

### Lint-Bericht `wiki/LINT.md`
- Vom Dienst gepflegt, jeder Lauf überschreibt die Datei; die Historie liegt in Git. Lesbar in PROJ-131 für `haushalt`/`admin`.
- Sprache: Wiki-Sprache (Standard Deutsch). Seiten werden mit Titel und Seitenlink genannt, Quellen mit Quellenlink und Titel.
- Inhalt:
  - Zeitpunkt, Dauer, Status des Laufs (vollständig / LLM-Teil abgebrochen mit Grund / LLM-Teil übersprungen wegen Neuaufbau), Rückstand des LLM-Teils
  - **Automatisch behoben:** je Art die Anzahl und die betroffenen Seiten (kaputte Seitenlinks, entfernte Quellenlinks, entfallene Aussagen, gelöschte leere Seiten, Index-Korrekturen, Zusammenführungen per Kennung mit beiden Seiten und der Kennungsart)
  - **Markiert:** neu gefundene Widersprüche und veraltete Aussagen (beide Seiten, beide Quellen), ergänzte Querverweise
  - **Zu prüfen:**
    - Dubletten-Verdacht ohne gemeinsame Kennung (ähnliche Namen bzw. Aliase, gleicher Typ): beide Seiten und je Seite die Quellen, die sie belegen — als Ansatzpunkt für eine Korrektur in der Quell-Markdown
    - verwaiste Seiten ohne möglichen Querverweis
    - Seiten mit ungültigem Frontmatter, Aussagen ohne Quellenlink
    - verworfene LLM-Antworten (Seitengruppe, Grund)
- Ein Dubletten-Verdacht erscheint jede Nacht wieder, solange beide Seiten bestehen. Es gibt keine Möglichkeit, ihn im Wiki zu „quittieren“; aufgelöst wird er durch Korrektur in der Quelle (die Aussagen wandern beim erneuten Ingest auf die richtige Seite, die leere Seite löscht der nächste Lint).
- Der Bericht selbst gilt nicht als Wiki-Seite (kein Index-Eintrag, wird nicht geprüft).

### Commits und Nebenläufigkeit
- Alle Lint-Änderungen als Commits des Pipeline-Autors mit Präfix `wiki-lint:`: ein Commit für den mechanischen Teil (inkl. `LINT.md`, falls der LLM-Teil nicht folgt), ein Commit je geprüfter Seitengruppe im LLM-Teil, zum Schluss ein Commit für `LINT.md`.
- Jeder Commit wirkt ganz oder gar nicht (keine halb geschriebenen Seiten, auch bei Absturz).
- Schreibvorgänge des Lints sind mit denen des Ingests serialisiert. Der Lint wendet seine Änderungen auf den aktuellen Stand der Seiten an; eine Ingest-Änderung, die während des Lints entsteht, geht nicht verloren. Ist eine Seite seit der Prüfung durch den Ingest so verändert, dass die Lint-Änderung nicht mehr passt (z. B. Aussage entfernt), entfällt diese Lint-Änderung, und die Seite bleibt vorgemerkt.
- Der Lint ändert nur Dateien unter `wiki/`; `SCHEMA.md` und `README.md` (außer der Dokumentation von `merged_ids`) fasst er nie an, Quell-Markdowns nie.

### Fehler
- **LLM-Gateway bzw. LLM nicht erreichbar oder Zeitüberschreitung:** Der LLM-Teil bricht ab, Warnung ins Log, Vermerk im Bericht; der nächste Lauf macht weiter. Der mechanische Teil ist davon nicht betroffen.
- **`SCHEMA.md` leer oder nicht lesbar:** LLM-Teil pausiert (Vermerk im Bericht, Warnung im Log), mechanischer Teil läuft.
- **Repo/NAS oder Register nicht erreichbar:** kein Lauf bzw. Abbruch ohne Teil-Commit, Warnung ins Log, Healthcheck „unhealthy“ mit Grund; der nächste geplante Lauf bzw. ein Einzel-Anstoß versucht es erneut.
- **Absturz/Neustart während eines Laufs:** keine halben Commits; bereits committete Seitengruppen bleiben, der Rest bleibt vorgemerkt.

### Zugriff
- Kein Nutzerzugriff in diesem Feature. `LINT.md` und das Wiki lesen `haushalt`/`admin` über PROJ-131; `guest` nie.
- Interne Schnittstelle (Einzel-Anstoß, Status des letzten Laufs) nur im Docker-Netz, keine nginx-Route.

## Außerhalb des Umfangs
- Dubletten ohne gemeinsame harte Kennung zusammenführen (nur Verdacht im Bericht; Korrektur in der Quelle)
- Jede Steuerdatei für Menschen im Wiki (z. B. bestätigte oder abgelehnte Zusammenführungen); Hand-Änderungen am Wiki werden nicht beachtet
- Widersprüche auflösen, Aussagen löschen oder umformulieren
- Prüfpunkte der `SCHEMA.md`-Vorlage: „fehlende Seiten“ (häufig erwähnte Entität ohne eigene Seite), „inkonsistente Begriffe“, „veraltete Synthesen“, „Quellenlücken“
- Änderungen an PROJ-129 (der Ingest findet die verbleibende Seite bereits über Kennung und Aliase)
- Anzeige des Berichts in der WebApp (PROJ-131) oder in der ETL-Status-Ansicht (PROJ-122); Benachrichtigungen per Chat, Mail oder Push
- Cloud-LLM: der Lint läuft ausschließlich lokal
- Prüfung der Quell-Markdowns selbst (Abgleich Quellen ↔ Quelle der Wahrheit ist PROJ-120)

## Akzeptanzkriterien

### Ablauf und Zeitplan
- [ ] AK-1: Angenommen die Startzeit ist auf 00:30 konfiguriert und die (simulierte) Uhr erreicht 00:30, wenn der Dienst läuft, dann startet ein Lauf mit dem mechanischen Teil, gefolgt vom LLM-Teil.
- [ ] AK-2: Angenommen ein Lint läuft, wenn die nächste geplante Startzeit erreicht ist oder ein Einzel-Anstoß kommt, dann startet kein zweiter Lauf.
- [ ] AK-3: Angenommen ein Einzel-Anstoß über die interne Schnittstelle außerhalb der Startzeit, wenn er eingeht, dann läuft ein Lint (wahlweise nur der mechanische Teil).
- [ ] AK-4: Angenommen ein Wiki mit 10 Seiten, von denen seit dem letzten Lint 2 geändert wurden, wenn der LLM-Teil läuft, dann bekommt der LLM-Mock nur Seitengruppen, die diese 2 Seiten enthalten (mit ihren verlinkten bzw. quellengleichen Seiten), und keine Gruppe ohne geänderte Seite.
- [ ] AK-5: Angenommen das Zeitbudget reicht nur für einen Teil der vorgemerkten Seiten, wenn das Budget abläuft, dann wird die laufende Seitengruppe zu Ende geprüft, keine neue begonnen, der Bericht nennt den Rückstand, und der nächste Lauf prüft die restlichen Seiten.
- [ ] AK-6: Angenommen ein Neuaufbau ab `wiki` läuft, wenn der Lint startet, dann läuft nur der mechanische Teil, der LLM-Mock wird nicht aufgerufen, der Bericht vermerkt „übersprungen wegen Neuaufbau“, und die geänderten Seiten bleiben vorgemerkt.
- [ ] AK-7: Angenommen der erste Lauf überhaupt, wenn der LLM-Teil läuft, dann gelten alle Seiten als vorgemerkt.

### Klasse 1: Mechanische Reparaturen
- [ ] AK-8: Angenommen Seite A verlinkt eine nicht existierende Seiten-ID, wenn der mechanische Teil läuft, dann steht an der Stelle der Linktext als Klartext, kein Link, und der Bericht nennt Seite A.
- [ ] AK-9: Angenommen eine Aussage mit Quellenlinks auf Quelle Q1 (existiert) und Q2 (im Register unbekannt) und eine Aussage nur mit Link auf Q3 (`deleted`), wenn der mechanische Teil läuft, dann trägt die erste Aussage nur noch den Link auf Q1, die zweite Aussage ist entfernt, und Q2/Q3 stehen in keinem `sources` mehr.
- [ ] AK-10: Angenommen eine Seite, deren Frontmatter-`sources` nicht zu den Quellenlinks ihrer Aussagen passt, wenn der mechanische Teil läuft, dann entspricht `sources` genau den Quellenlinks der Aussagen.
- [ ] AK-11: Angenommen eine Index-Seite mit einem Eintrag für eine nicht mehr existierende Seite, ohne Eintrag für eine existierende Seite und mit veraltetem Titel, wenn der mechanische Teil läuft, dann listet der Index genau die existierenden Seiten des Typs mit aktuellem Titel; die Startseite ist ebenso konsistent.
- [ ] AK-12: Angenommen eine Seite ohne Aussagen, auf die Seite B verlinkt, wenn der mechanische Teil läuft, dann ist die leere Seite gelöscht, aus dem Index entfernt, und der Link auf Seite B ist Klartext.
- [ ] AK-13: Angenommen zwei Wertpapierseiten mit derselben ISIN (Seite X mit 5 Quellen, Seite Y mit 2 Quellen), Seite Z verlinkt Y, wenn der mechanische Teil läuft, dann existiert nur noch X; X enthält alle Aussagen und Quellenlinks von X und Y, die Aliase beider Seiten und den Titel von Y als Alias, `merged_ids` von X enthält die ID von Y, der Link auf Z zeigt auf X, und der LLM-Mock wurde dafür nicht aufgerufen.
- [ ] AK-14: Angenommen zwei Seiten mit gleicher Kennung und gleicher Quellenzahl, wenn sie zusammengeführt werden, dann bleibt die ältere Seite.
- [ ] AK-15: Angenommen eine Kontoseite und eine Organisationsseite mit derselben Kennung, wenn der mechanische Teil läuft, dann werden sie nicht zusammengeführt.
- [ ] AK-16: Angenommen drei Seiten desselben Typs mit derselben Kennung, wenn der mechanische Teil läuft, dann bleibt genau eine, und ihre `merged_ids` enthalten beide aufgelösten IDs; ist eine der aufgelösten Seiten selbst schon Ziel einer früheren Zusammenführung, wandern deren `merged_ids` mit.
- [ ] AK-17: Angenommen eine Seite verlinkt eine ID, die in `merged_ids` einer anderen Seite steht, wenn der mechanische Teil läuft, dann zeigt der Link auf die Seite mit dieser `merged_ids`.
- [ ] AK-18: Angenommen nach einer Zusammenführung von Y in X wird eine Quelle mit derselben Kennung eingespielt (PROJ-129, LLM-Mock), wenn der Ingest läuft, dann ergänzt er X und legt keine neue Seite an.
- [ ] AK-19: Angenommen eine Seite mit ungültigem Frontmatter und eine Seite mit einer Aussage ohne Quellenlink, wenn der mechanische Teil läuft, dann sind beide Dateien unverändert, und beide stehen im Bericht unter „Zu prüfen“.
- [ ] AK-20: Angenommen ein Wiki mit 20.000 Seiten (generierte Testdaten), wenn der mechanische Teil läuft, dann ist er in höchstens 10 Minuten fertig.

### Klasse 2: LLM-gestützte Prüfung
- [ ] AK-21: Angenommen Seite „Vertrag Strom“ mit „Kündigungsfrist 3 Monate“ (Quelle A) und Seite „Stadtwerke“ mit „Kündigungsfrist 1 Monat“ (Quelle B), beide teilen eine Quelle, wenn der LLM-Mock einen Widerspruch meldet, dann sind beide Aussagen als „Widerspruch“ markiert, jede trägt zusätzlich den Quellenlink der Gegenaussage und einen Seitenlink auf die andere Seite, und keine Aussage ist entfernt oder im Text verändert.
- [ ] AK-22: Angenommen zwei datierte Aussagen auf verschiedenen Seiten (12.2025: 30 €, Quelle A; 01.2026: 35 €, Quelle B), wenn der LLM-Mock „veraltet“ meldet, dann ist die Aussage aus A als „Veraltet“ mit Verweis auf die Aussage aus B markiert, und beide bleiben stehen.
- [ ] AK-23: Angenommen zwei Seiten mit gemeinsamer Quelle Q und ohne gegenseitigen Link, wenn der LLM-Mock einen Querverweis vorschlägt, dann trägt jede Seite (bzw. die vorgeschlagene Seite) einen Querverweis auf die andere mit Quellenlink auf Q.
- [ ] AK-24: Angenommen der LLM-Mock schlägt einen Querverweis zwischen zwei Seiten ohne gemeinsame Quelle vor, wenn der Dienst die Antwort prüft, dann wird er nicht geschrieben, und der Bericht vermerkt die verworfene Antwort.
- [ ] AK-25: Angenommen eine verwaiste Seite, die mit einer anderen Seite eine Quelle teilt, wenn der LLM-Teil läuft und der LLM-Mock den Querverweis liefert, dann ist sie danach von dieser Seite verlinkt; teilt sie mit keiner Seite eine Quelle, bleibt sie unverändert und steht im Bericht unter „Zu prüfen“.
- [ ] AK-26: Angenommen der LLM-Mock liefert für eine Seitengruppe (a) einen Quellenlink auf eine Quelle, die auf keiner Seite der Gruppe belegt ist, (b) das Löschen oder Umformulieren einer Aussage, (c) eine neue Seite oder (d) eine Änderung an Titel/Aliasen, wenn der Dienst die Antwort prüft, dann wird für diese Gruppe nichts geschrieben, der Bericht vermerkt Gruppe und Grund, und die Seiten bleiben vorgemerkt.
- [ ] AK-27: Angenommen der LLM-Mock antwortet mit ungültigem Format, wenn der Dienst die Antwort prüft, dann wird nichts geschrieben, und der Bericht vermerkt die Gruppe.
- [ ] AK-28: Angenommen zwei Aussagen sind bereits als „Widerspruch“ zueinander markiert, wenn der LLM-Mock denselben Widerspruch erneut meldet, dann ändert sich die Seite nicht, und der Bericht führt ihn nicht als neu.
- [ ] AK-29: Angenommen jeder LLM-Aufruf des Lints, wenn man ihn am Gateway-Mock prüft, dann trägt er Hintergrund-Priorität, abgeschaltetes Thinking, eine Zeitgrenze und den aktuellen Inhalt von `wiki/SCHEMA.md`.

### Bericht
- [ ] AK-30: Angenommen ein Lauf mit je einem Fall jeder Art aus Klasse 1, 2 und 3, wenn er fertig ist, dann enthält `wiki/LINT.md` Zeitpunkt, Dauer, Status, Rückstand und die Abschnitte „Automatisch behoben“, „Markiert“ und „Zu prüfen“ mit jedem Fall, betroffenen Seiten (Titel + Seitenlink) und Anzahlen.
- [ ] AK-31: Angenommen zwei Organisationsseiten „Stadtwerke Musterstadt GmbH“ und „SWM“ ohne gemeinsame Kennung, wenn der Lint läuft, dann sind beide unverändert, und der Bericht nennt unter „Zu prüfen“ beide Seiten mit den Quellen (Quellenlink + Titel), die jede Seite belegen.
- [ ] AK-32: Angenommen ein Dubletten-Verdacht aus AK-31, wenn die Quelle der Seite „SWM“ korrigiert und erneut eingespielt wird (Mock: Aussagen landen auf „Stadtwerke Musterstadt GmbH“) und der Lint danach läuft, dann ist „SWM“ als leere Seite gelöscht, und der Verdacht erscheint nicht mehr im Bericht.
- [ ] AK-33: Angenommen die Wiki-Sprache ist auf Englisch konfiguriert, wenn ein Lauf fertig ist, dann ist `LINT.md` auf Englisch, und der LLM-Mock bekam die Anweisung, Markierungen auf Englisch zu schreiben.
- [ ] AK-34: Angenommen ein Lauf, wenn er fertig ist, dann ist `LINT.md` in keiner Index-Seite verlinkt und wird vom nächsten Lauf nicht als Wiki-Seite geprüft.
- [ ] AK-35: Angenommen ein abgeschlossener Lauf, wenn man den Status-Endpunkt abfragt, dann liefert er Zeitpunkt, Status und Anzahlen des letzten Laufs.

### Commits und Nebenläufigkeit
- [ ] AK-36: Angenommen ein Lauf mit Reparaturen im mechanischen Teil und zwei geänderten Seitengruppen, wenn er fertig ist, dann gibt es einen Commit für den mechanischen Teil, je einen für jede geänderte Seitengruppe und einen für `LINT.md`, alle unter dem Pipeline-Autor mit Präfix `wiki-lint:`, und nur Dateien unter `wiki/` sind geändert.
- [ ] AK-37: Angenommen der Lint und ein Ingest ändern zeitgleich dieselbe Seite, wenn beide fertig sind, dann enthält die Seite die Änderungen beider, und jeder Commit enthält nur seine eigenen Änderungen.
- [ ] AK-38: Angenommen der LLM-Teil hat eine Aussage als Widerspruch markieren wollen, die ein Ingest inzwischen entfernt hat, wenn der Lint schreibt, dann entfällt diese Markierung, die übrigen Änderungen werden geschrieben, und die Seite bleibt vorgemerkt.
- [ ] AK-39: Angenommen der Lint bricht beim Schreiben einer Seitengruppe ab (Absturz), wenn der Dienst neu startet, dann gibt es keinen Teil-Commit, bereits committete Gruppen bleiben, und die übrigen Seiten sind weiterhin vorgemerkt.
- [ ] AK-40: Angenommen ein Lauf, wenn man das Repo prüft, dann sind `wiki/SCHEMA.md` und alle Quell-Markdowns unverändert; `wiki/README.md` enthält die Beschreibung von `merged_ids`.

### Fehler
- [ ] AK-41: Angenommen das LLM-Gateway ist nicht erreichbar, wenn der Lint läuft, dann ist der mechanische Teil vollständig ausgeführt und committet, der LLM-Teil bricht ab, eine Warnung steht im Log, der Bericht vermerkt den Abbruch, und die Seiten bleiben vorgemerkt.
- [ ] AK-42: Angenommen `wiki/SCHEMA.md` ist leer, wenn der Lint läuft, dann läuft der mechanische Teil, der LLM-Mock wird nicht aufgerufen, und der Bericht vermerkt den Grund.
- [ ] AK-43: Angenommen Repo bzw. Register sind nicht erreichbar, wenn der Lint starten will, dann gibt es keinen Commit, eine Warnung steht im Log, und der Healthcheck meldet „unhealthy“ mit Grund; nach Rückkehr läuft der nächste Lauf normal.
- [ ] AK-44: Angenommen die interne Schnittstelle, wenn man sie von außerhalb des Docker-Netzes (über nginx) aufrufen will, dann ist sie nicht erreichbar.

### Live-Tests nach Deploy
- [ ] AK-45 (Live-Test nach Deploy): Nach dem ersten nächtlichen Lauf auf dem echten Wiki prüft der Mensch `LINT.md` und eine Stichprobe von mindestens 10 markierten Widersprüchen bzw. Querverweisen auf Plausibilität sowie alle Zusammenführungen per Kennung.
- [ ] AK-46 (Live-Test nach Deploy): Nach dem nächtlichen Lauf findet eine Prüfung aller Seitenlinks und Quellenlinks im Wiki 0 kaputte Links (PRD-Ziel „Wiki-Qualität“).
- [ ] AK-47 (Live-Test nach Deploy): Der Lint verlängert den nächtlichen Bestands-Ingest nicht spürbar und verlangsamt den Chat nicht (Vergleich wie bei PROJ-125/129).

## Edge Cases
- EC-1: Eine Seite wird während des Lints vom Ingest neu angelegt → sie wird für den nächsten Lauf vorgemerkt; der mechanische Teil desselben Laufs darf sie auslassen.
- EC-2: Eine Seite verliert durch das Entfernen unbekannter Quellenlinks alle Aussagen → sie wird im selben Lauf als leere Seite gelöscht.
- EC-3: Die Zusammenführung per Kennung ergibt zwei inhaltsgleiche Aussagen aus verschiedenen Quellen → sie dürfen zu einer Aussage mit allen Quellenlinks zusammengefasst werden; unterschiedliche Aussagen bleiben getrennt (ein Widerspruch wird ggf. vom LLM-Teil markiert).
- EC-4: Eine Kennung wurde falsch an eine Seite übernommen und führt zu einer falschen Zusammenführung → Korrektur in der Quelle; beim erneuten Ingest werden deren Aussagen neu abgeleitet, und bei Bedarf hilft ein Neuaufbau ab `wiki`. Der Bericht nennt jede Zusammenführung mit Kennungsart, damit sie nachvollziehbar ist.
- EC-5: Ein Mensch ändert oder löscht `LINT.md` → die Änderung wird committet (PROJ-129) und beim nächsten Lauf überschrieben.
- EC-6: Ein Mensch löscht eine Wiki-Seite von Hand → Links auf sie werden beim nächsten Lauf zu Klartext; ein späterer Ingest darf sie neu anlegen.
- EC-7: Ein Widerspruch betrifft mehr als zwei Seiten → alle beteiligten Aussagen werden markiert, jede mit Links auf die Gegenaussagen.
- EC-8: Der Bestands-Ingest läuft parallel im Nachtfenster und ändert laufend Seiten → Lint-Schreibvorgänge sind serialisiert; die geänderten Seiten werden für den nächsten Lauf vorgemerkt.
- EC-9: Leeres Wiki (nur Struktur, nach Neuaufbau-Reset) → Lauf ohne Änderungen, Bericht „nichts zu tun“.
- EC-10: Container-Neustart zur geplanten Startzeit → der Lauf wird nicht nachgeholt, wenn die Startzeit verpasst ist; der nächste geplante Lauf oder ein Einzel-Anstoß übernimmt (der Rückstand bleibt vorgemerkt).

## Technische Anforderungen
- Testbar ohne GPU und ohne Produktivsysteme: LLM-Gateway als Mock, temporäres Git-Repo mit Test-Wiki, Wegwerf-Postgres/Redis.
- Ausschließlich lokales LLM über `alice-llm-gateway` mit Hintergrund-Priorität und `enable_thinking=false`; keine Cloud-Aufrufe.
- Konfigurierbar: Startzeit (Standard 00:30), Zeitbudget LLM-Teil (Standard 30 min), Zeitgrenze je LLM-Aufruf, Wiki-Sprache (dieselbe wie PROJ-129). Neue Variablen nur als Platzhalter in `.env.example`.
- Mechanischer Teil: ≤ 10 min für 20.000 Seiten.
- Schreibweg ins Repo wie PROJ-129 (keine konkurrierenden Git-Schreiber, keine Teil-Commits).
- Interne Schnittstelle nur im Docker-Netz, keine nginx-Route.
- Keine echten Namen, Adressen, Kontonummern, ISINs aus dem Haushalt im Code oder in Testdaten.

## Offene Fragen
- Keine

## Product Decisions
- Drei Klassen: mechanische Reparaturen ohne LLM automatisch; LLM-gestützt nur markieren/ergänzen (Widerspruch, Veraltet, Querverweise); alles mit inhaltlicher Entscheidung nur melden. Entspricht der Regel „keine stillen inhaltlichen Reparaturen“ aus der `SCHEMA.md`-Vorlage (2026-12-02)
- Menschliche Korrekturen nur in der Quell-Markdown, nie im Wiki: keine Steuerdatei für bestätigte/abgelehnte Zusammenführungen. Dubletten entstehen aus der Zuordnung beim Ingest; der Bericht nennt je Dubletten-Verdacht die Quellen beider Seiten als Ansatzpunkt für die Korrektur in der Quelle; danach wandern die Aussagen beim erneuten Ingest, und der Lint löscht die leere Seite. Das hält auch einen Neuaufbau aus (2026-12-02)
- Automatische Zusammenführung nur bei gleicher harter Kennung und gleichem Seitentyp, ohne LLM: dieselbe Regel, die der Ingest selbst anwendet, also keine inhaltliche Entscheidung; ähnliche Namen allein sind zu unsicher (Beispiel zwei Stadtwerke, PROJ-129 EC-2) (2026-12-02)
- Verbleibende Seite = meiste Quellen, sonst älteste; aufgelöste Seiten-IDs bleiben als `merged_ids` auflösbar, damit Links von außen (Chat-Verläufe, Lesezeichen, PROJ-131/132) nicht brechen (2026-12-02)
- Bericht als `wiki/LINT.md`, je Lauf überschrieben, Historie in Git, lesbar über PROJ-131; keine eigene Oberfläche, keine Anzeige in PROJ-122, keine Benachrichtigung (2026-12-02)
- Mechanischer Teil jede Nacht über das ganze Wiki (Standard 00:30); LLM-Teil inkrementell (geänderte Seiten + Nachbarn) mit Zeitbudget (Standard 30 min) und Fortsetzung in der nächsten Nacht: „alles gegen alles“ ist bei Tausenden Seiten nicht machbar, die GPU teilt sich der Lint mit Bestands-Ingest und Chat (2026-12-02)
- Während eines Neuaufbaus ab `wiki` nur der mechanische Teil: Widerspruchssuche in einem halb aufgebauten Wiki ist verschwendete GPU-Zeit (2026-12-02)
- Belegregeln wie im Ingest: Quellenlinks nur auf in der Seitengruppe belegte Quellen; Querverweise nur zwischen Seiten mit gemeinsamer Quelle, belegt mit dieser Quelle; nie löschen, umformulieren, Seiten anlegen; verwaiste Seiten ohne gemeinsame Quelle bleiben stehen und werden gemeldet (2026-12-02)
- Kaputte Seiten (ungültiges Frontmatter, Aussagen ohne Quellenlink) nur melden, nicht reparieren — wie im Ingest (2026-12-02)
- Commits: einer für den mechanischen Teil, einer je Seitengruppe im LLM-Teil, einer für den Bericht; Präfix `wiki-lint:`; serialisiert mit dem Ingest (2026-12-02)
- Nicht im Umfang: „fehlende Seiten“, „inkonsistente Begriffe“, „veraltete Synthesen“, „Quellenlücken“ aus der Vorlage; Benachrichtigungen; Cloud-LLM (2026-12-02)
