# PROJ-127: RAG-Index aus der Quell-Markdown

**Erstellt:** 2026-11-30
**Phase:** 4.3

<!-- Der Status steht nur in features/INDEX.md. Diese Datei schreibt nur der Mensch (/write-spec, /refine). -->

## Abhängigkeiten
- Benötigt: PROJ-115 (Quelle-der-Wahrheit-Repo + Quellen-Register) — Stufe `rag`, Arbeit übernehmen/abschließen/zurückgeben, Quell-Markdown lesen, Retry/Backoff, Rücksetzen von `rag` bei Inhaltsänderung und Hand-Korrektur
- Benötigt: PROJ-116 (Datei-Erkennung) — `deleted`-Quellen, Rückkehr einer Quelle
- Benötigt: PROJ-117 (Text-Extraktion) — Inhaltsteil mit Seitenmarken (`## Seite <n>`, `## Folie <n>`, `## Blatt <Name>`)
- Benötigt: PROJ-118 (Klassifizierung) — `type`, `title`, `summary`, `fields` (`document_date`, `sender`, `recipient`, `tags`) für Dokumente
- Benötigt: PROJ-123 (Mail-Import) — Mail-Markdown mit `from`, `to`, `cc`, `date`, `category`, `summary`
- Benötigt: PROJ-125 (Bilder in der Quelle der Wahrheit) — Bild-Markdown mit Titel, Beschreibung, „Text im Bild“, `taken`, `location`, `camera`
- Benötigt: PROJ-119 (Strukturierte Dokumentdaten) — Vorlage für Synchronisation und Löschung; Beträge, Buchungen und Positionen bleiben in PostgreSQL und kommen nicht in den Index
- Ändert: PROJ-120 (Neuaufbau + Vollständigkeitsabgleich) — neue Abgleich-Ebene „Register ↔ RAG-Index“
- Nutzt: den vorhandenen Weaviate und dessen Vektorisierer für Text (unverändert)
- Grundlage für: PROJ-128 (Such-Tools: Dokument-, Mail- und Bildsuche), PROJ-134 (Agent)

## Überblick
PROJ-127 ist die Stufe `rag` des neuen ETL. Sie liest die Quell-Markdown jeder Quelle und baut daraus neue Weaviate-Collections auf: eine für Dokumente, eine für Mails, eine für Bilder. Der Index ist rein abgeleitet: Quelle der Wahrheit bleibt die Markdown, der Index ist jederzeit daraus neu aufbaubar. Hand-Korrekturen in der Markdown (geschützt über `manual`, PROJ-115) landen so automatisch im Index.

Gegenüber dem alten System ändert sich Entscheidendes: Der Index stützt sich nicht mehr auf einen gekürzten Plaintext, sondern auf den **ungekürzten Volltext in Chunks von etwa 500 Zeichen** (der Textvektorisierer sieht je Objekt nur etwa 400–500 Zeichen; früher ging der Rest eines Dokuments für die Vektorsuche verloren). Jeder Chunk kennt seine Quelle, die Seite im Dokument und die Metadaten zum Filtern.

PROJ-127 befüllt den Index und hält ihn synchron; Suchen, Filtern und Antworten baut PROJ-128. Das Feature hat keine Oberfläche. Getestet wird mit Wegwerf-Postgres/Redis/Weaviate, PROJ-115 mit temporärem Git-Repo und Test-Markdowns; kein LLM.

## User Stories
- Als Haushaltsmitglied möchte ich, dass der ganze Inhalt meiner Dokumente, Mails und Bildbeschreibungen durchsuchbar ist, nicht nur der Anfang, damit Alice auch Details auf Seite 7 eines Vertrags findet.
- Als Haushaltsmitglied möchte ich, dass ein Treffer auf die Quelle und die Seite im Dokument zurückführt, damit Alice ihre Antwort mit Quellenangabe belegen kann.
- Als Haushaltsmitglied möchte ich, dass eine Korrektur in einer Quell-Markdown kurz darauf in der Suche wirkt und nie überschrieben wird.
- Als Haushaltsmitglied möchte ich, dass gelöschte Dokumente nicht mehr in Suchergebnissen auftauchen.
- Als Haushaltsmitglied möchte ich, dass meine Fotos weiterhin nach Inhalt, Ort und Aufnahmezeit gefunden werden („Bilder aus Rimini im Sommer 2024“).
- Als Admin möchte ich, dass ein neues Dokument, eine neue Mail oder ein neues Bild innerhalb von 15 Minuten durchsuchbar ist, auch während der große Bestand aufgebaut wird.
- Als Admin möchte ich, dass der nächtliche Abgleich fehlende oder verwaiste Index-Einträge findet und behebt, damit nichts still verloren geht.

## Fachliches Modell

### Was indexiert wird
- Quellen der Arten `document`, `email` und `image`. `audio` und `video` haben keine Inhaltsverarbeitung; ihre Stufe `rag` steht auf `skipped`.
- Je Art gibt es **eine eigene, neue Collection** (Dokumente, Mails, Bilder). Die Namen sind neu und kollidieren nicht mit den alten Collections; die alten (`Document`, `Email`, `Image`, `Invoice`, `BankStatement`, `BankTransaction`, `Contract`, `SecuritySettlement`) bleiben unberührt.
- Jede Quelle wird durch **Chunks** repräsentiert (siehe unten). Ein Chunk ist ein Objekt in der Collection der Art seiner Quelle.
- Kontoauszug-Buchungen und Rechnungspositionen bekommen keine eigenen Index-Objekte (exakte Abfragen laufen über PostgreSQL, PROJ-119/128). Ihr Text steht als Teil des Volltexts in den Volltext-Chunks.

