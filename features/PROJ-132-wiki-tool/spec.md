# PROJ-132: Wiki-Tool für den Agenten

**Erstellt:** 2026-12-03
**Phase:** 4.3

<!-- Der Status steht nur in features/INDEX.md. Diese Datei schreibt nur der Mensch (/write-spec, /refine). -->

## Abhängigkeiten
- Benötigt: PROJ-129 (Wiki-Ingest) — Wiki-Ordner `wiki/` im Repo der Quelle der Wahrheit, Seiten-Frontmatter (`type`, `id`, `title`, `aliases`, `sources`, `idents`), Aussagen mit maschinenlesbarem Zustand (`state`, `date`, `by`), Quellenlinks `src:<quell-id>`, Seitenlinks `page:<seiten-id>`, Stufe `wiki` im Register. Maßgeblich ist das Format in `wiki/README.md`.
- Benötigt: PROJ-130 (Wiki-Lint) — zusammengeführte Seiten-IDs (`merged_ids`)
- Benötigt: PROJ-131 (Wiki-Ansicht) — Wiki-Suche (Titel, Aliase, Kennungen inkl. Normalisierung/Hash, Volltext), Seitenauflösung inkl. `merged_ids`, „Verlinkt von“, verlinkbare URLs `/wiki/<seiten-id>`
- Benötigt: PROJ-128 (Such-Tools als Service) — Detail-Tool nach Quell-`id` (zum Folgen von Quellenlinks), Muster für Rechteprüfung, Fehler und Anbindung an `alice-chat-stream`
- Benötigt: PROJ-121 (Rollenmodell Haushalt) — Wiki nur für `admin` und `haushalt`
- Ändert: `alice-chat-stream` — bietet dem LLM die Wiki-Tools an
- Grundlage für: PROJ-133 (Spike, Prototypen mit den produktiven Tools), PROJ-134 (Agent-Kern), PROJ-135 (Agent-Schritte im Chat)

## Überblick
PROJ-132 gibt Alice zwei Werkzeuge, mit denen das LLM das LLM-Wiki nutzt, zusätzlich zur Archivsuche (RAG und strukturierte Abfragen) aus PROJ-128:

1. **`wiki_search`** — findet Wiki-Seiten über Titel, Aliase, Kennungen und Volltext oder listet alle Seiten eines Typs
2. **`wiki_read_page`** — liest eine Wiki-Seite über ihre Seiten-ID: Kopf, Abschnitte mit Aussagen samt epistemischem Zustand und Quell-IDs, Seitenlinks, „Verlinkt von“

Links folgen: Seitenlinks über einen weiteren Aufruf von `wiki_read_page`, Quellenlinks über das bestehende Detail-Tool aus PROJ-128 mit der Quell-`id`. Ein eigenes Quellen-Tool gibt es nicht.

Mit dem Deploy bietet der heutige Chat (`alice-chat-stream`) die Tools in seiner Tool-Schleife an, wie die Archiv-Tools aus PROJ-128. Die Tools sind unabhängig vom Chat gebaut, sodass der Spike (PROJ-133) und der Agent (PROJ-134) sie unverändert übernehmen.

Getestet wird mit einem temporären Git-Repo mit Test-Wiki, Wegwerf-Postgres/Redis (Register mit Stufe `wiki`), PROJ-128 bzw. einem Mock davon und einem gemockten LLM für die Chat-Anbindung.

## User Stories
- Als Haushaltsmitglied möchte ich Alice nach Zusammenhängen fragen („Welche Verträge haben wir bei den Stadtwerken?“, „Was weißt du über unser Depot bei Bank X?“), und Alice antwortet aus der zusammengefassten Wiki-Seite statt aus zehn einzelnen Rechnungen.
- Als Haushaltsmitglied möchte ich, dass Alice Vermutungen, offene Fragen und Widersprüche aus dem Wiki als solche benennt und nicht als Fakt ausgibt.
- Als Haushaltsmitglied möchte ich fragen können, wie sich etwas entwickelt hat („Was hat der Stromvertrag früher gekostet?“), und Alice kennt den aktuellen und den früheren Stand.
- Als Haushaltsmitglied möchte ich in der WebApp aus Alices Antwort per Link direkt zur Wiki-Seite springen, um die Aussage nachzulesen.
- Als Haushaltsmitglied möchte ich, dass Alice eine Wiki-Aussage bei Bedarf in der Originalquelle prüft und exakte Zahlen aus den strukturierten Daten nimmt, nicht aus der Zusammenfassung.
- Als Haushaltsmitglied möchte ich hören, wenn das Wiki noch nicht vollständig aufgebaut oder gerade nicht erreichbar ist, statt dass Alice behauptet, es gäbe nichts.
- Als Gast möchte ich keine Inhalte aus dem Wiki erhalten (Datenschutz des Haushalts).
- Als Entwickler von PROJ-133/134 möchte ich die Wiki-Tools ohne Änderung in einem neuen Agenten verwenden.

