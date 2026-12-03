# PROJ-131: Wiki-Ansicht in der WebApp

**Erstellt:** 2026-12-03
**Phase:** 4.3

<!-- Der Status steht nur in features/INDEX.md. Diese Datei schreibt nur der Mensch (/write-spec, /refine). -->

## Abhängigkeiten
- Benötigt: PROJ-129 (Wiki-Ingest) — Wiki-Ordner `wiki/` im Repo der Quelle der Wahrheit, Seitentypen mit Unterordnern und Index-Seiten, Startseite, Seiten-Frontmatter (`type`, `id`, `title`, `aliases`, `sources`, `idents`), Aussagen mit maschinenlesbarem Zustand (`state`, `date`, `by`), Quellenlinks `src:<quell-id>`, Seitenlinks `page:<seiten-id>`. Maßgeblich ist das Format in `wiki/README.md`.
- Benötigt: PROJ-130 (Wiki-Lint) — Prüfbericht `wiki/LINT.md`, zusammengeführte Seiten-IDs (`merged_ids`)
- Benötigt: PROJ-128 (Such-Tools als Service) — Details zu einer Quelle nach Quell-`id` (Titel, Art, Datum, Zusammenfassung, Text aus der Quell-Markdown mit Obergrenze und Seitenangabe, Mail-Metadaten, Anhänge/`parents`), Vorschaubilder nach Quell-`id`
- Benötigt: PROJ-115 (Quelle-der-Wahrheit-Repo + Quellen-Register) — Auflösen von Quell-IDs, `deleted`, Pfad der Quell-Markdown
- Benötigt: PROJ-121 (Rollenmodell Haushalt) — Rollen `admin`/`haushalt`/`guest`
- Grundlage für: PROJ-132 (Wiki-Tool) und PROJ-135 (Agent-Schritte) — können aus dem Chat auf `/wiki/<seiten-id>` verlinken

## Überblick
PROJ-131 macht das LLM-Wiki in der WebApp lesbar. Es gibt dafür eine eigene Seite `/wiki`, die nur liest. Links liegt ein Navigationsbaum mit Suche, in der Mitte die gerenderte Wiki-Seite, rechts ein Quellenpanel. Das Panel öffnet sich beim Klick auf einen Quellenlink und zeigt die Quelle mit Zusammenfassung und Text aus der Quell-Markdown.

Das Wiki ist reines LLM-Erzeugnis. Korrekturen gehen in die Quell-Markdown, nie ins Wiki; deshalb gibt es keinen Editor. Ein gemeinsames Wiki für `haushalt` und `admin`, ohne gefilterte Sichten. `guest` hat keinen Zugriff.

Getestet wird mit einem temporären Git-Repo mit Test-Wiki und Test-Quell-Markdowns, Wegwerf-Postgres/Redis, PROJ-128 (bzw. einem Mock davon) und im Browser.

```
┌─────────────────┬──────────────────────────────┬──────────────────┐
│ 🔍 Suche        │ Stadtwerke Musterstadt GmbH  │ Quelle  ✕        │
│ ⌂ Startseite    │ Organisation · 12 Quellen    │ [Vorschaubild]   │
│ ▸ Personen (4)  │                              │ Rechnung 01/2026 │
│ ▾ Organis.(142) │ ## Verträge                  │ Zusammenfassung… │
│   Stadtwerke …  │ - Strom → [Vertrag X] [📄]   │ Text …           │
│   Telekom …     │ - 35 €/Monat [📄] ⚠Widerspr. │                  │
│ ▸ Verträge (37) │                              │                  │
│ …               │                              │                  │
│ Wiki-Prüfbericht│                              │                  │
└─────────────────┴──────────────────────────────┴──────────────────┘
```

## User Stories
- Als Haushaltsmitglied möchte ich das Wiki in der WebApp lesen und über die Links zwischen den Seiten navigieren, damit ich mir Zusammenhänge (Firma → Vertrag → Konto) erschließen kann.
- Als Haushaltsmitglied möchte ich alle Seiten nach Typ geordnet wie in einer Ordnerstruktur sehen, damit ich ohne Suchbegriff stöbern kann.
- Als Haushaltsmitglied möchte ich nach Namen, Aliasen, Kennungen (ISIN, Vertragsnummer, IBAN) und Text suchen, damit ich eine Seite schnell finde.
- Als Haushaltsmitglied möchte ich zu jeder Aussage die Quelle mit Zusammenfassung und Text sehen, ohne die Wiki-Seite zu verlassen, damit ich die Aussage prüfen kann.
- Als Haushaltsmitglied möchte ich auf einen Blick erkennen, ob eine Aussage Fakt, Ableitung, Vermutung, offene Frage, Widerspruch oder veraltet ist.
- Als Haushaltsmitglied möchte ich sehen, welche Seiten auf die aktuelle Seite verlinken und auf welchen Quellen sie beruht.
- Als Haushaltsmitglied möchte ich den nächtlichen Prüfbericht des Wikis lesen.
- Als Haushaltsmitglied möchte ich eine Wiki-Seite als Lesezeichen speichern und über einen Link aus dem Chat öffnen; der Link funktioniert auch nach einer Zusammenführung von Seiten.
- Als Gast möchte ich das Wiki weder sehen noch erreichen können.