### Wann eine Quelle indexiert wird (Voraussetzungen)
| Art | `rag` wird übernommen, sobald … |
|---|---|
| `document` | `extract` = `done` und `classify` = `done` **oder** `failed_permanent` |
| `email` | die Mail-Markdown geschrieben ist (`extract` = `done`) und `classify` = `done` **oder** `failed_permanent` |
| `image` | die Beschreibung (PROJ-125) = `done`; der Ort ist nicht nötig |

- Bei `classify` = `failed_permanent` fehlen Zusammenfassung und Typ-Metadaten; der Volltext ist trotzdem auffindbar. Wird die Klassifizierung später repariert, läuft `rag` über die Regeln aus PROJ-115/118 neu.
- Solange `classify` `pending`, `running` oder `failed` ist, wartet `rag`.
- Kommt bei einem Bild der Ort nach der Beschreibung, ändert sich die Markdown; `rag` geht nach den Regeln aus PROJ-115 auf `pending`, und der Index wird ergänzt.
- Laufende Verarbeitung innerhalb einer konfigurierbaren Abfragefrist, kein Nachtlauf. Neue und geänderte Quellen kommen vor dem Bestand dran (siehe „Last und Bestand“).

### Chunks
Je Quelle gibt es zwei Arten von Chunks:

**Kopf-Chunk (genau einer je Quelle):** Titel plus Zusammenfassung, bei Dokumenten zusätzlich Typ, Absender und Empfänger, bei Mails zusätzlich Absender (Name) und Kategorie, bei Bildern der Ort (Stadt, Land). Fehlt die Zusammenfassung (z. B. `classify` = `failed_permanent`), besteht der Kopf-Chunk aus dem Titel und den vorhandenen Angaben. Der Kopf-Chunk wird nicht weiter geteilt. Wegen „genau einer je Quelle“ lässt sich die Zahl der Quellen in einer Collection über die Kopf-Chunks zählen.

**Volltext-Chunks (null bis viele):** Der Inhaltsteil der Quell-Markdown ohne Frontmatter, ohne die `# <title>`-Überschrift und ohne den Link aufs Original, geteilt in Stücke von etwa 500 Zeichen (konfigurierbar):
- Geteilt wird an natürlichen Grenzen: zuerst Seitenmarken, dann Absatzgrenzen, dann Zeilenumbrüche, dann Satzenden, dann Leerzeichen. Nur wenn nichts davon passt (ein einzelnes „Wort“ ist länger als die Chunk-Größe), wird hart geteilt.
- Ein Chunk überschreitet **nie** eine Seitenmarke (`## Seite`, `## Folie`, `## Blatt`): jeder Chunk gehört zu genau einer Seite bzw. Folie bzw. einem Blatt. Seitenmarken selbst sind kein Chunk-Text; die Seite steht als Metadatum am Chunk. Quellen ohne Seitenmarken haben keine Seitenangabe.
- Aufeinanderfolgende Chunks derselben Seite überlappen um etwa 10 % (konfigurierbar), damit Sätze an Grenzen nicht verloren gehen.
- Sehr kurze Reste (unter einer konfigurierbaren Mindestlänge) werden an den vorherigen Chunk derselben Seite angehängt. Ein Dokument ohne Text (nur Titel) hat nur den Kopf-Chunk.
- Der Text wird nicht verändert: keine Zusammenfassung, keine Normalisierung außer dem Entfernen von Zeilenumbruch-Überhängen am Chunk-Rand.
- Jeder Chunk trägt seine Position in der Quelle (laufende Nummer), damit die Reihenfolge rekonstruierbar ist.
- **Mails:** der gesamte Mailtext inklusive zitiertem Verlauf, geteilt wie oben. Der Abschnitt „Anhänge“ (Link-Liste) gehört nicht zum Text.
- **Bilder:** die Beschreibung und, getrennt davon, der Abschnitt „Text im Bild“; jeder Chunk trägt den Abschnitt, aus dem er stammt (`Beschreibung` bzw. `Text im Bild`).

### Metadaten an jedem Chunk
Die Metadaten dienen zum Filtern und Sortieren, werden aber nicht mitvektorisiert; vektorisiert und für die Stichwortsuche verwendet wird der Chunk-Text. Alle Chunks einer Quelle tragen dieselben Metadaten der Quelle:

| Art | Metadaten (mindestens) |
|---|---|
| alle | Quell-`id`, Art des Chunks (Kopf/Volltext), laufende Nummer, Seite bzw. Folie bzw. Blatt (falls vorhanden), `title`, `language`, `parents` (Mail-IDs bei Anhängen), Zeitpunkt der letzten Indexierung |
| Dokument | `type`, `document_date`, `sender`, `recipient`, `tags`, Merker „Klassifizierung unsicher“ |
| Mail | Absender (Name und Adresse), Empfänger (An, Cc), Datum, `category`, Merker „hat Anhänge“, `message_id`, `in_reply_to` |
| Bild | `taken`, `city`, `district`, `country`, `country_code`, `camera` (Hersteller, Modell), GPS (Breite, Länge), Abschnitt (`Beschreibung`/`Text im Bild`) |