## Fachliches Modell

### Zugriff
- Beide Tools stehen nur den Rollen `admin` und `haushalt` zur Verfügung (PROJ-121), geprüft wie in PROJ-128: Rolle bei jedem Aufruf frisch aus der Nutzertabelle, nicht aus dem JWT; schlägt die Prüfung fehl (DB-Fehler, Nutzer inaktiv), wird der Zugriff verweigert.
- `guest`: Die Wiki-Tools werden dem LLM gar nicht angeboten. Ein direkter Aufruf liefert `access_denied` ohne Inhalte. Ein nicht erkannter Sprecher bei Sprache gilt wie bisher als `guest`.
- Ein gemeinsames Wiki ohne gefilterte Sichten.
- Nur lesen: Die Tools lesen ausschließlich Dateien unter `wiki/` (und das Register für den Rückstand) und schreiben nichts.

### `wiki_search`
- **Eingabe:** Suchbegriff (optional), Seitentyp (optional: Personen, Organisationen, Verträge, Konten/Depots, Wertpapiere, Orte, Themen), `limit` (1–50, Standard 10).
- **Mit Suchbegriff:** dieselbe Suche wie die Wiki-Ansicht (PROJ-131): Titel, Aliase (auch in Originalschrift), Kennungen (ISIN, WKN, Vertrags-, Kunden-, Konto-/Depotnummer, IBAN — eine vollständig eingegebene IBAN bzw. Konto-/Depotnummer findet die Seite auch, wenn sie in `idents` nur als Hash steht; Leerzeichen spielen keine Rolle) und Volltext. Groß-/Kleinschreibung egal. Mindestlänge des Suchbegriffs 2 Zeichen.
- **Mehrere Wörter, Rangfolge, Teiltreffer:** wie PROJ-131 (Abschnitt „Suche“): jedes Wort muss vorkommen, Reihenfolge egal, verteilt über Titel, Aliase, Kennungen und Volltext; Rangfolge exakte Wortfolge in Titel/Alias/Kennung → alle Wörter in Titel/Alias/Kennung → Volltext. Enthält keine Seite alle Wörter, liefert das Tool Teiltreffer (mindestens die Hälfte der Wörter, sortiert nach Anzahl gefundener Wörter) mit einem Merker im Ergebnis, dass es Teiltreffer sind, und je Treffer den gefundenen und fehlenden Wörtern. Bei einem einzelnen Wort keine Teiltreffer.
- **Ohne Suchbegriff, mit Seitentyp:** alle Seiten des Typs alphabetisch nach Titel, mit der exakten Gesamtzahl.
- **Ohne Suchbegriff und ohne Seitentyp:** verständlicher Fehler (mindestens eins von beiden ist nötig).
- **Treffer:** Seiten-ID, Seitentyp, Titel, Aliase (gekürzt), Anzahl der Quellen, kurzer Textausschnitt (bei Volltext-Treffern mit der Fundstelle), URL `/wiki/<seiten-id>`.
- Gibt es mehr Treffer als `limit`, steht `more_available` im Ergebnis. `limit` außerhalb der Spanne wird nicht still verändert, sondern ist ein Fehler.
- Keine semantische Suche, keine Tippfehler-Toleranz (das Wiki liegt nicht im RAG-Index).

