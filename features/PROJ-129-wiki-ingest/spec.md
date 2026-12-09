# PROJ-129: Wiki-Ingest — LLM-Pflege je neuer Quell-Markdown

**Erstellt:** 2026-12-01
**Phase:** 4.3

<!-- Der Status steht nur in features/INDEX.md. Diese Datei schreibt nur der Mensch (/write-spec, /refine). -->

## Abhängigkeiten
- Benötigt: PROJ-115 (Quelle-der-Wahrheit-Repo + Quellen-Register) — Stufe `wiki`, Arbeit übernehmen/abschließen/zurückgeben, Retry/Backoff, Rücksetzen von `wiki` bei Inhaltsänderung und Hand-Korrektur, Git-Commits unter dem Pipeline-Autor, Sammel-Commits, Ereignisse an der Quelle
- Benötigt: PROJ-116 (Datei-Erkennung) — `deleted`-Quellen, Rückkehr einer Quelle
- Benötigt: PROJ-117 (Text-Extraktion) — Inhaltsteil der Quell-Markdown
- Benötigt: PROJ-118 (Klassifizierung) — `type`, `title`, deutsche `summary`, `fields` für Dokumente
- Benötigt: PROJ-120 (Neuaufbau) — Neuaufbau ab `wiki` bzw. früherer Stufe
- Benötigt: PROJ-123 (Mail-Import) — Mail-Markdown mit `category`, `summary`, Absender/Empfänger, Datum
- Benötigt: PROJ-124 (Mail-Anhänge) — `parents` am Anhang
- Benötigt: PROJ-111 (LLM-Gateway mit Prioritäten, `features/old/`) — Hintergrund-Priorität für LLM-Aufrufe
- Grundlage für: PROJ-130 (Wiki-Lint), PROJ-131 (Wiki-Ansicht), PROJ-132 (Wiki-Tool für den Agenten)

## Überblick
PROJ-129 ist die Stufe `wiki` des neuen ETL. Für jede berechtigte Quelle liest das lokale LLM die Quell-Markdown und pflegt die betroffenen Seiten eines verlinkten **LLM-Wikis**: Personen, Organisationen, Verträge, Konten/Depots, Wertpapiere, Orte, Themen sowie Index-Seiten. Jede Aussage im Wiki verlinkt auf die Quelle(n), die sie belegen. Das Wiki liegt als Markdown im Git-Repo der Quelle der Wahrheit und ist vollständig aus den Quell-Markdowns neu erzeugbar.

Die fachlichen Regeln (Seitentypen, Seitenaufbau, Belege, epistemische Zustände, Schreibregeln) stehen nicht fest im Code, sondern in einer vom Menschen gepflegten Steuerdatei `wiki/SCHEMA.md`, die das LLM bei jedem Ingest bekommt (Prinzip „LLM Wiki“ nach Karpathy).

Der Ingest kümmert sich nur um das, was an der einen Quelle hängt (ihre Aussagen schreiben, ersetzen oder entfernen, Widersprüche auf der bearbeiteten Seite sichtbar machen). Seitenübergreifende Pflege (Widersprüche, leere/verwaiste Seiten, Dubletten, kaputte Links) übernimmt der nächtliche Lint (PROJ-130).

Das Feature hat keine Oberfläche. Getestet wird mit Wegwerf-Postgres/Redis, temporärem Git-Repo mit Test-Markdowns und einem LLM-Mock.

## User Stories
- Als Haushaltsmitglied möchte ich zu einer Organisation, einem Vertrag, einem Konto oder einem Wertpapier eine Seite haben, die alles Wesentliche aus allen zugehörigen Dokumenten und Mails zusammenfasst, damit ich nicht zehn Rechnungen einzeln lesen muss.
- Als Haushaltsmitglied möchte ich zu jeder Aussage im Wiki sehen, aus welcher Quelle sie stammt, damit ich sie prüfen kann.
- Als Haushaltsmitglied möchte ich sehen, wie sich ein Vertrag oder eine Position über die Zeit entwickelt hat (Preise, Laufzeiten, Käufe/Verkäufe), statt nur den letzten Stand.
- Als Haushaltsmitglied möchte ich, dass englische und chinesische Dokumente genauso auf Deutsch ins Wiki einfließen wie deutsche.
- Als Haushaltsmitglied möchte ich, dass eine Korrektur in einer Quell-Markdown und das Löschen eines Originals im Wiki ankommen.
- Als Admin möchte ich, dass neue Quellen innerhalb von 24 h im Wiki stehen, ohne dass der Chat langsamer wird.
- Als Admin möchte ich die Qualität an einer Stichprobe prüfen, bevor der Bestand tagelang die GPU belegt.
- Als Admin möchte ich jede Wiki-Änderung in Git nachvollziehen und zurücknehmen können.
- Als Admin möchte ich die Regeln, nach denen das Wiki gepflegt wird, in einer lesbaren Datei anpassen können, ohne dass dafür Code geändert werden muss.
- Als Haushaltsmitglied möchte ich erkennen, ob eine Aussage belegter Fakt, Ableitung, Vermutung, offene Frage, Widerspruch oder veraltet ist.
- Als Entwickler von PROJ-130/131/132 möchte ich ein festes, dokumentiertes Seiten- und Linkformat, damit Lint, Ansicht und Agent-Tool darauf aufbauen können.

## Fachliches Modell

### Welche Quellen einfließen
| Art | `wiki` wird übernommen, sobald … | sonst |
|---|---|---|
| `document` | `classify` = `done` **oder** `failed_permanent` (dann nur aus dem Volltext, ohne Typ und Zusammenfassung) | wartet, solange `classify` `pending`/`running`/`failed` ist |
| `email` | `classify` = `done` und `category` = `important` | andere Kategorien und `classify` = `failed_permanent` → `skipped` |
| Mail-Anhang (Dokument mit `parents`) | wie `document`; Mails aus `parents` mit `category: important` werden als Kontext mitgegeben | — |
| `image`, `audio`, `video` | — | `skipped` |

- Der Ingest wartet nicht auf `database` (PROJ-119); er liest nur die Markdown.
- Ändert sich die Kategorie einer Mail (z. B. Hand-Korrektur `promotion` → `important`), wird `wiki` nach den Regeln aus PROJ-115 fällig und läuft. Wechselt eine Mail von `important` zu einer anderen Kategorie, werden ihre Beiträge wie bei einer gelöschten Quelle entfernt und `wiki` steht danach auf `skipped`.
- Hand-korrigierte Inhalte (`manual`, PROJ-115) werden so übernommen, wie sie in der Markdown stehen.