- Die Metadaten müssen so abgelegt sein, dass PROJ-128 nach ihnen filtern und nach dem Datum sortieren kann (Dokument: `document_date`, Mail: `date`, Bild: `taken`) und exakte Zählungen möglich sind. Orte lassen sich per Teilstring finden („Rimini“ trifft Stadt, Ortsteil und Land), wie in der alten Bildsuche.
- Fehlende Metadaten bleiben leer (`null`), nichts wird geraten oder ersetzt.
- Der Index enthält **keine Zugriffsinformation**: die Rollenprüfung (`haushalt`/`admin` ja, `guest` nein, PROJ-121) erfolgt in den Such-Tools (PROJ-128). Weaviate ist nur im Docker-Netz erreichbar.

### Bildsuche bleibt erhalten
Der neue Bild-Index muss dieselben Suchen tragen wie die alte Bildsuche: Inhaltssuche über die Beschreibung (Stichwort + Vektor), Filter nach Ort (Stadt, Ortsteil, Land), Sortierung nach Aufnahmezeit und exakte Zählung der Bilder. Bilder ohne Aufnahmezeit oder ohne Ort bleiben über Inhalt auffindbar. Die alte Bildsuche (`alice-tool-search`, Collection `Image`) läuft bis zur Umstellung durch PROJ-128 unverändert weiter.

### Synchronisation
- **Je Quelle wird der Index vollständig aus der aktuellen Markdown ersetzt.** Chunk-Objekte haben stabile, aus Quell-`id` und Chunk-Position ableitbare Kennungen, sodass erneutes Indexieren nichts doppelt anlegt.
- Beim Ersetzen werden zuerst die neuen bzw. geänderten Chunks geschrieben, danach nicht mehr benötigte alte Chunks entfernt. Eine bereits indexierte Quelle verschwindet dadurch nie zwischenzeitlich vollständig aus der Suche (z. B. wenn ein Dokument kürzer wird und weniger Chunks hat, bleiben keine alten Chunks übrig).
- **Typ-/Art-Wechsel** (z. B. `Invoice` → `Contract`): nur Metadaten ändern sich; die Chunks bleiben dieselbe Quelle.
- **Gelöschte Quelle** (`deleted`, PROJ-116): alle Chunks der Quelle werden innerhalb der Abfragefrist aus dem Index entfernt. Die Markdown bleibt in `deleted/`. Kehrt die Quelle zurück, wird sie wieder normal indexiert.
- Der Index wird nie direkt bearbeitet; Korrekturen erfolgen nur in der Quell-Markdown. Direkte Änderungen im Index werden beim nächsten Lauf der Quelle überschrieben.
- **Hand-Korrekturen:** Der Inhaltsteil und Metadaten werden so indexiert, wie sie in der Markdown stehen (auch Felder in `manual`). Ein Neuaufbau (PROJ-120) überschreibt Hand-Werte nicht, weil er sie aus der Markdown liest.
- **Mehrere Fundorte, Mail-Anhänge:** eine Quelle wird einmal indexiert, unabhängig von der Zahl ihrer Fundorte; `parents` steht als Metadatum an den Chunks.

### Last und Bestand
- Keine LLM-Aufrufe. Die Arbeit belastet nur Weaviate und seinen Vektorisierer (der sich den Grafikspeicher mit dem LLM teilt). Parallelität (gleichzeitig indexierte Quellen) und Chunks je Schreibaufruf sind konfigurierbar, mit niedrigem Standardwert.
- **Reihenfolge:** Neue oder geänderte Quellen vor dem Bestand. Neu = alle Quellen, deren `rag` durch Registrierung, Änderung oder Hand-Korrektur fällig wurde, nachdem die Stufe zum ersten Mal lief; Bestand = alle, die schon vorher fällig waren.
- **Bestand ohne Freigabe:** läuft rund um die Uhr als Hintergrundlast ohne Zeitfenster (Index ist günstig und jederzeit neu aufbaubar). Beim ersten Deploy werden alle Quellen mit fälligem `rag` ohne manuellen Anstoß nachgezogen.
- Aktualitätsziel: neue Quelle ≤ 15 Minuten nach Ende der Voraussetzungs-Stufe im Index (Success-Metrik Phase 4), auch während der Bestand läuft.

### Fehler
- **Weaviate oder Vektorisierer nicht erreichbar:** Arbeit ohne Fehlversuch zurückgeben, Warnung ins Log, nach Rückkehr selbstständig weiter.
- **Fehler beim Schreiben einzelner Chunks** (Zeitüberschreitung, abgelehntes Objekt): Stufe `rag` geht auf `failed` mit verständlicher Meldung; normaler Backoff aus PROJ-115, nach 5 Fehlversuchen `failed_permanent`. Eine Quelle wird **nie halb** ersetzt stehen gelassen: Schlägt das Schreiben der neuen Chunks fehl, bleibt der vorherige vollständige Stand der Quelle im Index.
- **Quell-Markdown gesperrt** (ungültiges YAML, PROJ-115): keine Änderung am Index, letzter gültiger Stand bleibt.
- **Ungültige Metadaten** (z. B. Datum im Frontmatter nicht parsebar, typischerweise aus einer Hand-Korrektur): das betreffende Metadatum bleibt leer, der Chunk-Text wird trotzdem indexiert; die Stufe geht nicht auf `failed`; ein Log-Eintrag nennt Feld und Wert.
- Die Stufe schreibt nichts in die Quell-Markdown und erzeugt keine Commits.