### `wiki_read_page`
- **Eingabe:** Seiten-ID, optional ein Abschnitt (Überschrift aus der Abschnittsliste).
- **Zusammengeführte Seiten-ID** (`merged_ids`, PROJ-130): liefert die verbleibende Seite mit dem Hinweis auf die Zusammenführung und ihrer Seiten-ID.
- **Kopf (immer):** Seiten-ID, Seitentyp, Titel, Aliase, Kennungen in lesbarer Form (soweit nicht nur als Hash gespeichert), Anzahl der Quellen, URL `/wiki/<seiten-id>`, Liste aller Abschnitte mit Anzahl der Aussagen.
- **Aussagen:** je Abschnitt in der Reihenfolge der Seite. Jede Aussage mit Text (ohne Markdown-Link-Syntax), Zustand, Quell-IDs; bei `outdated` zusätzlich Datum und Verweis auf die neuere Aussage (`by`), sofern vorhanden. Der rohe maschinenlesbare Kommentar wird nicht ausgeliefert.
- **Zustände:** `fact`, `synthesis`, `interpretation`, `hypothesis`, `open_question`, `contradiction`, `outdated` (Namen wie in `wiki/README.md`). Fehlt der Kommentar einer Aussage oder ist er unlesbar, gilt sie als `fact` (wie PROJ-131).
- **Veraltete Aussagen** werden mitgeliefert und sind als `outdated` gekennzeichnet, damit Fragen nach der Entwicklung beantwortbar sind.
- **Text außerhalb von Aussagen** (z. B. Einleitung, Kurzfassung) wird als Text des Abschnitts geliefert.
- **Seitenlinks:** je Link Ziel-Seiten-ID und Titel der Zielseite; Links auf zusammengeführte IDs werden auf die verbleibende Seite aufgelöst; kaputte Seitenlinks (Ziel existiert nicht) werden als solche gekennzeichnet.
- **„Verlinkt von“:** alle Seiten, die auf diese Seite verlinken, mit Seiten-ID, Typ und Titel.
- **Obergrenze:** Der Inhalt wird bis zu einer konfigurierbaren Obergrenze geliefert (Standard 8.000 Zeichen). Gekürzt wird an Aussage- bzw. Abschnittsgrenzen, nie mitten in einer Aussage. Wird gekürzt, sagt das Ergebnis es ausdrücklich und nennt die nicht gelieferten Abschnitte. Mit Abschnittsangabe wird nur dieser Abschnitt geliefert, ebenfalls bis zur Obergrenze (bei Kürzung mit Hinweis, wie viele Aussagen fehlen).
- Seitenlinks und „Verlinkt von“ sind auf je 50 Einträge begrenzt, mit `more_available`.
- Index-Seiten und die Startseite (`wiki/index.md`) sind wie normale Seiten lesbar. `wiki/SCHEMA.md`, `wiki/README.md` und `wiki/LINT.md` sind über die Tools nicht lesbar.

### Quellen folgen
- Quellenlinks werden nicht von den Wiki-Tools aufgelöst. Das LLM nutzt dafür das Detail-Tool aus PROJ-128 mit der Quell-`id` aus der Aussage. Die Tool-Beschreibung von `wiki_read_page` weist darauf hin.

### Hinweis auf Rückstand des Wikis
- Haben Quellen noch eine offene Stufe `wiki` (`pending`, `running`, `failed`), meldet jedes Ergebnis von `wiki_search` den Rückstand mit Anzahl („Wiki unvollständig, N Quellen ausstehend“). Ohne Rückstand fehlt der Hinweis.
- Leeres Wiki (keine Seiten außer Startseite/Index-Seiten oder `wiki/` fehlt): Hinweis „Wiki wird noch aufgebaut“ statt eines Fehlers.

### Tool-Beschreibungen (Anweisungen an das LLM)
Die Beschreibungen der Tools enthalten mindestens diese Regeln:
- Wiki zuerst für Fragen nach Personen, Organisationen, Verträgen, Konten/Depots, Wertpapieren, Orten und Themen; Suchbegriffe des Nutzers unverändert übernehmen.
- Das Wiki ist auf Deutsch: Suchbegriffe nie übersetzen; deutsche Begriffe und Namen so verwenden, wie der Nutzer sie nennt (fragt der Nutzer auf Englisch, den Begriff ins Deutsche übertragen). Die Spracheinstellung des Nutzers gilt für die Antwort, nicht für den Suchbegriff.
- Kurze, markante Suchbegriffe (Name, Firma, Kennung), keine ganzen Sätze.
- Bei 0 Treffern einmal mit einem kürzeren oder anderen Begriff (z. B. nur dem Firmennamen) erneut suchen, bevor auf die Archivsuche ausgewichen wird.
- Teiltreffer erst mit `wiki_read_page` prüfen, bevor sie als Antwort genutzt werden.
- Hypothesen, Interpretationen und offene Fragen nicht als Fakt ausgeben, sondern als Vermutung bzw. „unklar“ benennen; Synthesen als Ableitung kennzeichnen, wenn es für die Antwort wichtig ist.
- Bei Widersprüchen beide Angaben nennen.
- Bei veralteten Aussagen den aktuellen Wert nennen; den früheren nur bei Fragen nach der Entwicklung oder auf Nachfrage.
- Das Wiki ist eine LLM-Zusammenfassung: Für exakte Beträge, Summen und Anzahlen sind die strukturierten Abfragen aus PROJ-128 maßgeblich; wichtige Details über das Detail-Tool in der Quelle prüfen.
- Bei Rückstand und leerem oder dünnem Ergebnis den Rückstand erwähnen und auf die Archivsuche (PROJ-128) ausweichen.
- Bei `wiki_unavailable` dem Nutzer sagen, dass das Wiki gerade nicht verfügbar ist.
- Bei gekürzter Seite gezielt den passenden Abschnitt nachladen.
- In der WebApp die genutzten Wiki-Seiten als Link `[Titel](/wiki/<seiten-id>)` nennen; nur Seiten, die ein Wiki-Tool geliefert hat.