### Steuerdatei `wiki/SCHEMA.md`
- Enthält die fachlichen Regeln für die Wiki-Pflege: Zweck, Seitentypen und Aufbau je Seitentyp (Abschnitte), Regeln für das Anlegen von Seiten (bestehende Seiten bevorzugt erweitern), Belege und Quellenlinks, epistemische Zustände, Widersprüche, zeitliche Entwicklung, Prioritäten bei Konflikten (Modellwissen ersetzt keine Quelle), Sprache und Namen, Schreibregeln (keine erfundenen Quellen, Zahlen, Zitate; bestehendes Wissen erhalten; Unsicherheit sichtbar machen).
- **Erste Fassung** erstellt die Factory aus der Vorlage `docs/planning/SCHEMA.md` und dieser Spec. Anpassungen gegenüber der Vorlage:
  - Rohquellen (`raw/`) = Quell-Markdowns unter `documents/` und `emails/`; keine eigenen Quellenseiten (`sources/`), Quellenlinks zeigen direkt auf die Quell-Markdown.
  - Seitentypen dieser Spec statt `topics/`, `entities/`, `concepts/`, `decisions/`, `comparisons/`, `questions/`; offene Fragen stehen auf der betroffenen Seite. Der Synthese-Aufbau der Vorlage (Kurzfassung, Wissensstand, Zusammenhänge, Quellenlage, Widersprüche und Unsicherheiten, Entwicklung, Verwandte Seiten) gilt für Themen-Seiten; für jeden weiteren Seitentyp ein eigener Aufbau gemäß Tabelle „Seitentypen“.
  - Kein `log.md` (Protokoll = Git-Historie und Ereignisse im Register).
  - Ohne Abschnitte zu Query, Web-Recherche, Agent-Arbeitsweise, Entscheidungs-Seiten, Skills und Obsidian; Lint nur als Kurzregel („keine stillen inhaltlichen Reparaturen“) für PROJ-130.
  - Abschnitt „Änderungen an dieser Datei“: nur der Mensch ändert sie.
  - Kompakt, weil sie bei jedem LLM-Aufruf mitgeht; Länge so, dass sie zusammen mit Quelle und Seiten in den Kontext passt.
- Das technische Format (Seiten-Frontmatter, Link-Syntax, Markierung der Zustände, Antwortformat des LLM) gehört nicht in `SCHEMA.md`, sondern in den Systemprompt des Dienstes und in `wiki/README.md`; so kann eine Hand-Änderung an `SCHEMA.md` das Format nicht brechen.
- Der Dienst legt `SCHEMA.md` beim Start an, wenn sie fehlt (Commit des Pipeline-Autors), und überschreibt sie danach nie. Hand-Änderungen werden committet (nicht unter dem Pipeline-Autor) und gelten ab dem nächsten Ingest; bestehende Seiten werden dadurch nicht automatisch neu aufgebaut (dafür: Neuaufbau ab `wiki`).
- Ist `SCHEMA.md` leer oder nicht lesbar, pausiert der Ingest (kein Fehlversuch, Warnung im Log, Healthcheck „unhealthy“ mit Grund); kein stiller Rückfall auf eine eingebaute Fassung.
- Alle Regeln dieser Spec, die die Prüfung der LLM-Antwort betreffen (Quellenlinks, erlaubte Quellen, Seitenlinks, Format), setzt der Dienst selbst durch, unabhängig vom Inhalt von `SCHEMA.md`.

### Seitentypen
| Typ | Eine Seite je … | Inhalt (mindestens) |
|---|---|---|
| Organisation | Firma, Behörde, Verein, Praxis, die in einer Quelle als Absender, Empfänger, Vertragspartner oder Bank auftritt | Name, Aliase, Rolle für den Haushalt, Kontakt-/Adressangaben aus Quellen, Links auf zugehörige Verträge/Konten, Chronik relevanter Ereignisse |
| Person | Haushaltsmitglied oder Person, die als Partei auftritt (Absender, Empfänger, Vertragspartner, Ansprechpartner mit Rolle) | Name, Aliase, Rolle/Beziehung, Links auf Organisationen/Verträge, Chronik |
| Vertrag | Vertrag (Versicherung, Strom, Mobilfunk, Miete, Abo …) | Vertragspartner, Vertrags-/Kundennummer, Beginn, Laufzeit, Kündigungsfrist, Kosten, Änderungen über die Zeit |
| Konto/Depot | Bankkonto oder Depot | Bank, Kontonummer/IBAN bzw. Depotnummer gekürzt, Zweck, Inhaber; bei Depots Links auf alle Wertpapiere, die laut Quellen darin liegen oder lagen. Keine einzelnen Buchungen |
| Wertpapier | Wertpapier, identifiziert über ISIN (ersatzweise WKN, sonst Name) | Name, ISIN/WKN, Art (Aktie, ETF, Fonds, Anleihe …), Depot(s) mit Link, Chronik der Käufe, Verkäufe, Ausschüttungen und Kapitalmaßnahmen (Datum, Stück, Betrag, Quelle), Abschnitt „Analysen und Einschätzungen“ mit datierten Kernaussagen aus Analyse-Dokumenten |
| Ort | Ort mit Bezug zum Haushalt (Wohnadresse, Ferienwohnung, Grundstück) | Adresse, Bezug, Links auf Verträge/Organisationen |
| Thema | übergreifendes Thema, zu dem mehrere Quellen beitragen (z. B. „Steuer 2025“, „Hausbau“, „Auto“) | Überblick, Links auf beteiligte Seiten, Chronik |
| Index | je Seitentyp eine Übersicht plus eine Startseite | Liste aller Seiten des Typs bzw. der Typ-Übersichten |

- Keine Seite für jeden beiläufig erwähnten Namen, jede Stadt in einer Adresse oder jede am Rand genannte Firma.
- Das Wiki rechnet nichts aus (keine Depotstände, keine Summen) und holt keine externen Daten (keine Kurse). Nennt eine Quelle einen Bestand oder Saldo, wird er mit Datum übernommen. Exakte Zahlen und Auswertungen bleiben in PostgreSQL (PROJ-119).
- Gleiche Entität, andere Schreibweise: der Ingest sucht die bestehende Seite (auch über Aliase) und ergänzt sie, statt eine neue anzulegen. Dennoch entstandene Dubletten führt PROJ-130 zusammen.

### Aussagen und Quellenlinks
- Jede Aussage (Satz bzw. Listenpunkt) trägt mindestens einen Quellenlink. Belegen mehrere Quellen dieselbe Aussage, stehen alle Links dran.
- Quellenlinks verweisen über die Quell-`id`, nicht über Dateinamen; sie bleiben gültig, wenn eine Quell-Markdown umbenannt oder nach `deleted/` verschoben wird. Seitenlinks verweisen über eine stabile Seiten-ID und bleiben bei Umbenennung einer Seite gültig.
- Das genaue Link- und Seitenformat legt die Factory fest, ausgerichtet auf PROJ-131 (Ansicht) und PROJ-132 (Agent-Tool); Obsidian-Kompatibilität ist nicht nötig. Die Seiten bleiben als normales Markdown auch ohne Werkzeug lesbar. Das Format steht in `wiki/README.md` (vom Dienst gepflegt). PROJ-131 und PROJ-132 müssen einen Quellenlink zur Quell-Markdown bzw. zum Original auflösen können.
- **Keine erfundenen Belege:** Ein Ingest darf Quellenlinks nur setzen auf (a) die gerade verarbeitete Quelle, (b) ihre mitgegebenen `parents`-Mails und (c) Quellen, die auf einer der betroffenen Seiten bereits belegt sind (nötig für Synthese und Widerspruch). Links auf andere Quellen sind verboten. Seitenlinks zeigen nur auf existierende oder im selben Ingest angelegte Seiten.