### Abgleich „Register ↔ RAG-Index“ (neue Ebene 5 in PROJ-120)
PROJ-127 ergänzt den nächtlichen und den auf Abruf laufenden Vollständigkeitsabgleich aus PROJ-120 um eine fünfte Ebene:
- **Lücke „fehlt im Index“:** nicht gelöschte Quelle der Art `document`, `email` oder `image`, deren `rag` = `done` ist, aber ohne Kopf-Chunk im Index. Reaktion: `rag` auf `pending` setzen.
- **Lücke „verwaist im Index“:** Chunks einer gelöschten oder im Register unbekannten Quelle. Reaktion: aus dem Index entfernen.
- Für beide gelten die Regeln von PROJ-120: jede Reparatur als Ereignis an der Quelle protokolliert und im Ergebnis gezählt, Sicherung gegen Massenreparatur (Standard 5 %: dann nur melden), Ergebnis mit Lücken je Ebene abrufbar, Weaviate nicht erreichbar → Ebene 5 „unvollständig“ mit Grund, die übrigen Ebenen laufen.
- Der Abgleich liest den Index nur; Reparaturen laufen über die Regeln oben.

### Neuaufbau (PROJ-120)
- Die Stufe `rag` ist eine der „bedienten Stufen“: Ein Neuaufbau ab einer früheren Stufe (oder ab `rag`) lässt sie automatisch mitlaufen, ohne Anpassung von PROJ-120.
- Ein Neuaufbau ab `rag` ersetzt die Chunks jeder Quelle im Umfang durch frisch erzeugte; nicht mehr zur Quelle gehörende Chunks werden entfernt.

### Parallelbetrieb mit dem alten System
- Die neuen Collections haben eigene Namen; der Dienst liest und schreibt die alten Collections nicht, abonniert keine alten MQTT-Topics und schreibt nicht in alte Redis-Schlüssel.
- Das alte System (n8n-Workflows, alte Collections) läuft unverändert weiter; Abschaltung und Löschung der alten Collections in PROJ-142.
- Das Anlegen der neuen Collections (Schema in `schemas/`, Setup-Skript) gehört zum Feature; es überschreibt keine bestehende Collection.

## Außerhalb des Umfangs
- Suche, Filter-Logik, Ranking, Zusammenfassen von Treffern je Quelle, Zugriffsprüfung nach Rolle, Auslieferung von Vorschaubildern nach Quell-`id` (PROJ-128)
- Agent, Antwortgenerierung (PROJ-134)
- Wiki-Ingest (PROJ-129)
- Beträge, Buchungen und Rechnungspositionen im Index (bleiben in PostgreSQL, PROJ-119)
- Wechsel des Vektorisierers bzw. Einbettungsmodells, Bild-Einbettung per CLIP (visuelle Ähnlichkeitssuche); die Bildsuche bleibt textbasiert wie heute
- Übernahme alter Vektoren, Objekte oder Beschreibungen aus den alten Collections
- Änderung, Abschaltung oder Löschung der alten Collections und Workflows (PROJ-142)
- Reranking, Query-Expansion, Hybrid-Gewichtung (Alpha) — gehören zur Suche (PROJ-128)
- Sprachspezifische Verarbeitung (Stemming, Stoppwörter) über das Schema-Standardverhalten hinaus
- Oberfläche; Fortschritt und Fehler der Stufe zeigt PROJ-122 aus dem Register
- Indexierung von `audio` und `video`

## Akzeptanzkriterien

### Ablauf und Umfang
- [ ] AK-1: Angenommen eine Quelle `kind: document` mit `extract` und `classify` auf `done` und `rag` auf `pending`, wenn der Dienst läuft, dann übernimmt er die Arbeit (`running`), schreibt die Chunks in die Dokument-Collection und setzt `rag` auf `done`.
- [ ] AK-2: Angenommen eine Mail-Quelle und eine Bild-Quelle (Beschreibung `done`) mit `rag` auf `pending`, wenn der Dienst läuft, dann stehen ihre Chunks in der Mail- bzw. der Bild-Collection und `rag` ist `done`.
- [ ] AK-3: Angenommen ein Dokument mit `classify` auf `pending`, `running` oder `failed`, wenn der Dienst läuft, dann übernimmt er `rag` nicht, und es gibt keine Chunks.
- [ ] AK-4: Angenommen ein Dokument mit `classify` auf `failed_permanent`, wenn der Dienst läuft, dann wird es indexiert: Kopf-Chunk (nur Titel und vorhandene Angaben) plus Volltext-Chunks, Typ-Metadaten leer.
- [ ] AK-5: Angenommen eine Bild-Quelle mit Beschreibung `done` und Ort noch offen, wenn der Dienst läuft, dann wird sie indexiert; kommt der Ort später in die Markdown, dann stehen nach dem nächsten Lauf `city`, `country` usw. an den Chunks, und der Kopf-Chunk enthält den Ort.
- [ ] AK-6: Angenommen Quellen `audio` und `video`, wenn der Dienst läuft, dann steht `rag` auf `skipped`, und es entstehen keine Chunks.
- [ ] AK-7: Angenommen `rag` wechselt auf `pending`, wenn der Dienst läuft, dann ist der Index innerhalb einer konfigurierbaren Abfragefrist aktualisiert.
- [ ] AK-8: Angenommen bereits fertig verarbeitete Quellen mit `rag` auf `pending` beim ersten Start, wenn der Dienst startet, dann werden alle ohne manuellen Anstoß indexiert.
- [ ] AK-9: Angenommen der Dienst verarbeitet eine Quelle, wenn man Repo und Register prüft, dann hat er weder die Quell-Markdown verändert noch einen Commit erzeugt, und in den alten Collections hat sich nichts geändert.