### Anbindung an den Chat
- `alice-chat-stream` bietet `admin`/`haushalt` die beiden Wiki-Tools zusätzlich zu den bestehenden Tools an; alle übrigen Tools bleiben unverändert.
- Die Tool-Ergebnisse werden wie bei PROJ-128 kompakt in der Gesprächshistorie gespeichert.
- **Wiki-Links in Antworten (WebApp):** Links der Form `/wiki/<seiten-id>` werden im Chat als normale Links gerendert und öffnen die Wiki-Ansicht (PROJ-131). Ein `/wiki/`-Link in Alices Antwort auf eine Seiten-ID, die in diesem Gespräch von keinem Wiki-Tool geliefert wurde, wird als Klartext (ohne Link) dargestellt.
- **Sprache (Voice PE):** Die gesprochene Antwort enthält keine Links bzw. URLs; ein Link wird auf seinen Linktext reduziert.
- Keine neue Darstellung von Wiki-Treffern im Chat (keine Karten, kein Vision-Panel, keine Anzeige von Tool-Schritten).
- Alices Antworten folgen der Spracheinstellung des Nutzers; Tool-Ergebnisse (deutscher Wiki-Inhalt) sind Daten und werden nicht übersetzt.

### Fehler
- **Repo/NAS nicht erreichbar bzw. Zeitüberschreitung:** eindeutiger Fehler `wiki_unavailable` mit verständlicher Meldung, nie eine leere Trefferliste.
- **Register (PostgreSQL) nicht erreichbar:** Suche und Lesen funktionieren weiter, ohne Rückstands-Hinweis, mit Hinweis „Rückstand unbekannt“. (Die Rechteprüfung braucht die Nutzertabelle; fällt sie aus, wird der Zugriff verweigert, siehe Zugriff.)
- **Unbekannte Seiten-ID:** eindeutiger Fehler „nicht gefunden“, keine Inhalte.
- **Seite mit ungültigem Frontmatter:** `wiki_read_page` liefert den Inhalt als Rohtext mit dem Hinweis „Seite fehlerhaft, wird im Prüfbericht gemeldet“; Zustände gelten dann als unbekannt (nicht als Fakt). In `wiki_search` erscheint sie mit Warnmerker.
- **Ungültige Parameter** (unbekannter Seitentyp, `limit` außerhalb 1–50, Suchbegriff zu kurz, unbekannter Abschnitt): verständlicher Fehler, der Parameter und Wert nennt (bei unbekanntem Abschnitt mit der Liste der vorhandenen Abschnitte).
- **Manipulierte Seiten-ID bzw. Pfad** (z. B. `../documents/…`): keine Datei außerhalb von `wiki/` wird gelesen, Antwort „nicht gefunden“.

## Außerhalb des Umfangs
- Schreiben, Korrigieren oder Kommentieren des Wikis durch das LLM; Ergebnisse von Gesprächen oder Cloud-Recherchen ins Wiki übernehmen
- Eigenes Tool zum Auflösen von Quellenlinks (dafür Detail-Tool aus PROJ-128)
- Kombinierte Suche über Wiki und RAG in einem Tool; mehrschrittige Planung (Agent, PROJ-134)
- Anzeige von Wiki-Treffern als Karten bzw. im Vision-Panel; Anzeige der Tool-Schritte im Chat (PROJ-135)
- Semantische Suche, Tippfehler-Toleranz, Wiki im RAG-Index
- Filter über das ganze Wiki nach Zustand („alle Widersprüche“, „alle offenen Fragen“)
- Lesen von `SCHEMA.md`, `README.md`, `LINT.md` und der Git-Historie einer Seite
- Rollengefilterte Wiki-Sichten
- Änderungen an der Wiki-Ansicht (PROJ-131) außer der gemeinsamen Nutzung von Suche und Seitenauflösung

## Akzeptanzkriterien

### Zugriff
- [ ] AK-1: Angenommen ein Chat-Aufruf eines Nutzers mit Rolle `haushalt` bzw. `admin`, wenn `alice-chat-stream` die Tools an das (gemockte) LLM übergibt, dann sind `wiki_search` und `wiki_read_page` dabei, zusätzlich zu den bestehenden Tools.
- [ ] AK-2: Angenommen ein Chat-Aufruf eines `guest` (auch: nicht erkannter Sprecher bei Sprache), wenn die Tools übergeben werden, dann sind die Wiki-Tools nicht dabei; ein direkter Aufruf eines Wiki-Tools mit `guest`-Kontext liefert `access_denied` ohne Inhalte.
- [ ] AK-3: Angenommen ein Nutzer, dessen Rolle in der Nutzertabelle nach Ausstellung des JWT auf `guest` geändert wurde, wenn er ein Wiki-Tool aufruft, dann liefert es `access_denied`; ist die Nutzertabelle nicht erreichbar, ebenfalls `access_denied`.
- [ ] AK-4: Angenommen ein Test-Wiki, wenn beide Tools mehrfach mit verschiedenen Parametern aufgerufen werden, dann ist kein Commit entstanden und keine Datei im Repo verändert.