### Epistemische Zustände
- Jede Aussage hat einen Zustand: **Fakt** (durch Quelle(n) hinreichend belegt), **Synthese** (aus mehreren belegten Informationen abgeleitet), **Interpretation** (plausibel, nicht direkt belegt), **Hypothese** (zu prüfende Annahme), **Offene Frage** (Information fehlt), **Widerspruch** (Quellen sagen Unterschiedliches), **Veraltet** (durch neuere Information überholt). Ohne Markierung gilt eine Aussage als Fakt.
- Die Markierung ist einheitlich und maschinenlesbar (Format legt die Factory fest, beschrieben in `wiki/README.md`), damit PROJ-131 sie anzeigen und PROJ-132 sie auswerten kann (z. B. eine Hypothese nicht als Fakt ausgeben).
- Auch Interpretation, Hypothese und Offene Frage tragen mindestens einen Quellenlink: die Quelle(n), die sie auslösen (z. B. „Rechnung nennt Tarif X, der Vertrag dazu fehlt“ → Offene Frage mit Link auf die Rechnung). Synthese und Widerspruch verlinken alle beteiligten Quellen.
- **Widerspruch:** Steht die neue Quelle im Widerspruch zu einer bestehenden Aussage auf einer Seite, die der Ingest bearbeitet, entfernt er keine der beiden Aussagen, sondern markiert sie als Widerspruch mit beiden Quellen („Quelle A nennt X, Quelle B nennt dagegen Y; nicht aufgelöst“). Widersprüche zwischen verschiedenen Seiten findet PROJ-130.
- **Veraltet / zeitliche Entwicklung:** Ändert eine neuere Quelle einen Wert (Preis, Laufzeit, Adresse), bleibt die ältere Aussage mit Datum und Quelle stehen und wird als veraltet markiert mit Verweis auf die neuere; erkennbar bleibt, was früher galt, seit wann sich etwas geändert hat und was aktuell gilt. Eine ältere Quelle wird nicht als aktueller Stand behandelt.

### Sprache
- Wiki-Inhalte sind Deutsch (konfigurierbar, Standard Deutsch; ein Wiki in einer Sprache). Das LLM liest die Quelle in der Originalsprache (Deutsch, Englisch, Chinesisch …) und schreibt die Aussagen direkt auf Deutsch; es gibt keinen eigenen Übersetzungsschritt. Die Quell-Markdown bleibt unverändert.
- Der Ingest bekommt die deutsche `summary` (PROJ-118/123) und den Volltext; Details stützen sich auf den Volltext.
- Eigennamen, Vertragsbezeichnungen und Wertpapiernamen bleiben im Original.
- **Nicht-lateinische Schriften:** Seitentitel in lateinischer Schrift — offizieller lateinischer Name, falls die Quelle einen nennt, sonst Pinyin bzw. übliche Umschrift. Der Name in Originalschrift (z. B. 华为技术有限公司) und weitere Schreibweisen stehen als Aliase auf der Seite, sodass spätere Ingests die Seite auch darüber finden. Zitate in Originalschrift sind erlaubt, mit deutscher Übersetzung daneben.

### Änderung, Löschung, Rückkehr einer Quelle
- **Quelle geändert** (`wiki` wieder `pending`): Aussagen, die nur diese Quelle belegt, werden aus der neuen Fassung neu abgeleitet (ersetzt oder entfernt). Aussagen, die zusätzlich andere Quellen belegen, bleiben stehen; nur der Link dieser Quelle wird ggf. entfernt.
- **Quelle gelöscht** (`deleted`): ihre Quellenlinks werden entfernt; Aussagen ohne verbleibende Quelle fallen weg. Eine dadurch leere Seite darf stehen bleiben (Aufräumen: PROJ-130). Ohne LLM-Aufruf, wenn das ohne Umformulierung möglich ist.
- **Quelle kehrt zurück** (PROJ-116): wird wie eine neue Quelle eingespielt.

### Ablage und Commits
- Ordner `wiki/` im Git-Repo der Quelle der Wahrheit, darin je Seitentyp ein Unterordner, eine Startseite, `wiki/SCHEMA.md` (fachliche Regeln, Mensch) und `wiki/README.md` (technisches Format: Aufbau, Seiten-Frontmatter, Link-Format, Markierung der Zustände, Hinweis „wird von Alice gepflegt, Korrekturen in der Quell-Markdown, Regeln in SCHEMA.md“; vom Dienst gepflegt).
- Jede Seite ist Markdown mit Frontmatter: mindestens Seitentyp, stabile Seiten-ID, Titel, Aliase, Liste der Quell-IDs, die auf der Seite belegt sind.
- **Normalbetrieb:** genau ein Commit je Ingest einer Quelle unter dem Pipeline-Autor mit allen dabei geänderten Seiten, Nachricht z. B. `wiki: <id> <title>`. Ein Ingest wirkt ganz oder gar nicht: scheitert er, bleibt das Wiki auf dem vorherigen Stand (keine halb geschriebenen Seiten, kein Teil-Commit).
- **Massenläufe (Bestand, Neuaufbau):** Sammel-Commits nach PROJ-115 (≤ 500 Dateien bzw. 5 min).
- **Hand-Änderungen am Wiki** (außer an `SCHEMA.md`) werden nicht unterstützt: Ändert ein Mensch eine Wiki-Seite, wird die Änderung committet (geht nicht verloren), ist aber nicht geschützt und kann beim nächsten Ingest überschrieben werden. Kein `manual`, keine Sperre. Die Hand-Korrektur-Erkennung aus PROJ-115 wertet Dateien unter `wiki/` nicht als Quell-Korrektur und setzt keine Stufen zurück.
- Die Stufe schreibt nichts in Quell-Markdowns.

### Ergebnis je Quelle
- Jeder Ingest protokolliert als Ereignis an der Quelle (PROJ-115), welche Seiten angelegt bzw. geändert wurden, oder „keine wiki-relevanten Aussagen“. Eine Quelle ohne Aussagen ist kein Fehler; `wiki` steht dann auf `done`. PROJ-122 zeigt die Ereignisse an.

### Last, Reihenfolge, Freigabe
- Alle LLM-Aufrufe laufen über `alice-llm-gateway` mit Hintergrund-Priorität (Chat geht vor), mit abgeschaltetem Thinking und einer konfigurierbaren Zeitgrenze je Aufruf. Parallelität konfigurierbar, Standard 1.
- **Neue Quellen** (deren `wiki` nach dem ersten Lauf der Stufe fällig wurde: Registrierung, Änderung, Hand-Korrektur, Löschung) laufen rund um die Uhr und vor dem Bestand. Ziel: ≤ 24 h nach Ende der Voraussetzungs-Stufen im Wiki.
- **Bestand** (beim ersten Deploy bereits fällige Quellen, rund 2.900 Dokumente und die „Wichtig“-Mails von rund 7.600):
  - per Konfiguration gesperrt (Standard: gesperrt), bis der Admin ihn nach der Stichprobe freigibt;
  - läuft nach Freigabe nur in einem konfigurierbaren Zeitfenster (Standard nachts 01:00–06:00); außerhalb des Fensters wird keine neue Bestandsquelle übernommen, eine laufende darf zu Ende laufen;
  - Reihenfolge chronologisch von alt nach neu (Dokument: `document_date`, Mail: `date`, ersatzweise `captured`), damit die zeitliche Entwicklung in der richtigen Reihenfolge entsteht.