## Fachliches Modell

### Ort und Zugang
- Eigene Seite `/wiki` in der WebApp. Jede Wiki-Seite hat eine eigene, verlinkbare URL `/wiki/<seiten-id>`; `/wiki` ohne ID zeigt die Startseite des Wikis (`wiki/index.md`).
- Einstieg über einen Eintrag „Wiki“ in der UserCard der Sidebar, sichtbar für `haushalt` und `admin`.
- `guest` sieht keinen Eintrag; ein Aufruf von `/wiki` leitet ihn weiter wie bei anderen gesperrten Bereichen. Nicht angemeldet → Login.
- Alle Daten (Seiten, Baum, Suche, Prüfbericht, Quellendetails) sind serverseitig auf `haushalt`/`admin` beschränkt; `guest` bekommt 403.
- Nur lesen: keine Aktion in der Ansicht verändert das Wiki, das Repo oder eine Quelle.

### Navigationsbaum (links)
- Oben das Suchfeld, darunter die Startseite.
- Darunter die Seitentypen (Personen, Organisationen, Verträge, Konten/Depots, Wertpapiere, Orte, Themen) als aufklappbare Ordner mit Anzahl der Seiten, darin die Seiten alphabetisch nach Titel.
- Der Baum wird aus den Seiten selbst gebaut (Typ und Titel aus dem Frontmatter), nicht aus den `index.md`-Dateien; er ist damit vollständig, auch wenn eine Index-Seite hinterherhinkt.
- Ein Klick auf einen Ordner zeigt die Index-Seite des Typs, ein Klick auf eine Seite zeigt die Seite.
- Ganz unten ein Eintrag „Wiki-Prüfbericht“ mit dem Datum des letzten Laufs.
- `wiki/SCHEMA.md` und `wiki/README.md` erscheinen nicht.
- Die aktuell angezeigte Seite ist im Baum hervorgehoben.

### Suche
- Ein Suchfeld oben im Baum; Suche während des Tippens ab 2 Zeichen. Leeren des Felds zeigt wieder den Baum.
- Findet Seiten über **Titel, Aliase, Kennungen** (ISIN, WKN, Vertrags-, Kunden-, Konto-/Depotnummer, IBAN) und den **Volltext** der Seite. Groß-/Kleinschreibung egal; Aliase in Originalschrift werden mitgesucht (z. B. „华为“).
- Kennungen liegen in `idents` teils nur als gekürzter Hash (IBAN, Konto-/Depotnummer, PROJ-129). Die Suche nach einer vollständig eingegebenen IBAN bzw. Konto-/Depotnummer muss trotzdem die Seite finden (Eingabe wird wie in PROJ-129 normalisiert und umgerechnet); Leerzeichen in IBANs spielen keine Rolle.
- **Mehrere Wörter:** Der Suchbegriff wird an Leerzeichen in Wörter zerlegt. Eine Seite trifft, wenn jedes Wort vorkommt — in beliebiger Reihenfolge, verteilt über Titel, Aliase, Kennungen und Volltext. Jedes Wort darf Teil eines längeren Worts sein („ING Depot“ findet „Direkt-Depot ING-DiBa“, „enercity Wärmepumpe“ findet „Kaufvertrag Wärmepumpe enercity“). Eine Kennung mit Leerzeichen (z. B. eine IBAN in Vierergruppen) gilt als ein Begriff und wird wie bisher normalisiert, nicht zerlegt.
- **Rangfolge:** (1) exakte Wortfolge in Titel, Alias oder Kennung, (2) alle Wörter in Titel, Alias oder Kennung, (3) Wörter (auch) im Volltext.
- **Teiltreffer:** Trifft bei mehreren Wörtern keine Seite alle Wörter, erscheinen Seiten, die mindestens die Hälfte der Wörter enthalten, sortiert nach Anzahl gefundener Wörter, unter der Überschrift „Keine exakten Treffer, ähnliche Seiten:“; je Teiltreffer ist erkennbar, welche Wörter fehlen. Bei einem einzelnen Wort gibt es keine Teiltreffer.
- Ergebnisse als Liste anstelle des Baums: Seitentyp, Titel, kurzer Textausschnitt mit hervorgehobenem Suchbegriff bzw. hervorgehobenen Wörtern.
- Keine Treffer (auch keine Teiltreffer) → „Keine Wiki-Seite gefunden“.