### `wiki_search`
- [ ] AK-5: Angenommen ein Test-Wiki mit einer Seite „Stadtwerke Musterstadt GmbH“ (Alias „SWM“), wenn `wiki_search` mit „swm“ aufgerufen wird, dann enthält das Ergebnis die Seite mit Seiten-ID, Typ, Titel, Aliasen, Anzahl der Quellen, Ausschnitt und URL `/wiki/<seiten-id>`.
- [ ] AK-6: Angenommen eine Seite mit Alias „华为技术有限公司“, wenn „华为“ gesucht wird, dann wird sie gefunden.
- [ ] AK-7: Angenommen eine Wertpapierseite mit ISIN in `idents` und eine Kontoseite, deren IBAN in `idents` nur als Hash steht, wenn die ISIN bzw. die vollständige IBAN (mit oder ohne Leerzeichen) gesucht wird, dann wird jeweils die richtige Seite gefunden.
- [ ] AK-8: Angenommen ein Suchbegriff, der in Seite A im Titel und in Seite B nur im Fließtext steht, wenn gesucht wird, dann steht A vor B, und der Ausschnitt von B enthält die Fundstelle.
- [ ] AK-9: Angenommen dieselben Suchbegriffe, wenn sie über `wiki_search` und über die Suche der Wiki-Ansicht (PROJ-131) gesucht werden, dann liefern beide dieselben Seiten in derselben Reihenfolge.
- [ ] AK-10: Angenommen ein Test-Wiki mit 12 Vertragsseiten, wenn `wiki_search` ohne Suchbegriff mit Seitentyp „Verträge“ und `limit` 10 aufgerufen wird, dann kommen 10 Seiten alphabetisch nach Titel, die Gesamtzahl 12 und `more_available`.
- [ ] AK-11: Angenommen ein Aufruf ohne Suchbegriff und ohne Seitentyp, mit Suchbegriff von 1 Zeichen, mit unbekanntem Seitentyp bzw. mit `limit` 0 oder 51, wenn er verarbeitet wird, dann kommt jeweils ein verständlicher Fehler, der Parameter und Wert nennt; `limit` wird nicht still verändert.
- [ ] AK-12: Angenommen ein Suchbegriff ohne Treffer, wenn gesucht wird, dann ist das Ergebnis eine leere Trefferliste ohne Fehler.
- [ ] AK-41: Angenommen Seiten „Kaufvertrag Wärmepumpe enercity“ und „Direkt-Depot ING-DiBa“, wenn `wiki_search` mit „enercity Wärmepumpe“ bzw. „ING Depot“ aufgerufen wird, dann enthält das Ergebnis jeweils die Seite als normalen Treffer (ohne Teiltreffer-Merker).
- [ ] AK-42: Angenommen eine Seite „Vanguard FTSE N.America U.ETF“ und keine Seite mit allen Wörtern von „Vanguard FTSE North America“, wenn `wiki_search` damit aufgerufen wird, dann enthält das Ergebnis die Seite mit dem Teiltreffer-Merker und den fehlenden Wörtern („North“, „America“); eine Seite mit weniger als der Hälfte der Wörter fehlt; AK-9 (gleiche Treffer wie die Wiki-Ansicht) gilt auch für Mehrwort-Suchen und Teiltreffer.
- [ ] AK-43: Angenommen die an das LLM übergebene Beschreibung von `wiki_search`, wenn man sie prüft, dann enthält sie die Regeln „Suchbegriffe nicht übersetzen, Wiki ist deutsch“, „kurze, markante Begriffe“, „bei 0 Treffern einmal mit kürzerem bzw. anderem Begriff erneut suchen“ und „Teiltreffer erst prüfen“.
- [ ] AK-44 (Live-Test nach Deploy): Der Mensch fragt „Wie hat sich der Preis der Wärmepumpe von enercity entwickelt?“, „Was liegt im Depot bei der ING?“ und „Wie viele Anteile vom Vanguard FTSE North America haben wir?“; Alice findet jeweils die Wiki-Seite (Tool-Aufrufe in der Gesprächshistorie: deutscher Suchbegriff, Treffer bzw. Teiltreffer).