- Einzelne Quellen lassen sich über eine interne Schnittstelle gezielt zum Ingest anstoßen, auch bei gesperrtem Bestand und außerhalb des Zeitfensters (Stichprobe, Fehlersuche).
- **Große Quellen und große Seiten:** Kein Ingest scheitert allein an der Länge. Quellen, die die Kontextgrenze des LLM übersteigen, werden in Abschnitten verarbeitet, ohne Teile still auszulassen. Seiten mit sehr vielen Quellen (z. B. eine Organisation mit 300 Rechnungen) bleiben pflegbar; ein Ingest verliert dabei keine Aussagen oder Quellenlinks anderer Quellen.

### Fehler
- **LLM-Gateway bzw. LLM nicht erreichbar:** Arbeit ohne Fehlversuch zurückgeben, Warnung ins Log, nach Rückkehr selbstständig weiter.
- **Zeitüberschreitung oder unbrauchbare LLM-Antwort** (ungültiges Format, Aussage ohne Quellenlink, Link auf eine nicht mitgegebene Quelle): `wiki` → `failed` mit verständlicher Meldung, Backoff aus PROJ-115, nach 5 Fehlversuchen `failed_permanent`. Wiki bleibt auf dem vorherigen Stand.
- **Repo/NAS nicht erreichbar:** wie PROJ-115 (pausieren, kein Fehlversuch).
- **Quell-Markdown gesperrt** (ungültiges Frontmatter, PROJ-115): kein Ingest, Wiki unverändert.
- **Wiki-Seite mit ungültigem Frontmatter** (z. B. nach Hand-Änderung): die Seite wird nicht überschrieben, Warnung ins Log; der Ingest behandelt die Entität so, als gäbe es die Seite nicht, und legt keine zweite an — die betroffene Quelle geht auf `failed` mit Hinweis auf die Seite.
- **Gleichzeitige Ingests**, die dieselbe Seite betreffen: laufen serialisiert; keine Änderung geht verloren.

### Neuaufbau (PROJ-120)
- `wiki` ist eine „bediente Stufe“ von PROJ-120.
- **Neuaufbau ab `wiki`:** startet nur auf ausdrücklichen Admin-Anstoß. Das Wiki wird verworfen (Inhalt von `wiki/` außer `SCHEMA.md` und `README.md` entfernt, als Commit, über Git rücksetzbar) und dann aus allen berechtigten Quellen chronologisch neu aufgebaut, im Zeitfenster des Bestands.
- **Neuaufbau ab einer früheren Stufe** setzt `wiki` mit auf `pending`, verwirft das Wiki aber nicht; die Quellen werden einzeln neu eingespielt (Regeln „Quelle geändert“).
- Keine neue Abgleich-Ebene in PROJ-120: eine Quelle ohne Aussagen ist legitim; kaputte Quellenlinks findet PROJ-130.

### Zugriff
- Kein Nutzerzugriff in diesem Feature. Lesen über WebApp (PROJ-131) und Agent (PROJ-132) für `haushalt`/`admin`; `guest` nie. Ein gemeinsames Wiki ohne gefilterte Sichten (PROJ-121).
- Die interne Schnittstelle (Einzel-Anstoß, Status) ist nur im Docker-Netz erreichbar, keine nginx-Route.

## Außerhalb des Umfangs
- Widersprüche erkennen, leere/verwaiste Seiten löschen, Dubletten zusammenführen, kaputte Links reparieren, Index-Konsistenz über das Ergänzen neuer Seiten hinaus (PROJ-130)
- Anzeige, Navigation, Suche im Wiki (PROJ-131); Wiki-Tool für den Agenten (PROJ-132)
- Übersetzung des Wikis in die Nutzersprache bei der Anzeige (ggf. PROJ-131/132)
- Bearbeiten des Wikis durch Menschen (Editor, Schutz von Hand-Änderungen)
- Bilder, Audio und Video als Wiki-Quellen; Mails der Kategorien `promotion`, `social`, `spam`
- Berechnete Werte (Depotstand, Summen, Kosten je Jahr), externe Daten (Kurse, Firmendaten aus dem Internet)
- Einzelne Kontobuchungen und Rechnungspositionen im Wiki
- Wiki im RAG-Index (Weaviate) — falls nötig, eigenes Feature
- Rollengefilterte Wiki-Sichten
- Cloud-LLM: der Ingest läuft ausschließlich lokal
- Obsidian-Kompatibilität (Wikilinks über Dateinamen, Vault-Konventionen)
- Wissen aus Chat-Fragen oder Web-Recherchen ins Wiki zurückschreiben (Query/Web-Recherche der Vorlage); das Wiki speist sich nur aus Quell-Markdowns
- `log.md`, eigene Quellenseiten, Entscheidungs- und Vergleichsseiten aus der Vorlage
- Pflege von `SCHEMA.md` durch das LLM

## Akzeptanzkriterien

### Ablauf und Umfang
- [ ] AK-1: Angenommen ein Dokument mit `classify` = `done` und `wiki` = `pending` und ein LLM-Mock, der Aussagen für eine Organisationsseite und eine Vertragsseite liefert, wenn der Dienst läuft, dann übernimmt er die Arbeit (`running`), beide Seiten liegen unter `wiki/`, `wiki` steht auf `done`, und es gibt genau einen Commit `wiki: <id> <title>` des Pipeline-Autors mit beiden Seiten.
- [ ] AK-2: Angenommen ein Dokument mit `classify` auf `pending`, `running` oder `failed`, wenn der Dienst läuft, dann übernimmt er `wiki` nicht, und `wiki/` bleibt unverändert.
- [ ] AK-3: Angenommen ein Dokument mit `classify` = `failed_permanent`, wenn der Dienst läuft, dann wird es eingespielt; der LLM-Mock bekommt den Volltext ohne Typ und Zusammenfassung.
- [ ] AK-4: Angenommen Mails mit `category` `important`, `promotion`, `social`, `spam` und eine Mail mit `classify` = `failed_permanent`, wenn der Dienst läuft, dann wird nur die `important`-Mail eingespielt; alle anderen haben `wiki` = `skipped`, und der LLM-Mock wurde für sie nicht aufgerufen.
- [ ] AK-5: Angenommen Quellen `image`, `audio`, `video`, wenn der Dienst läuft, dann steht `wiki` auf `skipped`, ohne LLM-Aufruf.
- [ ] AK-6: Angenommen ein Mail-Anhang mit `parents` = Mail M (`important`), wenn er eingespielt wird, dann bekommt der LLM-Mock den Anhang und M als Kontext; ist M nicht `important`, dann nur den Anhang.
- [ ] AK-7: Angenommen eine Quelle, deren `database` noch `pending` ist, aber `classify` = `done`, wenn der Dienst läuft, dann wird sie trotzdem eingespielt.
- [ ] AK-8: Angenommen ein Ingest, wenn man das Repo prüft, dann sind nur Dateien unter `wiki/` geändert; keine Quell-Markdown wurde verändert.
- [ ] AK-9: Angenommen der LLM-Mock liefert für eine Quelle keine Aussagen, wenn der Dienst läuft, dann steht `wiki` auf `done`, es gibt keinen Commit, und an der Quelle steht das Ereignis „keine wiki-relevanten Aussagen“.
- [ ] AK-10: Angenommen ein Ingest, der zwei Seiten anlegt und eine ändert, wenn er fertig ist, dann steht an der Quelle ein Ereignis, das die angelegten und die geänderte Seite nennt.