### Seitenanzeige (Mitte)
- **Seitenkopf:** Titel, Seitentyp, Aliase (gekürzt, aufklappbar), Anzahl der Quellen; Datum der letzten Änderung, falls einfach ermittelbar (sonst entfällt es).
- Inhalt als gerendertes Markdown mit Abschnitten; bei langen Seiten ein Inhaltsverzeichnis der Abschnitte (Schwelle legt die Factory fest).
- **Epistemische Zustände** (aus dem maschinenlesbaren Kommentar der Aussage, Format laut `wiki/README.md`):
  - Fakt: kein Badge, normaler Text
  - Synthese, Interpretation, Hypothese, Offene Frage: dezentes Badge mit dem Zustandsnamen vor der Aussage
  - Widerspruch: auffällig in Warnfarbe hervorgehoben
  - Veraltet: abgeschwächt (grau) mit Badge „Veraltet“; verweist die Aussage auf eine neuere (`by`), führt ein Link zu dieser Aussage auf der Seite. Veraltete Aussagen bleiben sichtbar (nicht eingeklappt).
  - Der maschinenlesbare Kommentar wird nie angezeigt. Fehlt er oder ist er unlesbar, gilt die Aussage als Fakt.
- **Quellenlinks** (`src:<quell-id>`): kleine Chips mit Art-Symbol (Dokument/Mail) und Datum der Quelle; Titel beim Überfahren mit der Maus. Klick öffnet das Quellenpanel.
  - Gelöschte Quelle (`deleted`): Chip durchgestrichen, öffnet trotzdem das Panel.
  - Unbekannte Quell-ID: Chip „unbekannte Quelle“, nicht klickbar.
- **Seitenlinks** (`page:<seiten-id>`): normale Links, führen zur Zielseite. Links auf zusammengeführte IDs führen zur verbleibenden Seite. Kaputte Seitenlinks werden als Klartext angezeigt.
- **Index-Seiten und Startseite** werden wie normale Seiten angezeigt; ihre Seitenlinks sind klickbar.
- **„Verlinkt von“** am Ende der Seite: alle Seiten, die auf diese Seite verlinken, gruppiert nach Typ.
- **„Quellen dieser Seite“** einklappbar am Ende: alle Quellen aus `sources` mit Titel, Art und Datum; Klick öffnet das Quellenpanel.
- **Sprache:** Bedienelemente, Badges, Hinweise und Fehlermeldungen laufen über die i18n-Schicht und folgen der Spracheinstellung des Nutzers. Der Wiki-Inhalt wird unverändert angezeigt (keine Übersetzung).
- **Sicherheit:** Der Inhalt stammt vom LLM. Gerendertes Markdown führt kein HTML und kein Skript aus; Links mit anderen Schemata als `src:`, `page:` und `http(s):` werden nicht als ausführbare Links gerendert.

### Quellenpanel (rechts)
- Öffnet sich beim Klick auf einen Quellen-Chip oder einen Eintrag in „Quellen dieser Seite“; die Wiki-Seite bleibt sichtbar. Schließen über ✕. Ein weiterer Klick auf eine andere Quelle ersetzt den Inhalt.
- Zeigt, was PROJ-128 zu der Quelle liefert:
  - Vorschaubild, Titel, Art, Datum; bei Mails Absender und Empfänger
  - deutsche Zusammenfassung
  - Text der Quell-Markdown (nur lesen, gerendert, gleiche Sicherheitsregeln wie oben). Ist er länger als die Obergrenze von PROJ-128, steht ein Hinweis „gekürzt“ und eine Möglichkeit, weitere Seiten bzw. den nächsten Abschnitt nachzuladen.
  - Verbundene Quellen: bei einer Mail ihre Anhänge, bei einem Anhang die Mail(s) aus `parents`; ein Klick öffnet sie im selben Panel.
  - Pfad der Quell-Markdown im Repo (zum Auffinden auf dem NAS).
- Gelöschte Quelle: Hinweis „Quelle wurde gelöscht“; Inhalt wird angezeigt, soweit vorhanden.
- Gesperrte Quell-Markdown (ungültiges Frontmatter, PROJ-115): was PROJ-128 liefert, mit dessen Hinweis.
- Kein „Original öffnen“ bzw. Herunterladen der Originaldatei.