### Chunking
- [ ] AK-10: Angenommen ein Dokument mit 12 Seiten und Seitenmarken, wenn es indexiert ist, dann besteht es aus genau einem Kopf-Chunk und Volltext-Chunks von höchstens der konfigurierten Größe (+ Toleranz für Satzende); jeder Chunk trägt die Seite, aus der er stammt, und überschreitet nie eine Seitengrenze.
- [ ] AK-11: Angenommen ein Dokument, wenn man alle Volltext-Chunks in Reihenfolge der laufenden Nummer zusammensetzt (Überlappungen entfernt), dann ergibt sich der vollständige Inhaltsteil der Markdown (ohne Frontmatter, Überschrift, Original-Link, Seitenmarken) — nichts wird gekürzt oder weggelassen.
- [ ] AK-12: Angenommen ein Text mit 1.200 Zeichen ohne Seitenmarken, ohne Absätze und ohne Leerzeichen, wenn indexiert wird, dann wird er hart in Chunks der konfigurierten Größe geteilt, und es entsteht keine Endlosschleife.
- [ ] AK-13: Angenommen zwei aufeinanderfolgende Chunks derselben Seite, wenn man sie vergleicht, dann überlappen sie um etwa den konfigurierten Anteil; Chunks verschiedener Seiten überlappen nicht.
- [ ] AK-14: Angenommen ein einseitiges Dokument ohne Seitenmarken, wenn es indexiert wird, dann haben die Chunks keine Seitenangabe und sind trotzdem geordnet nummeriert.
- [ ] AK-15: Angenommen ein Dokument ohne Text (nur Titel), wenn es indexiert wird, dann gibt es nur den Kopf-Chunk, und `rag` ist `done`.
- [ ] AK-16: Angenommen ein Dokument mit Zusammenfassung, Typ, Absender und Empfänger, wenn es indexiert ist, dann gibt es genau einen Kopf-Chunk mit Titel, Zusammenfassung, Typ, Absender, Empfänger; die Zahl der Quellen einer Collection entspricht der Zahl ihrer Kopf-Chunks.
- [ ] AK-17: Angenommen eine Mail mit zitiertem Verlauf (`>`) und einem Abschnitt „Anhänge“, wenn sie indexiert ist, dann steht der zitierte Verlauf in den Volltext-Chunks und die Link-Liste der Anhänge nicht; der Kopf-Chunk enthält Betreff, Zusammenfassung, Absender (Name) und Kategorie.
- [ ] AK-18: Angenommen ein Bild mit Beschreibung und Abschnitt „Text im Bild“, wenn es indexiert ist, dann haben die Chunks den Abschnitt `Beschreibung` bzw. `Text im Bild`; ein Bild ohne „Text im Bild“ hat nur Chunks der Beschreibung.

### Metadaten
- [ ] AK-19: Angenommen ein `Invoice`-Dokument mit `document_date`, `sender`, `recipient`, `tags`, wenn es indexiert ist, dann tragen alle seine Chunks `type`, `document_date`, `sender`, `recipient`, `tags`, `title`, `language`, Quell-`id` und `parents`; ein Filter nach `type` und nach Datumsbereich findet die Quelle, die Sortierung nach `document_date` ist möglich.
- [ ] AK-20: Angenommen eine Mail mit `from`, `to`, `cc`, `date`, `category: important`, Anhängen und `message_id`, wenn sie indexiert ist, dann tragen alle Chunks die Mail-Metadaten laut Tabelle; ein Filter nach `category` und Datum findet die Mail.
- [ ] AK-21: Angenommen ein Bild mit `taken`, GPS, `camera` und `location` (Stadt „Rimini“, Land „Italien“), wenn es indexiert ist, dann tragen alle Chunks diese Werte; ein Ortsfilter mit Teilstring „rimi“ findet das Bild über Stadt, Ortsteil oder Land.
- [ ] AK-22: Angenommen ein Bild ohne EXIF und ohne GPS, wenn es indexiert ist, dann sind `taken`, GPS und `location` leer, es hat dennoch alle Chunks, und eine Inhaltssuche findet es.
- [ ] AK-23: Angenommen ein Mail-Anhang (Quelle mit `parents`), wenn er indexiert ist, dann steht die Mail-ID in `parents` an seinen Chunks.
- [ ] AK-24: Angenommen ein Dokument mit einem nicht lesbaren Datum im Frontmatter (Hand-Korrektur), wenn es indexiert wird, dann ist `document_date` leer, der Text ist indexiert, `rag` ist `done`, und das Log nennt Feld und Wert.
- [ ] AK-25: Angenommen eine indexierte Quelle, wenn man die Metadaten ihrer Chunks prüft, dann enthalten sie keine Zugriffs-/Rolleninformation.