### Seiten, Aussagen, Links
- [ ] AK-11: Angenommen ein leeres Repo, wenn der Dienst startet, dann gibt es `wiki/SCHEMA.md` (erste Fassung), `wiki/README.md` (Aufbau, Seiten-Frontmatter, Link-Format, Markierung der Zustände), eine Startseite und je Seitentyp (Person, Organisation, Vertrag, Konto/Depot, Wertpapier, Ort, Thema) einen Unterordner mit Index-Seite.
- [ ] AK-12: Angenommen eine vom Dienst geschriebene Seite, wenn man sie liest, dann hat sie Frontmatter mit Seitentyp, Seiten-ID, Titel, Aliasen und der Liste der belegten Quell-IDs, und jede Aussage trägt mindestens einen Quellenlink über die Quell-`id`.
- [ ] AK-13: Angenommen eine neue Seite entsteht, wenn der Ingest fertig ist, dann ist sie in der Index-Seite ihres Typs verlinkt.
- [ ] AK-14: Angenommen eine Quell-Markdown wird umbenannt (Titeländerung) oder nach `deleted/` verschoben, wenn man den Quellenlink im Wiki auflöst, dann führt er über die `id` weiterhin zu ihr.
- [ ] AK-15: Angenommen eine Seite wird umbenannt (Titeländerung), wenn man Links anderer Seiten auf sie auflöst, dann führen sie über die Seiten-ID weiterhin zu ihr.
- [ ] AK-16: Angenommen eine Organisationsseite „Stadtwerke Musterstadt GmbH“ mit Alias „Stadtwerke Musterstadt“, wenn eine neue Quelle „Stadtwerke Musterstadt“ nennt und der LLM-Mock die bestehende Seite wählt, dann wird diese ergänzt und keine zweite Seite angelegt.
- [ ] AK-17: Angenommen der LLM-Mock liefert eine Aussage ohne Quellenlink oder mit einem Link auf eine Quelle, die weder die verarbeitete Quelle noch eine mitgegebene `parents`-Mail noch auf einer betroffenen Seite bereits belegt ist, wenn der Dienst die Antwort prüft, dann wird nichts geschrieben, und `wiki` geht auf `failed` mit verständlicher Meldung.
- [ ] AK-18: Angenommen der LLM-Mock liefert einen Seitenlink auf eine weder existierende noch im selben Ingest angelegte Seite, wenn der Dienst die Antwort prüft, dann wird der Link nicht geschrieben (oder der Ingest abgelehnt), und es entsteht kein kaputter Seitenlink.
- [ ] AK-19: Angenommen eine Seite mit Aussagen der Quellen A und B, wenn Quelle C eingespielt wird, dann sind alle Aussagen und Quellenlinks von A und B unverändert vorhanden.
- [ ] AK-20: Angenommen eine Organisationsseite mit Aussagen aus 300 Quellen, wenn eine weitere Quelle eingespielt wird, dann gelingt der Ingest, und alle 300 bisherigen Quellenlinks sind weiterhin auf der Seite.
- [ ] AK-21: Angenommen eine Vertragsseite mit „30 €/Monat“ aus Quelle A (12.2025) und eine neue Quelle B (01.2026) mit 35 €, wenn der LLM-Mock die Entwicklung liefert, dann stehen beide Werte mit Datum und jeweiligem Quellenlink auf der Seite; die Aussage aus A ist nicht gelöscht, sondern als „Veraltet“ markiert.

### Wertpapiere und Depots
- [ ] AK-22: Angenommen zwei Wertpapierabrechnungen (Kauf, Verkauf) zur selben ISIN in Depot D, wenn beide eingespielt sind, dann gibt es genau eine Wertpapierseite mit ISIN, Art, Link auf die Depot-Seite D und einer Chronik mit beiden Vorgängen (Datum, Stück, Betrag, Quellenlink), und die Depot-Seite D verlinkt das Wertpapier.
- [ ] AK-23: Angenommen ein Analyse-Dokument zu einem Wertpapier mit bestehender Seite, wenn es eingespielt ist, dann steht im Abschnitt „Analysen und Einschätzungen“ eine datierte Kernaussage mit Quellenlink.
- [ ] AK-24: Angenommen dasselbe Wertpapier liegt laut Quellen in zwei Depots, wenn beide Quellen eingespielt sind, dann verlinkt die Wertpapierseite beide Depot-Seiten und beide Depot-Seiten das Wertpapier.

### Sprache
- [ ] AK-25: Angenommen eine englische und eine chinesische Quelle, wenn sie eingespielt werden, dann bekommt der LLM-Mock Volltext und deutsche `summary` und die Anweisung, Deutsch zu schreiben; die Quell-Markdowns sind unverändert.
- [ ] AK-26: Angenommen der LLM-Mock liefert für eine chinesische Firma den Titel „Huawei Technologies Co., Ltd.“ und den Alias „华为技术有限公司“, wenn eine spätere Quelle nur den chinesischen Namen nennt, dann ist die bestehende Seite über den Alias auffindbar, und der Dienst gibt sie dem LLM als Kandidat mit.
- [ ] AK-27: Angenommen die Wiki-Sprache ist per Konfiguration auf Englisch gesetzt, wenn ein Ingest läuft, dann bekommt der LLM-Mock die Anweisung, Englisch zu schreiben.

### Änderung, Löschung, Rückkehr
- [ ] AK-28: Angenommen Quelle A ist eingespielt und ihre Markdown wird von Hand korrigiert (`wiki` → `pending`), wenn der Ingest erneut läuft, dann sind die Aussagen, die nur A belegt, durch die neue Fassung ersetzt; Aussagen, die zusätzlich Quelle B belegt, bleiben mit dem Link auf B.
- [ ] AK-29: Angenommen Quelle A ist eingespielt und wird `deleted`, wenn der Dienst läuft, dann sind alle Quellenlinks auf A aus dem Wiki entfernt, Aussagen nur von A entfernt, Aussagen mit weiteren Quellen bleiben; es gibt einen Commit, und die Quell-ID A steht in keinem Seiten-Frontmatter mehr.
- [ ] AK-30: Angenommen eine gelöschte Quelle kehrt zurück (PROJ-116), wenn der Dienst läuft, dann wird sie wie eine neue Quelle eingespielt.
- [ ] AK-31: Angenommen eine eingespielte `important`-Mail wird auf `promotion` geändert, wenn der Dienst läuft, dann sind ihre Beiträge wie bei einer Löschung entfernt, und `wiki` steht auf `skipped`; wird eine `promotion`-Mail auf `important` geändert, dann wird sie eingespielt.