### `wiki_read_page`
- [ ] AK-13: Angenommen eine Seite mit Frontmatter (Typ, Titel, Aliase, 12 Quellen) und drei Abschnitten, wenn `wiki_read_page` sie liest, dann enthält der Kopf Seiten-ID, Typ, Titel, Aliase, Anzahl 12, URL und die drei Abschnitte mit Anzahl der Aussagen, und die Aussagen stehen in der Reihenfolge der Seite.
- [ ] AK-14: Angenommen eine Seite mit je einer Aussage in allen sieben Zuständen, wenn sie gelesen wird, dann trägt jede Aussage ihren Zustand, ihre Quell-IDs und ihren Text ohne Markdown-Link-Syntax; die veraltete Aussage trägt zusätzlich Datum und den Verweis auf die neuere; kein roher Kommentar ist im Ergebnis.
- [ ] AK-15: Angenommen eine Aussage ohne bzw. mit unlesbarem Zustandskommentar, wenn die Seite gelesen wird, dann hat sie den Zustand `fact`, ohne Fehler.
- [ ] AK-16: Angenommen eine Seite mit Seitenlinks auf eine existierende Seite, eine zusammengeführte ID und eine nicht existierende ID, wenn sie gelesen wird, dann enthält das Ergebnis den ersten Link mit Ziel-ID und Titel, den zweiten aufgelöst auf die verbleibende Seite und den dritten als kaputt gekennzeichnet.
- [ ] AK-17: Angenommen Seite X wird von den Seiten A und B verlinkt, wenn X gelesen wird, dann listet „Verlinkt von“ A und B mit Seiten-ID, Typ und Titel.
- [ ] AK-18: Angenommen Seite X hat `merged_ids` mit der ID von Y, wenn `wiki_read_page` mit der ID von Y aufgerufen wird, dann kommt X mit dem Hinweis auf die Zusammenführung und der Seiten-ID von X.
- [ ] AK-19: Angenommen eine Seite mit 300 Quellen und rund 50.000 Zeichen, wenn sie ohne Abschnitt gelesen wird, dann umfasst der Inhalt höchstens die Obergrenze (Standard 8.000 Zeichen), endet an einer Aussage- bzw. Abschnittsgrenze, und das Ergebnis sagt ausdrücklich, dass gekürzt wurde, und nennt die nicht gelieferten Abschnitte.
- [ ] AK-20: Angenommen dieselbe Seite, wenn ein nicht gelieferter Abschnitt angefordert wird, dann kommt nur dieser Abschnitt (bis zur Obergrenze); ist auch er zu lang, sagt das Ergebnis, wie viele Aussagen fehlen.
- [ ] AK-21: Angenommen eine Seite wird von 80 Seiten verlinkt und enthält 70 Seitenlinks, wenn sie gelesen wird, dann enthalten „Verlinkt von“ und die Seitenlinks je 50 Einträge und `more_available`.
- [ ] AK-22: Angenommen die Startseite und eine Index-Seite, wenn sie mit ihrer Seiten-ID gelesen werden, dann kommen sie wie normale Seiten; ein Versuch, `SCHEMA.md`, `README.md` oder `LINT.md` zu lesen, liefert „nicht gefunden“.
- [ ] AK-23: Angenommen ein unbekannter Abschnitt wird angefordert, wenn der Aufruf verarbeitet wird, dann kommt ein Fehler mit der Liste der vorhandenen Abschnitte.

### Rückstand, leeres Wiki, Fehler
- [ ] AK-24: Angenommen im Register stehen 7 Quellen mit Stufe `wiki` auf `pending`, `running` oder `failed`, wenn `wiki_search` aufgerufen wird, dann enthält das Ergebnis den Hinweis „Wiki unvollständig, 7 Quellen ausstehend“; ohne offene Quellen fehlt der Hinweis.
- [ ] AK-25: Angenommen ein Repo ohne Wiki-Seiten (nur Startseite/Index-Seiten oder ohne `wiki/`), wenn `wiki_search` aufgerufen wird, dann enthält das Ergebnis den Hinweis „Wiki wird noch aufgebaut“ und keinen Fehler.
- [ ] AK-26: Angenommen das Repo ist nicht erreichbar, wenn eines der Tools aufgerufen wird, dann liefert es `wiki_unavailable` mit verständlicher Meldung und keine leere Trefferliste.
- [ ] AK-27: Angenommen das Register (PostgreSQL) ist für die Rückstandsabfrage nicht erreichbar, die Rechteprüfung aber erfolgreich, wenn `wiki_search` aufgerufen wird, dann kommen die Treffer mit dem Hinweis „Rückstand unbekannt“.
- [ ] AK-28: Angenommen eine unbekannte Seiten-ID bzw. eine manipulierte ID mit Pfadanteilen (`../documents/…`, `../../etc/passwd`), wenn `wiki_read_page` sie verarbeitet, dann wird keine Datei außerhalb von `wiki/` gelesen und die Antwort ist „nicht gefunden“.
- [ ] AK-29: Angenommen eine Seite mit ungültigem Frontmatter, wenn sie gesucht und gelesen wird, dann erscheint sie in `wiki_search` mit Warnmerker, und `wiki_read_page` liefert den Rohtext mit dem Hinweis „Seite fehlerhaft, wird im Prüfbericht gemeldet“ und ohne Zustand `fact`; alle anderen Seiten funktionieren.