### Suche (Mechanismus, ohne Such-Tools)
- [ ] AK-26: Angenommen indexierte Testdokumente, wenn man direkt gegen Weaviate eine kombinierte Stichwort-/Vektorsuche mit einem Satz aus der Mitte von Seite 7 eines Dokuments stellt, dann liefert sie einen Chunk dieses Dokuments mit Seite 7.
- [ ] AK-27: Angenommen indexierte Testbilder, wenn man nach einem Begriff aus der Beschreibung, nach Ort und nach Aufnahmezeit absteigend sortiert fragt, dann liefern die Abfragen korrekte Treffer; die Zahl der Bilder je Filter ergibt sich exakt aus den Kopf-Chunks.

### Änderungen und Hand-Korrekturen
- [ ] AK-28: Angenommen eine indexierte Quelle, wenn ein Mensch im Inhaltsteil ein Wort ändert und die Hand-Korrektur erkannt ist (PROJ-115), dann findet die Suche nach dem neuen Wort nach dem nächsten Lauf den Chunk, nach dem alten Wort nicht mehr.
- [ ] AK-29: Angenommen ein indexiertes Dokument mit 20 Chunks, wenn eine neue Fassung nur noch 14 Chunks ergibt, dann stehen danach genau 14 Volltext-Chunks plus Kopf-Chunk im Index, keine alten Chunks sind übrig, keine Chunks sind doppelt.
- [ ] AK-30: Angenommen ein Dokument wird erneut indexiert, ohne dass sich etwas geändert hat, wenn der Lauf endet, dann ist die Chunk-Zahl unverändert (keine Dubletten).
- [ ] AK-31: Angenommen ein Dokument wird als anderer Typ neu klassifiziert, wenn es neu indexiert wird, dann trägt jeder Chunk den neuen `type`.
- [ ] AK-32: Angenommen ein Feld steht in `manual` mit Hand-Wert (z. B. `title`), wenn ein Neuaufbau (PROJ-115: alle Stufen erneut) durchläuft, dann steht weiterhin der Hand-Wert in den Chunk-Metadaten bzw. im Kopf-Chunk.
- [ ] AK-33: Angenommen ein Objekt wurde direkt im Index geändert, wenn `rag` für diese Quelle erneut läuft, dann steht danach wieder der Stand aus der Quell-Markdown im Index.
- [ ] AK-34: Angenommen der Dienst wird mitten im Ersetzen einer Quelle beendet, wenn man den Index prüft, dann ist die Quelle weiterhin über ihren alten vollständigen oder den neuen vollständigen Stand auffindbar (nie ohne Kopf-Chunk, nie ohne Chunks), und nach der Zeitüberschreitung aus PROJ-115 wird die Stufe erneut übernommen.

### Löschen
- [ ] AK-35: Angenommen eine indexierte Quelle mit Chunks, wenn die Quelle `deleted` wird, dann sind alle ihre Chunks innerhalb der Abfragefrist aus dem Index entfernt; die Markdown liegt weiter in `deleted/`.
- [ ] AK-36: Angenommen eine gelöschte Quelle, wenn ihr Fundort wieder auftaucht und sie nicht mehr `deleted` ist, dann wird sie nach dem nächsten Lauf wieder vollständig indexiert.
- [ ] AK-37: Angenommen ein Dokument mit zwei Fundorten, von denen einer verschwindet, wenn der Dienst läuft, dann bleiben die Chunks im Index (Quelle ist aktiv).

### Last, Reihenfolge, Neuaufbau
- [ ] AK-38: Angenommen 500 Quellen im Bestand mit `rag` auf `pending` und eine neu registrierte Quelle, wenn der Dienst arbeitet, dann ist die neue Quelle vor dem Abschluss des Bestands im Index (neue vor Bestand).
- [ ] AK-39: Angenommen die konfigurierte Parallelität N, wenn der Dienst mehr als N Quellen im Bestand hat, dann arbeiten nie mehr als N Quellen gleichzeitig; der Dienst sendet keine Anfrage an das LLM.
- [ ] AK-40: Angenommen ein Neuaufbau ab `extract` für Quellen der Art `document` (PROJ-120), wenn er durchläuft, dann läuft `rag` ohne Anpassung von PROJ-120 für diese Quellen nach `database`, und der Index entspricht danach der neuen Markdown.
- [ ] AK-41: Angenommen ein Neuaufbau ab `rag` mit Umfang `image`, wenn er läuft, dann werden die Chunks aller Bilder neu erzeugt, ohne dass andere Arten angefasst werden.