### Last, Reihenfolge, Freigabe
- [ ] AK-32: Angenommen jeder LLM-Aufruf, wenn man ihn am Gateway-Mock prüft, dann trägt er Hintergrund-Priorität und abgeschaltetes Thinking, und eine Zeitgrenze ist gesetzt.
- [ ] AK-33: Angenommen Bestandsquellen und eine neue Quelle sind fällig, wenn der Dienst läuft, dann wird die neue Quelle vor allen Bestandsquellen eingespielt.
- [ ] AK-34: Angenommen der Bestand ist gesperrt (Standard), wenn der Dienst läuft, dann werden nur neue Quellen eingespielt; Bestandsquellen bleiben `pending`.
- [ ] AK-35: Angenommen der Bestand ist freigegeben und die aktuelle Zeit liegt außerhalb des Zeitfensters, wenn der Dienst läuft, dann übernimmt er keine Bestandsquelle; innerhalb des Fensters schon, neue Quellen jederzeit.
- [ ] AK-36: Angenommen drei Bestandsquellen mit Datum 2024, 2022, 2025, wenn der Bestand läuft, dann werden sie in der Reihenfolge 2022, 2024, 2025 eingespielt; eine Quelle ohne Datum wird nach `captured` einsortiert.
- [ ] AK-37: Angenommen der Bestand ist gesperrt, wenn über die interne Schnittstelle eine einzelne Bestandsquelle angestoßen wird, dann wird sie eingespielt, auch außerhalb des Zeitfensters.
- [ ] AK-38: Angenommen ein Massenlauf spielt 1.200 Quellen ein, wenn er abgeschlossen ist, dann sind die Wiki-Änderungen in Sammel-Commits nach PROJ-115 zusammengefasst.
- [ ] AK-39: Angenommen eine Quelle, deren Text die konfigurierte Kontextgrenze um ein Mehrfaches übersteigt, wenn sie eingespielt wird, dann bekommt der LLM-Mock den Text in mehreren Abschnitten, kein Teil des Volltexts wird ausgelassen, und `wiki` steht auf `done`.
- [ ] AK-62: Angenommen eine Quelle, deren Text allein unter der Kontextgrenze liegt, aber zusammen mit Steuerdatei, Kandidatenseiten (z. B. 12 Seiten mit je 80 Aussagen) und der reservierten Antwortlänge das konfigurierte Kontextfenster des LLM übersteigt, wenn sie eingespielt wird, dann ist jede Anfrage an den LLM-Mock kleiner als das Kontextfenster (geprüft mit derselben Tokenzählung bzw. einer sicheren Abschätzung), und `wiki` steht auf `done`. Weniger oder gekürzte Kandidatenseiten bzw. kleinere Abschnitte sind erlaubt; Aussagen und Quellenlinks anderer Quellen auf den Seiten gehen nicht verloren.
- [ ] AK-63: Angenommen das Kontextfenster des LLM ist auf einen anderen Wert eingestellt (z. B. 65.536 statt 32.768 Tokens), wenn der Dienst startet, dann richtet sich die Größe der Anfragen nach diesem Wert, ohne Codeänderung.
- [ ] AK-64: Angenommen das LLM-Gateway lehnt eine Anfrage trotzdem wegen Kontextüberlaufs ab (Meldung „exceeds the available context size“), wenn der Dienst die Antwort verarbeitet, dann verkleinert er die Anfrage und versucht es erneut; ein Kontextüberlauf führt nie zu `failed_permanent`. Lässt sich die Anfrage nicht weiter verkleinern, steht `wiki` auf `failed` mit verständlicher Meldung (Grund: zu groß), ohne den Zähler bis `failed_permanent` zu erhöhen.
- [ ] AK-65: Angenommen nach dem Deploy stehen `wiki`-Einträge auf `failed` oder `failed_permanent` mit einer Kontextüberlauf-Meldung, wenn der Dienst startet, dann setzt er genau diese einmalig auf `pending` zurück (Fehlversuche auf 0); Einträge mit anderen Fehlern bleiben unverändert. Ein zweiter Start setzt nichts erneut zurück, was inzwischen anders fehlgeschlagen ist. Die Anzahl steht im Log.

### Fehler und Nebenläufigkeit
- [ ] AK-40: Angenommen das LLM-Gateway ist nicht erreichbar, wenn der Dienst eine Quelle übernehmen will, dann gibt er sie ohne Fehlversuch zurück (`pending`), schreibt eine Warnung ins Log und macht nach Rückkehr selbstständig weiter.
- [ ] AK-41: Angenommen der LLM-Mock antwortet mit ungültigem Format oder überschreitet die Zeitgrenze, wenn der Dienst die Quelle verarbeitet, dann steht `wiki` auf `failed` mit Meldung und Backoff, das Wiki ist unverändert, und es gibt keinen Commit; nach 5 Fehlversuchen `failed_permanent`.
- [ ] AK-42: Angenommen ein Ingest ändert drei Seiten und bricht beim Schreiben der dritten ab (z. B. Absturz), wenn der Dienst neu startet, dann ist keine der drei Seiten teilweise geändert committet, und die Quelle wird erneut eingespielt.
- [ ] AK-43: Angenommen eine Quell-Markdown ist nach PROJ-115 gesperrt (ungültiges Frontmatter), wenn der Dienst läuft, dann übernimmt er `wiki` nicht, und das Wiki bleibt unverändert.
- [ ] AK-44: Angenommen eine Wiki-Seite mit ungültigem Frontmatter, die ein Ingest ändern müsste, wenn der Dienst läuft, dann wird die Seite nicht überschrieben, keine zweite Seite zur selben Entität angelegt, die Quelle geht auf `failed` mit Hinweis auf die Seite, und im Log steht eine Warnung.
- [ ] AK-45: Angenommen Parallelität 2 und zwei Quellen, die dieselbe Organisationsseite ergänzen, wenn beide gleichzeitig laufen, dann enthält die Seite danach die Aussagen beider Quellen, und es gibt zwei Commits, die jeweils nur die Änderungen ihrer Quelle enthalten.
- [ ] AK-46: Angenommen ein Mensch ändert eine Wiki-Seite im Repo (ohne Commit), wenn das System die Änderung erkennt, dann wird sie committet, keine Stufe einer Quelle wird zurückgesetzt, `manual` wird nirgends gesetzt, und ein späterer Ingest darf die Seite überschreiben.