### Prüfbericht und zusammengeführte Seiten
- **Prüfbericht:** `wiki/LINT.md` wird wie eine Wiki-Seite gerendert, Seitenlinks klickbar, für `haushalt` und `admin`, ohne Aktionen. Fehlt die Datei: „Noch kein Prüfbericht vorhanden“. Ist der letzte Lauf älter als 36 h: dezenter Hinweis.
- **Zusammengeführte Seiten:** `/wiki/<id>` mit einer ID aus `merged_ids` einer Seite zeigt die verbleibende Seite mit dem Hinweis „Diese Seite wurde mit ‚<Titel>‘ zusammengeführt“ (Titel der aufgelösten Seite, soweit bekannt; sonst ohne Titel); die URL wird auf die ID der verbleibenden Seite umgestellt.
- **Unbekannte Seiten-ID:** „Seite nicht gefunden“ mit Link zur Startseite und dem Suchfeld.

### Mobil
- Der Baum (mit Suche) ist ein ausklappbares Sheet wie die Chat-Sidebar.
- Das Quellenpanel öffnet sich als Vollbild-Sheet über der Wiki-Seite.

### Aktualität, Tempo, Fehler
- Die Ansicht zeigt den Stand des Repos beim Laden. Änderungen durch Ingest oder Lint werden nach Neuladen bzw. beim Wechsel der Seite sichtbar; kein Live-Update während des Lesens. Ein Zwischenspeicher ist erlaubt, wenn neue Commits spätestens nach 1 Minute sichtbar sind.
- Leeres Wiki (nur Startseite/Index-Seiten oder `wiki/` fehlt): Hinweis „Das Wiki wird noch aufgebaut“, der Baum zeigt die leeren Typ-Ordner.
- Seite mit ungültigem Frontmatter: erscheint im Baum unter ihrem Ordner (bzw. nach Ablageort) mit Warnsymbol; beim Öffnen wird ihr Inhalt als einfaches Markdown mit Hinweis „Seite fehlerhaft, wird im Prüfbericht gemeldet“ angezeigt.
- Repo/NAS nicht erreichbar: verständliche Fehlermeldung mit „Erneut versuchen“; der Rest der WebApp bleibt nutzbar.
- Quellendetails (PROJ-128) nicht erreichbar: die Wiki-Seite funktioniert weiter; Chips zeigen dann nur die Quell-ID, das Quellenpanel einen Fehler mit „Erneut versuchen“.
- Die Ansicht liest nur Dateien unter `wiki/` (und Quellendetails über PROJ-128); keine anderen Repo-Pfade, keine Pfade aus der URL.

## Außerhalb des Umfangs
- „Original öffnen“ bzw. Herunterladen von PDF, Foto, `.eml` oder Office-Datei (kein eigener Roadmap-Eintrag, siehe Product Decisions)
- Wiki-Treffer oder Wiki-Links im Chat anzeigen (PROJ-132, PROJ-135); PROJ-131 liefert nur die verlinkbaren URLs
- Bearbeiten, Kommentieren, „Fehler melden“ im Wiki; Anzeige oder Bearbeitung von `SCHEMA.md` und `README.md`
- Änderungshistorie bzw. Git-Versionen einer Seite, Vergleich von Fassungen
- Graph-Ansicht der Verknüpfungen
- Export, Drucken, PDF
- Übersetzung des Wiki-Inhalts in die Nutzersprache
- Semantische Suche, Tippfehler-Toleranz, Suche in den Quellen (dafür Chat/PROJ-128)
- Filter über das ganze Wiki nach Zustand („alle Widersprüche“, „alle offenen Fragen“)
- Live-Aktualisierung einer geöffneten Seite
- Aktionen im Prüfbericht (Zusammenführen, Erneut prüfen …)
- Sprachsteuerung bzw. Voice-Ausgabe des Wikis
- Rollengefilterte Wiki-Sichten

## Akzeptanzkriterien

### Zugang
- [ ] AK-1: Angenommen ein angemeldeter Nutzer mit Rolle `haushalt` bzw. `admin`, wenn er die UserCard öffnet, dann gibt es einen Eintrag „Wiki“, der zu `/wiki` führt.
- [ ] AK-2: Angenommen ein angemeldeter `guest`, wenn er die UserCard öffnet, dann gibt es keinen Eintrag „Wiki“; ruft er `/wiki` oder `/wiki/<seiten-id>` direkt auf, wird er weitergeleitet, und jeder Aufruf der Wiki-Schnittstelle (Seite, Baum, Suche, Prüfbericht, Quellendetails) antwortet mit 403.
- [ ] AK-3: Angenommen ein nicht angemeldeter Aufruf von `/wiki`, wenn die Seite lädt, dann landet er auf dem Login; die Wiki-Schnittstelle antwortet ohne gültiges JWT mit 401.
- [ ] AK-4: Angenommen ein Test-Wiki, wenn ein `haushalt`-Nutzer die Ansicht vollständig bedient (Seiten öffnen, suchen, Panel öffnen, Prüfbericht lesen), dann ist kein Commit entstanden und keine Datei im Repo verändert.