### Tool-Beschreibungen und Chat
- [ ] AK-30: Angenommen die an das LLM übergebenen Tool-Definitionen, wenn man ihre Beschreibungen prüft, dann enthalten sie alle Regeln aus „Tool-Beschreibungen“ (Zustände nicht als Fakt, Widersprüche beide nennen, veraltet nur bei Entwicklung, exakte Zahlen über strukturierte Abfragen, Quelle über Detail-Tool, Rückstand, `wiki_unavailable`, Abschnitt nachladen, Link-Format nur für gelieferte Seiten).
- [ ] AK-31: Angenommen ein gemocktes LLM ruft nacheinander `wiki_search`, `wiki_read_page` und mit einer Quell-ID aus einer Aussage das Detail-Tool aus PROJ-128 auf, wenn der Chat die Tool-Schleife abarbeitet, dann bekommt das LLM jeweils das passende Ergebnis, und die Tool-Ergebnisse stehen kompakt in der Gesprächshistorie.
- [ ] AK-32: Angenommen eine Antwort des gemockten LLM in der WebApp enthält einen Link auf eine von `wiki_read_page` gelieferte Seite und einen auf eine Seiten-ID, die in diesem Gespräch kein Wiki-Tool geliefert hat, wenn die Antwort angezeigt wird, dann ist der erste ein klickbarer Link auf `/wiki/<seiten-id>` und der zweite Klartext ohne Link.
- [ ] AK-33: Angenommen eine Sprachanfrage (Voice PE), wenn das gemockte LLM eine Antwort mit einem Wiki-Link liefert, dann enthält die gesprochene Antwort nur den Linktext, keine URL.
- [ ] AK-34: Angenommen die Spracheinstellung des Nutzers ist Englisch, wenn das Wiki-Tool deutschen Wiki-Inhalt liefert, dann wird der Tool-Inhalt unverändert an das LLM gegeben und der Systemprompt verlangt die Antwort in Englisch wie bei den übrigen Tools.
- [ ] AK-35: Angenommen die Tool-Schleife mit den übrigen Tools (`home_assistant`, Archiv-Tools, Kalender, Listen, Timer, `remember`, `recall`), wenn sie mit dem gemockten LLM aufgerufen werden, dann verhalten sie sich unverändert (bestehende Tests grün).

### Tempo
- [ ] AK-36: Angenommen ein Test-Wiki mit 5.000 Seiten, davon eine mit 300 Quellen, wenn `wiki_search` und `wiki_read_page` aufgerufen werden, dann antwortet jedes Tool in unter 1 s (gemessen am Tool in der Testumgebung).
- [ ] AK-37: Angenommen ein neuer Commit ändert eine Seite, wenn sie 1 Minute später über `wiki_read_page` gelesen wird, dann liefert das Tool den neuen Stand.

### Live-Tests nach Deploy
- [ ] AK-38 (Live-Test nach Deploy): Der Mensch stellt im Chat (WebApp) Fragen zu je einer Organisation, einem Vertrag, einem Konto/Depot und einem Wertpapier, eine Frage nach einer Entwicklung („früher“) und eine Frage, zu der das Wiki eine Hypothese oder einen Widerspruch enthält. Alice nutzt die Wiki-Tools, benennt Unsicherheit korrekt und verlinkt die Wiki-Seiten; die Links öffnen die Wiki-Ansicht.
- [ ] AK-39 (Live-Test nach Deploy): Dieselbe Frage über Voice PE — die Antwort enthält keine vorgelesenen URLs; ein `guest`-Konto bekommt keine Wiki-Inhalte.
- [ ] AK-40 (Live-Test nach Deploy): Die Chat-Latenz bei Fragen ohne Wiki-Bezug ist nicht spürbar schlechter als vorher.