### Neuaufbau
- [ ] AK-47: Angenommen ein Neuaufbau ab `wiki` wird vom Admin angestoßen, wenn er startet, dann ist der Inhalt von `wiki/` (außer `SCHEMA.md` und `README.md`) in einem Commit entfernt, `SCHEMA.md` ist unverändert, alle berechtigten Quellen stehen auf `wiki` = `pending` und werden chronologisch im Zeitfenster neu eingespielt.
- [ ] AK-48: Angenommen ein Neuaufbau ab `classify`, wenn er läuft, dann wird `wiki/` nicht geleert; die betroffenen Quellen werden nach „Quelle geändert“ erneut eingespielt.
- [ ] AK-49: Angenommen die interne Schnittstelle, wenn man sie von außerhalb des Docker-Netzes (über nginx) aufrufen will, dann ist sie nicht erreichbar.

### Steuerdatei und epistemische Zustände
- [ ] AK-53: Angenommen `wiki/SCHEMA.md` existiert, wenn ein Ingest das LLM aufruft, dann enthält jeder Aufruf an den LLM-Mock den aktuellen Inhalt von `SCHEMA.md`.
- [ ] AK-54: Angenommen ein Mensch ändert `SCHEMA.md` (ohne Commit), wenn das System die Änderung erkennt, dann ist sie als Hand-Änderung committet, der nächste Ingest schickt die neue Fassung an den LLM-Mock, keine Stufe einer Quelle wird zurückgesetzt, und bestehende Seiten bleiben unverändert.
- [ ] AK-55: Angenommen eine von Hand geänderte `SCHEMA.md`, wenn der Dienst neu startet oder ein Ingest läuft, dann überschreibt der Dienst sie nicht.
- [ ] AK-56: Angenommen `SCHEMA.md` ist leer oder nicht lesbar, wenn der Dienst eine Quelle übernehmen will, dann gibt er sie ohne Fehlversuch zurück, schreibt eine Warnung ins Log, und der Healthcheck meldet „unhealthy“ mit Grund; nach Reparatur läuft der Ingest selbstständig weiter.
- [ ] AK-57: Angenommen die erste Fassung von `SCHEMA.md`, wenn man sie liest, dann enthält sie die Seitentypen dieser Spec mit ihrem Aufbau, die sieben epistemischen Zustände, die Widerspruchsregel, die Regeln zu Belegen, zeitlicher Entwicklung, Konfliktprioritäten, Sprache und Namen, und keine Abschnitte zu `raw/`-Ordnern, `sources/`-Seiten, `log.md`, Query, Web-Recherche oder Obsidian.
- [ ] AK-58: Angenommen der LLM-Mock liefert Aussagen in allen sieben Zuständen, wenn sie geschrieben sind, dann ist jeder Zustand auf der Seite einheitlich und maschinenlesbar markiert wie in `wiki/README.md` beschrieben, und jede dieser Aussagen hat mindestens einen Quellenlink.
- [ ] AK-59: Angenommen eine Seite mit „Kündigungsfrist 3 Monate“ aus Quelle A und eine neue Quelle B mit „Kündigungsfrist 1 Monat“, wenn der LLM-Mock einen Widerspruch liefert, dann stehen beide Aussagen mit ihrer Quelle auf der Seite, als Widerspruch markiert, und keine ist entfernt.
- [ ] AK-60: Angenommen eine Seite mit Aussagen aus Quelle A, wenn beim Ingest von Quelle B der LLM-Mock eine Synthese mit Links auf A und B liefert, dann wird sie geschrieben (A ist auf der Seite bereits belegt).
- [ ] AK-61: Angenommen der LLM-Mock löscht beim Ingest von Quelle B eine Aussage, die nur Quelle A belegt, wenn der Dienst die Antwort prüft, dann wird die Änderung abgelehnt (`wiki` → `failed`) — nur Beiträge der verarbeiteten Quelle dürfen entfernt werden; Aussagen anderer Quellen dürfen nur als Widerspruch oder Veraltet markiert werden.

### Live-Tests nach Deploy
- [ ] AK-50 (Live-Test nach Deploy): Stichprobe von 30–50 Quellen über den Einzel-Anstoß, gemischt aus Rechnungen, Verträgen, Kontoauszügen, Wertpapierabrechnungen, Analyse-Dokumenten und `important`-Mails, davon mindestens 5 englische und 5 chinesische: der Mensch prüft Seitenwahl, Richtigkeit der Aussagen, Quellenlinks, deutsche Formulierung und Namen/Aliase; danach Freigabe des Bestands.
- [ ] AK-51 (Live-Test nach Deploy): Während der Ingest läuft, ist die Chat-Antwortzeit nicht spürbar schlechter als ohne Ingest (Vergleich wie bei PROJ-125).
- [ ] AK-52 (Live-Test nach Deploy): Ein neu abgelegtes Dokument und eine neue `important`-Mail stehen innerhalb von 24 h im Wiki.

## Edge Cases
- EC-1: Quelle nennt eine Organisation nur am Rand (z. B. Logo eines Zahlungsdienstleisters) → keine eigene Seite.
- EC-2: Zwei verschiedene Organisationen mit fast gleichem Namen (z. B. zwei Stadtwerke in verschiedenen Städten) → das LLM entscheidet anhand weiterer Merkmale (Adresse, Kundennummer); eine falsche Zusammenlegung oder Dublette ist korrigierbar über PROJ-130 oder Neuaufbau.
- EC-3: Wertpapier ohne ISIN und ohne WKN → Seite über den Namen; taucht später die ISIN auf, wird sie ergänzt, keine zweite Seite.
- EC-4: Kontoauszug mit hunderten Buchungen → nur Konto-Stammdaten und ggf. datierter Saldo ins Wiki, keine Buchungen.
- EC-5: Quelle wird geändert, während ihr Ingest läuft → das Ergebnis wird verworfen bzw. die Quelle danach erneut eingespielt; das Wiki entspricht am Ende der neuen Fassung.
- EC-6: Quelle wird gelöscht, bevor ihr erster Ingest lief → kein Ingest, keine Beiträge, kein Fehler.
- EC-7: Dieselbe Quelle an mehreren Fundorten bzw. als Anhang mehrerer Mails → genau ein Ingest, Quellenlink über die eine `id`.
- EC-8: Mensch löscht eine Wiki-Seite im NAS-Ordner → Löschung wird committet; spätere Ingests dürfen die Seite neu anlegen.
- EC-9: Container-Neustart während eines Sammel-Commits → keine halben Commits, wie PROJ-115 EC-7.
- EC-10: Zeitfenster endet während eines Bestands-Ingests → der laufende Ingest darf zu Ende laufen, danach keine neue Bestandsquelle.
- EC-11: Quelle mit gemischten Sprachen (z. B. deutsches Anschreiben, englischer Vertragsanhang) → Wiki auf Deutsch, Belege auf dieselbe Quelle.
- EC-12: Eine einzelne Kandidatenseite ist allein schon so groß, dass sie mit der Quelle nicht ins Kontextfenster passt (z. B. Organisation mit 300 Rechnungen) → das LLM bekommt nur die für die Quelle relevanten Teile der Seite; beim Schreiben bleiben alle übrigen Aussagen und Quellenlinks der Seite erhalten (wie „Große Quellen und große Seiten“).
- EC-13: Kontextüberlauf in einem Abschnitt einer mehrteiligen Quelle → nur dieser Abschnitt wird verkleinert; die übrigen Abschnitte und das Ergebnis der Quelle bleiben vollständig.