### Fehler und Störungen
- [ ] AK-42: Angenommen Weaviate ist nicht erreichbar, wenn der Dienst Arbeit übernommen hat, dann gibt er sie ohne Fehlversuch zurück, schreibt eine Warnung ins Log, und nach Rückkehr von Weaviate werden die Quellen selbstständig indexiert.
- [ ] AK-43: Angenommen Weaviate lehnt beim Ersetzen einer bereits indexierten Quelle mitten im Schreiben Chunks ab, wenn das Schreiben scheitert, dann steht `rag` auf `failed` mit verständlicher Meldung, im Index liegt weiter der vorherige vollständige Stand der Quelle, und nach 5 Fehlversuchen ist `rag` `failed_permanent`.
- [ ] AK-44: Angenommen eine Quell-Markdown mit ungültigem YAML (gesperrt, PROJ-115), wenn `rag` fällig wird, dann bleibt der Index unverändert.
- [ ] AK-45: Angenommen der Dienst der Stufe, wenn sein Healthcheck abgefragt wird, dann meldet er „gesund“, solange Register und Weaviate erreichbar sind, und sonst „ungesund“.

### Abgleich (Ebene 5)
- [ ] AK-46: Angenommen eine Quelle mit `rag` = `done` und ohne Kopf-Chunk im Index, wenn ein Abgleich läuft, dann meldet das Ergebnis eine Lücke „fehlt im Index“ auf Ebene 5, und `rag` steht danach auf `pending` und wird neu indexiert.
- [ ] AK-47: Angenommen Chunks im Index zu einer `deleted`-Quelle bzw. zu einer unbekannten Quell-`id`, wenn ein Abgleich läuft, dann meldet das Ergebnis die Lücke „verwaist im Index“, und die Chunks sind danach entfernt.
- [ ] AK-48: Angenommen betroffene Quellen über der Schwelle der Massenreparatur (Standard 5 %), wenn der Abgleich läuft, dann wird nichts repariert, und das Ergebnis weist es aus.
- [ ] AK-49: Angenommen Weaviate ist beim Abgleich nicht erreichbar, wenn er läuft, dann ist Ebene 5 „unvollständig“ mit Grund, die Ebenen 1–4 laufen, und es wird nichts am Index repariert.
- [ ] AK-50: Angenommen Index und Register sind konsistent, wenn der Abgleich läuft, dann meldet Ebene 5 null Lücken.

### Parallelbetrieb
- [ ] AK-51: Angenommen der neue Dienst läuft, wenn das alte System arbeitet, dann laufen die alten n8n-Workflows und die alten Collections unverändert; der Dienst schreibt nicht in alte Collections und nicht in Redis-Schlüssel des alten Systems; die neuen Collections kollidieren in Namen und Schema nicht mit den alten.
- [ ] AK-52: Angenommen ein Weaviate, in dem die neuen Collections schon existieren, wenn das Setup-Skript erneut läuft, dann bleiben Collections und Daten unverändert (idempotent).

### Live-Tests nach Deploy
- [ ] AK-53 (Live-Test nach Deploy): Angenommen je ein echtes mehrseitiges Dokument, eine echte Mail und ein echtes Foto mit Ort in der Quelle der Wahrheit, wenn der Dienst läuft, dann ist jede Quelle in ≤ 15 Minuten im Index, und eine Stichproben-Abfrage direkt gegen Weaviate findet sie über einen Satz aus der Mitte des Textes bzw. der Beschreibung.
- [ ] AK-54 (Live-Test nach Deploy): Angenommen der Bestand läuft durch den Index, wenn parallel im Chat und per Sprache gefragt wird, dann bleibt die Antwortzeit spürbar unverändert.
- [ ] AK-55 (Live-Test nach Deploy): Angenommen der vollständige Bestand ist indexiert, wenn der nächtliche Abgleich läuft, dann meldet Ebene 5 keine Lücken (oder nur behobene), und die Zahl der Kopf-Chunks je Collection entspricht der Zahl der nicht gelöschten Quellen der Art mit `rag` = `done`.