### Baum und Navigation
- [ ] AK-5: Angenommen ein Test-Wiki mit Seiten aller sieben Typen, wenn `/wiki` geöffnet wird, dann zeigt die Mitte die Startseite, und der Baum zeigt Suchfeld, Startseite, die sieben Typ-Ordner mit korrekter Anzahl und unten „Wiki-Prüfbericht“; `SCHEMA.md` und `README.md` erscheinen nicht.
- [ ] AK-6: Angenommen ein Typ-Ordner wird aufgeklappt, wenn man die Einträge prüft, dann stehen dort alle Seiten dieses Typs alphabetisch nach Titel; ein Klick auf eine Seite zeigt sie in der Mitte, und die URL ist `/wiki/<seiten-id>`.
- [ ] AK-7: Angenommen eine Seite existiert, die in der `index.md` ihres Typs fehlt, wenn der Baum geladen wird, dann erscheint sie trotzdem im Ordner ihres Typs.
- [ ] AK-8: Angenommen ein Klick auf einen Typ-Ordner, wenn die Mitte lädt, dann zeigt sie die Index-Seite des Typs mit klickbaren Seitenlinks.
- [ ] AK-9: Angenommen die URL `/wiki/<seiten-id>` wird direkt (Lesezeichen) aufgerufen, wenn die Seite lädt, dann zeigt sie diese Seite, und der Eintrag ist im Baum hervorgehoben.
- [ ] AK-10: Angenommen ein Seitenlink `page:<id>` auf einer Seite, wenn man ihn anklickt, dann wird die Zielseite angezeigt, und Zurück im Browser führt zur vorherigen Seite.

### Suche
- [ ] AK-11: Angenommen ein Test-Wiki mit einer Seite „Stadtwerke Musterstadt GmbH“ (Alias „SWM“), wenn „swm“ eingegeben wird, dann erscheint die Seite in der Trefferliste mit Typ, Titel und Ausschnitt; bei Eingabe von nur einem Zeichen wird nicht gesucht.
- [ ] AK-12: Angenommen eine Seite mit Alias „华为技术有限公司“, wenn „华为“ gesucht wird, dann wird sie gefunden.
- [ ] AK-13: Angenommen eine Wertpapierseite mit ISIN in `idents` und eine Kontoseite, deren IBAN in `idents` nur als Hash steht, wenn die ISIN bzw. die vollständige IBAN (mit oder ohne Leerzeichen) gesucht wird, dann wird jeweils die richtige Seite gefunden.
- [ ] AK-14: Angenommen ein Suchbegriff, der in Seite A im Titel und in Seite B nur im Fließtext steht, wenn gesucht wird, dann steht A vor B, und bei B ist der Begriff im Ausschnitt hervorgehoben.
- [ ] AK-15: Angenommen ein Suchbegriff ohne Treffer, wenn gesucht wird, dann erscheint „Keine Wiki-Seite gefunden“; nach Leeren des Felds ist der Baum wieder sichtbar.
- [ ] AK-47: Angenommen Seiten „Kaufvertrag Wärmepumpe enercity“ und „Direkt-Depot ING-DiBa“, wenn „enercity Wärmepumpe“ bzw. „ING Depot“ gesucht wird, dann wird jeweils die Seite gefunden (Reihenfolge der Wörter egal, Wort als Teil eines längeren Worts).
- [ ] AK-48: Angenommen Seite A enthält „Wärmepumpe enercity“ im Titel, Seite B beide Wörter getrennt im Titel bzw. Alias und Seite C ein Wort im Titel und das andere nur im Volltext, wenn „Wärmepumpe enercity“ gesucht wird, dann ist die Reihenfolge A, B, C.
- [ ] AK-49: Angenommen eine Seite „Vanguard FTSE N.America U.ETF“ und keine Seite mit allen Wörtern von „Vanguard FTSE North America“, wenn danach gesucht wird, dann erscheint die Seite unter „Keine exakten Treffer, ähnliche Seiten:“ mit Kennzeichnung der fehlenden Wörter; eine Seite mit weniger als der Hälfte der Wörter erscheint nicht; ein einzelnes Wort ohne Treffer liefert keine Teiltreffer.
- [ ] AK-50: Angenommen eine Kontoseite, deren IBAN in `idents` nur als Hash steht, wenn die vollständige IBAN in Vierergruppen mit Leerzeichen gesucht wird, dann wird die Seite weiterhin gefunden (die IBAN wird nicht in Wörter zerlegt).