## Edge Cases
- EC-1: Zwei Seiten mit gleichem Titel (Dublette vor dem Lint) → beide als Treffer, unterscheidbar über die Seiten-ID; kein Fehler.
- EC-2: Seite wird zwischen `wiki_search` und `wiki_read_page` zusammengeführt oder gelöscht → Weiterleitung über `merged_ids` bzw. „nicht gefunden“.
- EC-3: Neuaufbau ab `wiki` läuft (Wiki weitgehend leer, großer Rückstand) → Hinweise „Wiki wird noch aufgebaut“ bzw. Rückstand; das LLM weicht laut Beschreibung auf die Archivsuche aus.
- EC-4: Quellenlink auf eine `deleted`-Quelle → Quell-ID wird geliefert; das Detail-Tool aus PROJ-128 meldet „gelöscht“.
- EC-5: Seite ohne Abschnitte (nur Fließtext) → Inhalt als ein Abschnitt; Kürzung an Absatzgrenzen.
- EC-6: Suchbegriff mit Sonderzeichen oder Markdown/Regex-Zeichen → wird als Text gesucht, kein Fehler.
- EC-7: Aussage mit mehreren Quellenlinks bzw. ohne Quellenlink (Format-Verstoß) → alle Quell-IDs bzw. leere Liste, kein Fehler.
- EC-8: Nutzer verliert während eines Gesprächs die Berechtigung → nächster Wiki-Aufruf `access_denied`; die Wiki-Tools werden ab der nächsten Anfrage nicht mehr angeboten.
- EC-9: Ältere Gespräche mit Wiki-Links auf inzwischen zusammengeführte Seiten → Link führt über PROJ-131 zur verbleibenden Seite.

## Technische Anforderungen
- Nur Rollen `admin` und `haushalt`, serverseitig je Aufruf geprüft (wie PROJ-128).
- Nur lesen: kein Schreibzugriff auf das Repo der Quelle der Wahrheit; liest nur Dateien unter `wiki/`.
- **Dieselbe Suche und dieselbe Seitenauflösung wie PROJ-131** (Titel/Aliase/Kennungen/Volltext, Kennungs-Normalisierung und Hash, Auflösung von `merged_ids`, „Verlinkt von“) — keine zweite Umsetzung.
- Maßgeblich für Seiten-, Link- und Zustandsformat ist `wiki/README.md` (PROJ-129, ergänzt durch PROJ-130).
- Tools unabhängig vom Chat-Dienst nutzbar, damit PROJ-133/134 sie unverändert verwenden.
- Tempo: jedes Tool < 1 s bei 5.000 Seiten; neue Commits spätestens nach 1 Minute sichtbar.
- Keine LLM-Aufrufe in den Tools selbst.

## Offene Fragen
- Keine

## Product Decisions
- **Mit dem Deploy im heutigen Chat, Tools aber chat-unabhängig:** sofort nutzbar und für den Spike (PROJ-133) mit den produktiven Tools verfügbar; PROJ-134 übernimmt sie unverändert (2026-12-03)
- **Zwei Tools (`wiki_search`, `wiki_read_page`), Quellen über das Detail-Tool aus PROJ-128:** kleine, klare Tool-Oberfläche für ein 14B-Modell; kein doppeltes Quellen-Tool (2026-12-03)
- **Gleiche Textsuche wie PROJ-131, keine semantische Suche, keine zweite Umsetzung:** das Wiki liegt nicht im RAG-Index; Ansicht und Agent finden dieselben Seiten (2026-12-03)
- **Zustände je Aussage strukturiert, rohe Kommentare nicht; veraltete Aussagen werden mitgeliefert:** das LLM kann Unsicherheit korrekt benennen und Fragen nach der Entwicklung beantworten (2026-12-03)
- **Wiki als Zusammenfassung, exakte Zahlen aus PROJ-128:** das Wiki rechnet nicht (PROJ-129); Beträge und Summen kommen aus PostgreSQL (2026-12-03)
- **Wiki-Links in der WebApp-Antwort, nur auf gelieferte Seiten; keine Links bei Sprache; keine Karten:** Nachprüfbarkeit mit wenig Aufwand; erfundene Links werden entschärft; Darstellung von Tool-Schritten gehört zu PROJ-135 (2026-12-03)
- **Obergrenze 8.000 Zeichen mit Abschnittsliste und gezieltem Nachladen:** große Seiten sprengen sonst Kontext und Sprachlatenz; gleiches Muster wie das Detail-Tool aus PROJ-128 (2026-12-03)
- **Mehrwort-Suche mit Teiltreffern (gemeinsam mit PROJ-131) und schärfere Suchregeln in der Tool-Beschreibung:** Im Live-Test fand `wiki_search` „ING Depot“ und „Vanguard FTSE North America“ nicht, obwohl die Seiten existieren (Suche nur nach zusammenhängender Wortfolge); bei der Wärmepumpen-Frage suchte das Modell vermutlich mit dem englischen „heat pump“, weil es auf Englisch denkt. Teiltreffer statt nur „erneut suchen“, weil jeder weitere LLM-Schritt unter GPU-Last 30–60 s kostet (2026-12-03)
- **Rechte, Rückstands-Hinweis und Fehlerverhalten wie PROJ-128:** einheitliches Verhalten aller Archiv-Tools; der Bestand läuft wochenlang nachts, deshalb ist der Rückstands-Hinweis wichtig (2026-12-03)