## Edge Cases
- EC-1: Dokument sehr lang (z. B. 800 Seiten, mehrere tausend Chunks) → wird trotzdem vollständig und in Teilen geschrieben (Chunks je Schreibaufruf begrenzt); die Quelle gilt erst als indexiert, wenn alle Chunks geschrieben sind (Schreib-Reihenfolge siehe „Synchronisation“).
- EC-2: Kontoauszug mit hunderten Buchungszeilen → ganz normal in Volltext-Chunks; Buchungen werden nicht einzeln als Objekte indexiert (siehe „Außerhalb des Umfangs“).
- EC-3: Text mit nur Leerzeichen, Steuerzeichen oder ungültigen Unicode-Zeichen (OCR-Müll) → bereinigt bzw. leere Chunks werden verworfen; es entstehen nie leere Chunks.
- EC-4: Zwei Quellen mit identischem Inhalt (gleicher Hash) sind laut Register dieselbe Quelle → es gibt nur eine Chunk-Menge.
- EC-5: Chunk-Text, der eine Zeichenfolge wie Seitenmarken enthält (z. B. ein Dokument, das im Text „## Seite 3“ zitiert) → die Seitenmarke aus der Extraktion (am Zeilenanfang als eigene Zeile) zählt; Vorkommen im Fließtext werden nicht als Marke gewertet.
- EC-6: Mail mit sehr langem Verlauf (hunderte Zitat-Zeilen) → vollständig in Chunks; kein Abschneiden.
- EC-7: Bild mit extrem langer Abschrift „Text im Bild“ (bis ca. 3.000 Zeichen) → mehrere Chunks des Abschnitts.
- EC-8: Titel, Zusammenfassung oder Metadatum enthält Sonderzeichen, Anführungszeichen oder sehr lange Werte → wird sicher gespeichert (kein Abbruch durch Escaping/Längenbegrenzung des Index; zu lange Metadaten werden gekürzt, der Kopf-Chunk nicht).
- EC-9: Quelle wird während des Indexierens geändert (Hand-Korrektur, neuer Hash) → der Lauf endet mit dem Stand, den er gelesen hat; durch die Änderung steht `rag` ohnehin wieder auf `pending` (PROJ-115), der nächste Lauf holt den neuen Stand.
- EC-10: Dienst oder Weaviate wird mitten im Bestandsdurchlauf neu gestartet → der Durchlauf setzt selbstständig fort; hängendes `running` fällt nach der Zeitüberschreitung (PROJ-115) auf `pending` zurück.
- EC-11: Markdown einer Mail oder eines Bildes ohne Titel → Kopf-Chunk besteht aus den übrigen vorhandenen Angaben; ist gar nichts vorhanden, ist der Kopf-Chunk der Platzhalter-Titel der Quelle (PROJ-115).

## Technische Anforderungen
- Nur Textvektorisierung; kein LLM, keine neue Queue-/Event-Infrastruktur (Register in PostgreSQL ist die Wahrheit über den Zustand, Redis nur Queue/Lock, PROJ-115).
- Chunk-Größe (Standard ca. 500 Zeichen), Überlappung (Standard ca. 10 %), Mindestlänge eines Rests, Parallelität, Chunks je Schreibaufruf, Abfragefrist, Collection-Namen und Zeitüberschreitung je Weaviate-Aufruf sind konfigurierbar; neue Variablen nur als Platzhalter in der `.env.example` des Dienstes.
- Schemas der neuen Collections liegen unter `schemas/` und werden von `scripts/init-weaviate-schema.sh` angelegt (idempotent, überschreibt nichts).
- Zeit bis zum Index ≤ 15 min für neue Quellen (siehe Success-Metrik Phase 4).
- Testbar in der Factory ohne GPU: Wegwerf-Weaviate mit dem Textvektorisierer (oder dessen Fake) und Testdaten; Messungen gegen den produktiven Index macht der Mensch (Live-Tests).

## Offene Fragen
- [ ] _Keine blockierenden Fragen._

## Product Decisions
- **Chunks von etwa 500 Zeichen für alle Arten, Volltext ungekürzt:** Der Textvektorisierer sieht je Objekt nur etwa 400–500 Zeichen; alles dahinter ging in der alten Vektorsuche verloren. Chunks mit Seitenangabe machen auch Details tief im Dokument auffindbar und liefern Quellenangaben auf Seitenebene (2026-11-30)
- **Drei neue Collections (Dokument, Mail, Bild) statt einer gemeinsamen:** Die Metadaten und Filter unterscheiden sich je Art; eine gemeinsame Collection ergäbe ein Sammelschema mit vielen leeren Feldern. Alte Collections bleiben bis PROJ-142 unberührt (2026-11-30)
- **Ein Kopf-Chunk (Titel + Zusammenfassung + Kerninfos) je Quelle plus Volltext-Chunks:** Übersichtsfragen („Welche Verträge habe ich mit …?“) treffen die Zusammenfassung besser als zufällige Textausschnitte; zugleich lassen sich Quellen exakt über die Kopf-Chunks zählen. Metadaten werden nicht mitvektorisiert, Beträge und Buchungen bleiben in PostgreSQL (2026-11-30)
- **Auch ohne erfolgreiche Klassifizierung indexieren (`failed_permanent`):** Dokumente mit endgültigem Klassifizierungsfehler sollen über den Volltext trotzdem auffindbar sein; nach Reparatur wird neu indexiert. `pending`/`running`/`failed` wartet (2026-11-30)
- **Bestand als Hintergrundlast ohne Freigabe, neue Quellen zuerst:** Der Index ist günstig (kein LLM), jederzeit neu aufbaubar und riskiert keinen Datenverlust; deshalb keine Stichproben-Freigabe wie bei PROJ-125. Begrenzte Parallelität wegen des geteilten Grafikspeichers (2026-11-30)
- **Abgleich-Ebene 5 „Register ↔ RAG“ mit Auto-Reparatur:** Erfolgsmetrik „0 stille Lücken“ und PROJ-120 sehen die Erweiterung vor; Reparaturen wie bei Ebene 4 (fehlend → `rag` neu, verwaist → löschen), mit Sicherung gegen Massenreparatur (2026-11-30)
- **Bildsuche bleibt textbasiert (Beschreibung + Ort + Aufnahmezeit):** gleiche Suchen wie heute, keine CLIP-Bild-Einbettung; die alte Bildsuche läuft bis PROJ-128 unverändert weiter (2026-11-30)
- **Index ohne Zugriffsinformation:** Rolle wird in den Such-Tools geprüft (PROJ-121/128), kein Rechte-Duplikat im Index, der bei Rollenwechsel driften würde (2026-11-30)
- **Spam-Mails werden indexiert (Kategorie als Filter):** Entscheidung, sie in Suchen standardmäßig auszuschließen, trifft PROJ-128; der Index bleibt vollständig und aus der Markdown neu aufbaubar (2026-11-30)