### Seitenanzeige
- [ ] AK-16: Angenommen eine Seite mit Frontmatter (Typ, Titel, Aliase, 12 Quellen), wenn sie angezeigt wird, dann zeigt der Kopf Titel, Typ, Aliase und „12 Quellen“, und kein Frontmatter-Text ist im Inhalt sichtbar.
- [ ] AK-17: Angenommen eine Seite mit je einer Aussage in allen sieben Zuständen, wenn sie angezeigt wird, dann hat die Fakt-Aussage kein Badge, Synthese/Interpretation/Hypothese/Offene Frage je ein Badge mit dem Zustandsnamen, der Widerspruch ist in Warnfarbe hervorgehoben, die veraltete Aussage ist abgeschwächt mit Badge „Veraltet“; kein maschinenlesbarer Kommentar ist sichtbar.
- [ ] AK-18: Angenommen eine veraltete Aussage mit Verweis `by` auf eine neuere Aussage derselben Seite, wenn man den Verweis anklickt, dann springt die Ansicht zur neueren Aussage.
- [ ] AK-19: Angenommen eine Aussage ohne bzw. mit unlesbarem Zustandskommentar, wenn die Seite angezeigt wird, dann wird sie als Fakt ohne Fehler angezeigt.
- [ ] AK-20: Angenommen eine Aussage mit zwei Quellenlinks (Dokument, Mail), wenn sie angezeigt wird, dann stehen zwei Chips mit Art-Symbol und Datum der Quelle daneben, und beim Überfahren erscheint der Titel.
- [ ] AK-21: Angenommen ein Quellenlink auf eine `deleted`-Quelle und einer auf eine unbekannte Quell-ID, wenn die Seite angezeigt wird, dann ist der erste Chip durchgestrichen und klickbar, der zweite als „unbekannte Quelle“ markiert und nicht klickbar.
- [ ] AK-22: Angenommen ein Seitenlink auf eine nicht existierende Seiten-ID, wenn die Seite angezeigt wird, dann steht der Linktext als Klartext da, ohne Fehler.
- [ ] AK-23: Angenommen Seite X wird von den Seiten A (Vertrag) und B (Thema) verlinkt, wenn X angezeigt wird, dann listet „Verlinkt von“ A und B gruppiert nach Typ, mit Links.
- [ ] AK-24: Angenommen eine Seite mit 3 Quellen in `sources`, wenn „Quellen dieser Seite“ aufgeklappt wird, dann stehen dort 3 Einträge mit Titel, Art und Datum, und ein Klick öffnet das Quellenpanel.
- [ ] AK-25: Angenommen eine Seite, deren Inhalt `<script>`, HTML-Event-Attribute und einen `javascript:`-Link enthält, wenn sie angezeigt wird, dann wird kein Skript ausgeführt und kein ausführbarer Link gerendert.
- [ ] AK-26: Angenommen die Spracheinstellung des Nutzers ist Englisch, wenn eine deutsche Wiki-Seite angezeigt wird, dann sind Bedienelemente, Badges und Hinweise englisch, der Wiki-Inhalt unverändert deutsch; im Code stehen keine hart codierten Oberflächentexte.

### Quellenpanel
- [ ] AK-27: Angenommen ein Klick auf einen Chip einer Dokument-Quelle, wenn das Panel öffnet, dann zeigt es Vorschaubild, Titel, Art, Datum, deutsche Zusammenfassung, den Text der Quell-Markdown und den Pfad im Repo; die Wiki-Seite bleibt sichtbar, und ✕ schließt das Panel.
- [ ] AK-28: Angenommen eine Quelle, deren Text die Obergrenze von PROJ-128 übersteigt, wenn das Panel öffnet, dann steht ein Hinweis „gekürzt“, und über das Nachladen lässt sich der weitere Text anzeigen.
- [ ] AK-29: Angenommen eine Mail mit zwei Anhängen, wenn sie im Panel angezeigt wird, dann stehen Absender, Empfänger und beide Anhänge als verbundene Quellen da; ein Klick auf einen Anhang zeigt ihn im selben Panel, und dort ist die Mail als verbundene Quelle verlinkt.
- [ ] AK-30: Angenommen eine `deleted`-Quelle, wenn sie im Panel geöffnet wird, dann steht der Hinweis „Quelle wurde gelöscht“, und der vorhandene Inhalt wird angezeigt.
- [ ] AK-31: Angenommen eine Quell-Markdown, deren Text `<script>` enthält, wenn sie im Panel angezeigt wird, dann wird kein Skript ausgeführt.
- [ ] AK-32: Angenommen das Panel ist offen, wenn man es prüft, dann gibt es keine Schaltfläche zum Öffnen oder Herunterladen des Originals.