## Technische Anforderungen
- Testbar ohne GPU und ohne Produktivsysteme: LLM-Gateway als Mock, temporäres Git-Repo im Job-Ordner, Wegwerf-Postgres/Redis.
- Ausschließlich lokales LLM über `alice-llm-gateway` mit Hintergrund-Priorität und `enable_thinking=false`; keine Cloud-Aufrufe.
- Keine neue Queue-/Event-Infrastruktur (PostgreSQL = Zustand, Redis nur Queue/Lock).
- Konfigurierbar: Wiki-Sprache (Standard Deutsch), Parallelität (Standard 1), Freigabe des Bestands (Standard gesperrt), Zeitfenster des Bestands (Standard 01:00–06:00), Zeitgrenze je LLM-Aufruf, Kontextgrenze für die Abschnittsbildung, Abfragefrist. Neue Variablen nur als Platzhalter in `.env.example`.
- Interne Schnittstelle nur im Docker-Netz, keine nginx-Route.
- Keine echten Namen, Adressen, Kontonummern, ISINs aus dem Haushalt im Code oder in Testdaten.

## Offene Fragen
- Keine

## Product Decisions
- Quellen: alle Dokumente, Mails nur `important`; Bilder, Audio, Video ausgenommen. Werbung/Social/Spam und ~52.000 Bildbeschreibungen würden das Wiki fluten und GPU-Zeit kosten, ohne Fakten zu liefern (2026-12-01)
- Seitentypen Person, Organisation, Vertrag, Konto/Depot, Wertpapier, Ort, Thema, Index; Seiten nur für Entitäten, die als Partei auftreten bzw. Bezug zum Haushalt haben, nicht für jede Erwähnung (2026-12-01)
- Wertpapiere als eigener Seitentyp je ISIN, getrennt von Depots: zu einem Wertpapier gehören meist mehrere Dokumente (Abrechnungen, Analysen), und es kann in mehreren Depots liegen. Analysen fließen als datierte Kernaussagen ein. Keine berechneten Bestände oder Kurse, exakte Zahlen bleiben in PostgreSQL (2026-12-01)
- Quellenlink je Aussage über die Quell-`id`, Seitenlinks über stabile Seiten-ID; Format legt die Factory fest und dokumentiert es in `wiki/README.md` (2026-12-01)
- Zeitliche Entwicklung statt Überschreiben: ältere Aussage bleibt mit Quelle und wird als „Veraltet“ markiert (2026-12-01)
- Steuerung über eine vom Menschen gepflegte Steuerdatei `wiki/SCHEMA.md` (Prinzip „LLM Wiki“ nach Karpathy), erste Fassung aus der eigenen Vorlage `docs/planning/SCHEMA.md`: Regeln sind lesbar und ohne Code-Änderung anpassbar. Technisches Format bleibt im Dienst, damit Hand-Änderungen nichts brechen; Prüfung der LLM-Antwort setzt der Dienst unabhängig von `SCHEMA.md` durch (2026-12-01)
- Vorlage angepasst: keine Quellenseiten (die Quell-Markdown ist die Quellenseite), kein `log.md` (Git + Register-Ereignisse; bei ~10.000 Ingests sonst riesig), keine Query/Web-Recherche (PROJ-132 bzw. local-first: Cloud-Ergebnisse fließen nicht ins Wiki), kein Obsidian (wird nicht genutzt; Format optimiert für PROJ-131/132) (2026-12-01)
- Epistemische Zustände Fakt, Synthese, Interpretation, Hypothese, Offene Frage, Widerspruch, Veraltet; auch unsichere Aussagen tragen einen Quellenlink. Widersprüche auf der bearbeiteten Seite markiert schon der Ingest, nie stilles Entfernen; seitenübergreifende Widersprüche bleiben bei PROJ-130 (2026-12-01)
- Quellenlinks erlaubt auf die verarbeitete Quelle, ihre `parents`-Mails und auf der Seite bereits belegte Quellen — nötig für Synthese und Widerspruch, verhindert trotzdem erfundene Belege (2026-12-01)
- Aufgabenteilung: Ingest macht nur, was an der einen Quelle hängt (schreiben, ersetzen, entfernen, Widerspruch/Veraltet auf der bearbeiteten Seite markieren); Widersprüche, leere/verwaiste Seiten, Dubletten, kaputte Links und Index-Konsistenz übernimmt PROJ-130. Der Ingest darf leere Seiten oder Dubletten hinterlassen (2026-12-01)
- Ablage `wiki/` im Repo der Quelle der Wahrheit, ein Commit je Ingest; Hand-Änderungen am Wiki werden committet, aber nicht geschützt (Wiki ist reines LLM-Erzeugnis, Korrekturen in der Quell-Markdown) (2026-12-01)
- Bestand nur nach Freigabe durch den Admin nach Stichprobe, nur im Nachtfenster, chronologisch alt → neu; neue Quellen rund um die Uhr mit Vorrang. Erfahrung aus PROJ-118/125: lange LLM-Läufe blockieren sonst den Chat; chronologische Reihenfolge ergibt die zeitliche Entwicklung richtig (2026-12-01)
- Wiki-Sprache Deutsch (konfigurierbar, ein Wiki): das Wiki ist ein gemeinsamer Bestand, keine Antwort an einen Nutzer. Das LLM übersetzt beim Ingest direkt, kein eigener Übersetzungsschritt; Quell-Markdown bleibt im Original (2026-12-01)
- Nicht-lateinische Namen: Seitentitel lateinisch (offizieller Name, sonst Pinyin/Umschrift), Originalschrift und Varianten als Aliase, damit spätere Quellen dieselbe Seite finden (2026-12-01)
- Mails: Voraussetzung `classify` = `done` mit `important`; Dokumente auch bei `classify` = `failed_permanent` aus dem Volltext; kein Warten auf `database` (2026-12-01)
- Neuaufbau ab `wiki` verwirft das Wiki und baut chronologisch neu, nur auf Admin-Anstoß; keine neue Abgleich-Ebene in PROJ-120, weil Quellen ohne Aussagen legitim sind; stattdessen Ereignis je Ingest an der Quelle (2026-12-01)
- Bugfix Kontextüberlauf (AK-62 bis AK-65, EC-12, EC-13): Im Betrieb scheiterten bis 2026-12-09 145 Quellen (80 Dokumente, 65 Mails) dauerhaft, weil die Anfrage 33.000 bis 72.000 Tokens groß war und das Kontextfenster (32.768) überstieg. Begrenzt war nur der Quelltext, nicht die Gesamtgröße mit Kandidatenseiten. Das widersprach schon „Kein Ingest scheitert allein an der Länge“; AK-39 deckte nur den Quelltext ab. Betroffene Einträge werden nach dem Deploy automatisch einmalig zurückgesetzt statt per Hand (2026-12-09)