### Prüfbericht, zusammengeführte und unbekannte Seiten
- [ ] AK-33: Angenommen `wiki/LINT.md` existiert, wenn „Wiki-Prüfbericht“ angeklickt wird, dann wird er gerendert angezeigt, seine Seitenlinks führen zu den Seiten, und das Datum des letzten Laufs steht am Eintrag im Baum.
- [ ] AK-34: Angenommen `wiki/LINT.md` fehlt, wenn „Wiki-Prüfbericht“ angeklickt wird, dann erscheint „Noch kein Prüfbericht vorhanden“; ist der letzte Lauf älter als 36 h, erscheint ein Hinweis darauf.
- [ ] AK-35: Angenommen Seite X hat `merged_ids` mit der ID von Y, wenn `/wiki/<id-von-Y>` aufgerufen oder ein Link darauf angeklickt wird, dann wird X mit dem Hinweis auf die Zusammenführung angezeigt, und die URL lautet `/wiki/<id-von-X>`.
- [ ] AK-36: Angenommen eine unbekannte Seiten-ID, wenn `/wiki/<id>` aufgerufen wird, dann erscheint „Seite nicht gefunden“ mit Link zur Startseite.

### Fehler und Sonderfälle
- [ ] AK-37: Angenommen ein Repo ohne Wiki-Seiten (nur Startseite/Index-Seiten oder ohne `wiki/`), wenn `/wiki` geöffnet wird, dann erscheint „Das Wiki wird noch aufgebaut“, und der Baum zeigt die leeren Typ-Ordner.
- [ ] AK-38: Angenommen eine Seite mit ungültigem Frontmatter, wenn der Baum lädt, dann steht sie mit Warnsymbol im Baum; beim Öffnen wird ihr Inhalt als einfaches Markdown mit dem Hinweis „Seite fehlerhaft, wird im Prüfbericht gemeldet“ angezeigt, und alle anderen Seiten funktionieren.
- [ ] AK-39: Angenommen das Repo ist nicht erreichbar, wenn `/wiki` geöffnet wird, dann erscheint eine verständliche Fehlermeldung mit „Erneut versuchen“; Chat und Dashboard bleiben nutzbar, und nach Rückkehr des Repos lädt „Erneut versuchen“ die Seite.
- [ ] AK-40: Angenommen die Quellendetails (PROJ-128) sind nicht erreichbar, wenn eine Wiki-Seite angezeigt wird, dann wird sie trotzdem angezeigt, die Chips zeigen die Quell-ID, und das Panel zeigt beim Klick einen Fehler mit „Erneut versuchen“.
- [ ] AK-41: Angenommen ein neuer Commit ändert eine Seite, wenn die Seite 1 Minute später neu geladen wird, dann zeigt sie den neuen Stand.
- [ ] AK-42: Angenommen ein Aufruf der Wiki-Schnittstelle mit einer manipulierten Seiten-ID bzw. einem Pfad (z. B. `../documents/…`, `../../etc/passwd`), wenn er verarbeitet wird, dann wird keine Datei außerhalb von `wiki/` gelesen, und die Antwort ist „nicht gefunden“ bzw. ein Fehler.

### Mobil und Tempo
- [ ] AK-43: Angenommen ein mobiles Viewport, wenn `/wiki` geöffnet wird, dann ist der Baum über ein ausklappbares Sheet erreichbar, und ein Klick auf einen Quellen-Chip öffnet das Panel als Vollbild-Sheet.
- [ ] AK-44: Angenommen ein Test-Wiki mit 5.000 Seiten, davon eine mit 300 Quellen, wenn Seiten geöffnet und gesucht wird, dann lädt eine Seite (auch die mit 300 Quellen) in unter 1 s, erscheinen Suchergebnisse in unter 1 s und lädt der Baum in unter 2 s (gemessen an der Schnittstelle in der Testumgebung).

### Live-Tests nach Deploy
- [ ] AK-45 (Live-Test nach Deploy): Der Mensch öffnet auf dem echten Wiki je eine Seite jedes Typs, folgt Seitenlinks, öffnet Quellen im Panel (Dokument, Mail, Mail-Anhang), sucht nach Name, Alias, ISIN und IBAN und liest den Prüfbericht – am Desktop und am Handy.
- [ ] AK-46 (Live-Test nach Deploy): Ein `guest`-Konto sieht keinen Wiki-Eintrag und erreicht `/wiki` nicht.

## Edge Cases
- EC-1: Zwei Seiten mit gleichem Titel in einem Typ (Dublette vor dem Lint) → beide erscheinen im Baum; Unterscheidung über die Seiten-ID in der URL, kein Fehler.
- EC-2: Seite wird zwischen Laden des Baums und Klick zusammengeführt oder gelöscht → Weiterleitung über `merged_ids` bzw. „Seite nicht gefunden“.
- EC-3: Sehr lange Seite (Organisation mit 300 Quellen, viele Chips) → bleibt lesbar und flüssig; Inhaltsverzeichnis hilft beim Springen.
- EC-4: Seitentitel bzw. Aliase in nicht-lateinischer Schrift → korrekt dargestellt und sortiert (Titel ist laut PROJ-129 lateinisch).
- EC-5: Quelle ohne Vorschaubild oder ohne Datum → Panel bzw. Chip ohne diese Angabe, kein Fehler.
- EC-6: Wiki-Seite enthält normale Web-Links (`http(s):`) → werden als externe Links in neuem Tab geöffnet.
- EC-7: Neuaufbau ab `wiki` läuft (Wiki weitgehend leer) → wie leeres Wiki bzw. mit den bereits neu aufgebauten Seiten, kein Fehler.
- EC-8: `wiki/LINT.md` wurde von Hand geändert oder ist kaputt → wird angezeigt, wie es ist; kaputte Links als Klartext.
- EC-9: Nutzer verliert während der Nutzung die Berechtigung (Rolle geändert) → nächster Aufruf der Schnittstelle 403, Weiterleitung wie bei anderen gesperrten Bereichen.

## Technische Anforderungen
- Nur Rollen `haushalt` und `admin`, serverseitig geprüft (JWT wie bei den übrigen Schnittstellen).
- Nur lesen: kein Schreibzugriff auf das Repo der Quelle der Wahrheit.
- Liest nur Dateien unter `wiki/`; Quellendetails und Vorschaubilder über PROJ-128.
- Maßgeblich für Seiten- und Linkformat ist `wiki/README.md` (PROJ-129, ergänzt durch PROJ-130 `merged_ids`).
- Alle Oberflächentexte über die i18n-Schicht (de, en); Regeln aus `docs/planning/frontend-design.md`.
- Tempo: Seite < 1 s, Suche < 1 s, Baum < 2 s bei 5.000 Seiten.

## Offene Fragen
- Keine

## Product Decisions
- **Eigene Seite `/wiki` mit Baum, Seite, Quellenpanel; keine Wiki-Anzeige im Chat:** klare Trennung, Chat-Einbindung gehört zu PROJ-132/135; verlinkbare URLs je Seite reichen als Schnittstelle (2026-12-03)
- **Baum aus den Seiten statt aus den `index.md`-Dateien:** immer vollständig, auch wenn eine Index-Seite hinterherhinkt (2026-12-03)
- **Gerendertes Markdown statt Cards:** Wiki-Seiten haben kein Vorschaubild; Cards bringen bei Text wenig (2026-12-03)
- **Quellenpanel nur mit dem, was PROJ-128 liefert, kein „Original öffnen“:** die Auslieferung von NAS-Originalen hat eigene Sicherheitsfragen (wie in PROJ-128 entschieden). Kein eigener Roadmap-Eintrag, weil das Frontend grundsätzlich überarbeitet wird (2026-12-03)
- **Textsuche über Titel, Aliase, Kennungen und Volltext, keine semantische Suche:** das Wiki liegt nicht im RAG-Index (PROJ-129) (2026-12-03)
- **Prüfbericht für `haushalt` und `admin`, ohne Aktionen; `SCHEMA.md`/`README.md` nicht sichtbar:** wie in PROJ-130 vorgesehen; Steuer- und Formatdateien sind für Leser ohne Nutzen (2026-12-03)
- **Zusammengeführte Seiten-IDs leiten auf die verbleibende Seite weiter:** Lesezeichen und Chat-Links brechen nicht (2026-12-03)
- **Badges nur für Nicht-Fakten, Widerspruch hervorgehoben, Veraltet abgeschwächt aber sichtbar:** Fakten lesen sich ruhig, Unsicherheit fällt auf, die zeitliche Entwicklung bleibt erkennbar (2026-12-03)
- **Dabei: „Verlinkt von“, „Quellen dieser Seite“, Inhaltsverzeichnis; nicht dabei: Historie, Graph, Export, Bearbeiten, Zustandsfilter:** Navigation und Nachvollziehbarkeit zuerst, alles Weitere bei Bedarf (2026-12-03)
- **Kein Live-Update, Zwischenspeicher ≤ 1 min:** das Wiki ändert sich im Hintergrund langsam; Neuladen reicht (2026-12-03)
- **Mehrwort-Suche: alle Wörter in beliebiger Reihenfolge, Rangfolge exakte Folge → alle Wörter in Titel/Alias/Kennung → Volltext; Teiltreffer (≥ Hälfte der Wörter) nur, wenn nichts alle Wörter enthält:** Der Live-Test von PROJ-132 zeigte, dass die Suche nur die zusammenhängende Wortfolge fand („ING Depot“, „enercity Wärmepumpe“, „Vanguard FTSE North America“ ohne Treffer, obwohl die Seiten existieren). Gilt gleichermaßen für das Wiki-Tool (PROJ-132), das dieselbe Suche nutzt (2026-12-03)
