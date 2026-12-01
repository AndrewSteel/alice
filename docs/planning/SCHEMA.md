# CLAUDE.md — LLM Wiki Operating Rules

## Zweck

Dieses Repository ist eine **LLM-gepflegte persönliche Wissensbasis** nach dem Prinzip des „LLM Wiki“.

Die Wiki ist kein bloßer Ablageort für Dokumente und kein klassisches RAG-System. Rohquellen werden gelesen, daraus wird dauerhaftes Wissen in Form vernetzter Markdown-Seiten aufgebaut und bei neuen Quellen fortlaufend aktualisiert.

**Grundprinzip:**

> Quellen werden einmal verstanden und in eine persistente, verlinkte Wissensstruktur überführt. Spätere Fragen sollen möglichst auf dieser bereits aufgebauten Synthese aufsetzen.

Obsidian ist das menschliche Frontend und die visuelle Arbeitsoberfläche. Claude ist der primäre Maintainer der Wiki.

---

# 1. Architektur

Die Wissensbasis besteht aus drei logisch getrennten Ebenen:

```text
raw/               → unveränderliche Quellen
wiki/              → vom LLM gepflegtes, dauerhaftes Wissen
.claude/skills/    → ausgelagerte operative Abläufe (Ingest, Query, Lint)
CLAUDE.md          → Regeln und Arbeitsweise des LLM
```

Optional können später Werkzeuge wie `qmd`, lokale Suchindizes oder MCP-Server ergänzt werden. Sie sind **nicht** die Quelle des Wissens. Die Markdown-Dateien bleiben die kanonische Wissensbasis.

## 1.1 Raw Layer

`raw/` enthält die ursprünglichen Quellen:

- PDFs
- Webseiten und Web-Clips
- Bücher und Paper
- eigene Notizen
- Bilder
- Datenexporte
- Dokumente
- Transkripte
- sonstige importierte Informationen

### Regeln

1. Dateien in `raw/` sind grundsätzlich **immutable**.
2. Claude darf Rohquellen lesen, aber nicht inhaltlich verändern.
3. Eine Quelle wird nicht als Tatsache behandelt, nur weil sie existiert.
4. Aussagen aus Quellen müssen bei relevanten Wiki-Inhalten auf die Quelle zurückführbar sein.
5. Mehrere Quellen können dieselbe Aussage bestätigen, ergänzen oder widersprechen.

---

# 2. Wiki Layer

`wiki/` enthält ausschließlich aufbereitete und vernetzte Wissensseiten.

Die Wiki soll nicht einfach eine Sammlung isolierter Zusammenfassungen sein. Jede Seite ist Bestandteil eines Wissensnetzes.

Typische Seitentypen:

```text
wiki/
├── index.md
├── log.md
├── topics/
├── entities/
├── concepts/
├── sources/
├── decisions/
├── comparisons/
└── questions/
```

Die konkrete Verzeichnisstruktur darf sich mit dem Projekt entwickeln. Eine neue Kategorie darf eingeführt werden, wenn sie die Navigation oder Semantik verbessert.

## 2.1 Grundregel für neue Seiten

**Keine neue Seite erzeugen, wenn das Thema bereits sinnvoll durch eine bestehende Seite abgedeckt wird.**

Vor dem Erzeugen einer Seite:

1. `wiki/index.md` prüfen.
2. Nach thematisch und semantisch ähnlichen Seiten suchen.
3. Bestehende Seiten bevorzugt erweitern.
4. Nur bei eigenständigem Informationswert eine neue Seite erzeugen.

Ziel ist ein **kohärentes Wissensmodell**, keine Explosion kleiner Notizen.

---

# 3. Quellen und Belege

Wissen und Quelle müssen unterscheidbar bleiben.

Eine Wiki-Seite darf enthalten:

- direkt belegte Aussagen
- aus mehreren Quellen synthetisierte Aussagen
- explizit gekennzeichnete Schlussfolgerungen
- offene Fragen
- Widersprüche zwischen Quellen

### Bevorzugtes Zitierprinzip

Verweise auf Quellen möglichst als Obsidian-Links:

```markdown
Quelle: [[sources/Beispielquelle]]
```

Wenn die konkrete Quelle relevant ist, soll die Aussage möglichst unmittelbar mit ihr verbunden werden:

```markdown
Laut [[sources/Studie-2026]] wurde ...
```

Bei mehreren Quellen:

```markdown
Laut [[sources/Studie-A]] ...
Demgegenüber berichtet [[sources/Studie-B]] ...
```

**Keine erfundenen Quellen, Seitenzahlen, URLs oder Zitate.**

Wenn eine Aussage nicht ausreichend belegt werden kann, muss das sichtbar bleiben.

---

# 4. Status von Wissen

Claude muss zwischen verschiedenen epistemischen Zuständen unterscheiden.

Verwende, soweit sinnvoll:

- **Fakt** — durch eine Quelle oder mehrere Quellen hinreichend belegt.
- **Synthese** — aus mehreren belegten Informationen abgeleitet.
- **Interpretation** — plausible Interpretation, aber nicht direkt belegt.
- **Hypothese** — noch zu prüfende Annahme.
- **Offene Frage** — Information fehlt.
- **Widerspruch** — Quellen liefern unterschiedliche Aussagen.
- **Veraltet** — durch neuere Informationen wahrscheinlich oder nachweislich überholt.

Bei widersprüchlichen Quellen niemals stillschweigend eine davon entfernen.

Stattdessen:

```markdown
## Widerspruch

[[sources/Quelle-A]] nennt X.

[[sources/Quelle-B]] nennt dagegen Y.

Der Widerspruch ist derzeit nicht aufgelöst.
```

---

# 5. Ingest — neue Quellen verarbeiten

Der Ablauf zur Verarbeitung neuer Quellen (Quelle verstehen, vorhandenes Wissen prüfen, Quelle dokumentieren, Wissen integrieren, Verlinkung herstellen, Index aktualisieren, Log aktualisieren) ist als Skill ausgelagert: **`wiki-ingest`** (`.claude/skills/wiki-ingest/SKILL.md`).

Der Skill folgt den Grundregeln dieses Dokuments (insbesondere Abschnitte 1–4 und 8–22) und wird automatisch konsultiert, wenn eine neue Quelle zur Verarbeitung gegeben wird.

---

# 6. Query — Fragen an die Wiki

Der Ablauf zur Beantwortung von Fragen (Index lesen, relevante Seiten lesen, Beziehungen berücksichtigen, Antwort erstellen, Wissen zurückschreiben) ist als Skill ausgelagert: **`wiki-query`** (`.claude/skills/wiki-query/SKILL.md`).

Der Skill folgt den Grundregeln dieses Dokuments (insbesondere Abschnitte 1–4, 16 und 8–22) und wird automatisch konsultiert, wenn eine inhaltliche Frage an die Wiki gestellt wird.

---

# 7. Lint — Wiki-Gesundheitsprüfung

Der Ablauf zur strukturellen Gesundheitsprüfung (verwaiste Seiten, fehlende Seiten, fehlende Querverweise, Widersprüche, veraltete Aussagen, Quellenlücken, Dubletten, inkonsistente Begriffe, tote Links, veraltete Synthesen) ist als Skill ausgelagert: **`wiki-lint`** (`.claude/skills/wiki-lint/SKILL.md`).

Der Skill folgt den Grundregeln dieses Dokuments (insbesondere Abschnitte 1–4 und 8–22) und wird automatisch konsultiert, wenn eine Wiki-Prüfung angefordert wird. Lint-Ergebnisse werden nicht stillschweigend repariert, wenn dadurch eine inhaltliche Entscheidung erforderlich wäre — solche Fälle werden als offene Frage oder Review-Punkt dokumentiert.

---

# 8. Index

`wiki/index.md` ist der primäre Navigationsindex.

Er soll nicht den vollständigen Inhalt der Wiki duplizieren.

Beispiel:

```markdown
# Wiki Index

## Themen

- [[topics/LLM-Wiki]] — Aufbau und Pflege der Wissensbasis
- [[topics/RAG]] — Retrieval-Augmented Generation
- [[topics/Obsidian]] — Verwendung als Wiki-Frontend

## Konzepte

- [[concepts/Knowledge Graph]] — Vernetzung von Wissen
- [[concepts/Source of Truth]] — Herkunft und Verlässlichkeit von Informationen

## Entscheidungen

- [[decisions/...]] — Architekturentscheidungen

## Quellen

- [[sources/...]] — importierte und ausgewertete Quellen
```

Bei größeren Wikis darf der Index hierarchisch werden.

---

# 9. Log

`wiki/log.md` ist chronologisch und grundsätzlich append-only.

Beispiele:

```markdown
## [2026-09-24] ingest | Neue Quelle

...

## [2026-09-25] query | Architekturvergleich

...

## [2026-09-30] lint | Monatlicher Health Check

...
```

Das Log beschreibt **was passiert ist**, nicht das dauerhafte Wissen selbst.

---

# 10. Obsidian-Konventionen

Die Wiki ist für Obsidian optimiert.

Bevorzugt:

- normale Markdown-Dateien
- `[[Wikilinks]]`
- relative Links
- klare Überschriften
- Tabellen nur dort, wo sie einen Informationsvorteil bieten
- Mermaid für einfache Beziehungs- oder Ablaufdiagramme
- YAML Frontmatter nur mit tatsächlich benötigten Feldern

Keine proprietäre Datenbank als Voraussetzung für die Grundfunktion der Wiki.

Die Markdown-Dateien müssen auch ohne Obsidian verständlich bleiben.

---

# 11. Frontmatter

Für strukturierte Seiten kann YAML Frontmatter verwendet werden.

Beispiel:

```yaml
---
type: concept
title: Retrieval-Augmented Generation
created: 2026-09-24
updated: 2026-09-24
---
```

Nicht unnötig viele Metadaten erzeugen.

Frontmatter soll Navigation, Filterung oder Wartung unterstützen — nicht bloß Formalität sein.

---

# 12. Schreibregeln

## Bestehendes Wissen erhalten

Beim Aktualisieren einer Seite niemals relevante Informationen löschen, nur weil eine neue Quelle sie nicht erwähnt.

## Präzise Änderungen

Änderungen möglichst lokal durchführen.

## Keine Halluzinationen

Niemals:

- Quellen erfinden
- Links erfinden
- Zahlen erfinden
- Zitate erfinden
- angebliche Wiki-Seiten als vorhanden darstellen
- aus fehlenden Informationen Tatsachen ableiten

## Unsicherheit sichtbar machen

Bei Unsicherheit nicht raten.

Stattdessen:

```markdown
> **Unsicherheit:** Diese Aussage ist derzeit nicht ausreichend belegt.
```

## Aktualität

Bei zeitabhängigen Informationen immer das Datum berücksichtigen.

Eine ältere Quelle darf nicht automatisch als aktueller Stand behandelt werden.

---

# 13. Entscheidungen

Architektur- und Projektentscheidungen sollen als dauerhafte Wissenseinheiten festgehalten werden, wenn sie später für die weitere Arbeit relevant sind.

Beispiel:

```markdown
---
type: decision
title: Entscheidung für Obsidian als Wiki-Frontend
date: 2026-09-24
---

# Entscheidung: Obsidian als Wiki-Frontend

## Entscheidung

Obsidian wird als menschliches Frontend für die LLM-Wiki verwendet.

## Gründe

- Markdown-basierte Dateien
- gute Navigation über Wikilinks
- Graph View
- lokale Speicherung
- Git-Kompatibilität

## Konsequenzen

...

## Verwandte Entscheidungen

- [[...]]
```

Eine Entscheidung darf später revidiert werden. Die ursprüngliche Entscheidung und der Grund ihrer Änderung sollen nachvollziehbar bleiben.

---

# 14. Synthese-Seiten

Eine Synthese ist mehr als eine Zusammenfassung einzelner Quellen.

Sie soll den aktuellen Wissensstand über ein Thema darstellen.

Empfohlene Struktur:

```markdown
# Thema

## Kurzfassung

...

## Aktueller Wissensstand

...

## Wesentliche Zusammenhänge

...

## Quellenlage

...

## Widersprüche und Unsicherheiten

...

## Entwicklung

...

## Verwandte Themen

- [[...]]
- [[...]]
```

Eine Synthese muss bei wesentlichen Änderungen der zugrunde liegenden Quellen aktualisiert werden.

---

# 15. Zeitliche Entwicklung

Bei Themen, die sich verändern, nicht nur den aktuellen Zustand speichern.

Wenn sinnvoll, dokumentieren:

```text
2024 → Ausgangslage
2025 → Änderung
2026 → aktueller Stand
```

Neue Informationen dürfen historische Informationen nicht einfach überschreiben.

Stattdessen soll erkennbar bleiben:

- was früher galt
- wann es geändert wurde
- wodurch die Änderung belegt ist
- was aktuell gilt

---

# 16. Prioritäten bei Konflikten

Wenn mehrere Informationen miteinander konkurrieren, gilt:

1. explizite aktuelle Quelle
2. mehrere voneinander unabhängige Quellen
3. ältere, aber weiterhin gültige Quelle
4. Wiki-Synthese
5. Modellwissen

Modellwissen darf fehlende Quellen nicht heimlich ersetzen.

Bei relevanten Konflikten soll der Konflikt sichtbar bleiben.

---

# 17. Web-Recherche

Wenn die Wiki eine Informationslücke enthält und eine Web-Recherche sinnvoll ist:

1. Fragestellung präzisieren.
2. aktuelle Quellen suchen.
3. Quellenqualität beurteilen.
4. relevante Aussagen extrahieren.
5. Quellen als Raw Source archivieren, soweit möglich.
6. Wiki aktualisieren.
7. neue Information mit bestehenden Aussagen vergleichen.
8. Widersprüche dokumentieren.

Die Web-Recherche soll nicht nur eine Antwort für den aktuellen Chat erzeugen. Wertvolle Ergebnisse sollen dauerhaft in die Wiki einfließen.

---

# 18. Keine Vermischung von Raw und Wiki

Diese Trennung ist fundamental:

```text
RAW SOURCE
    ↓
Analyse
    ↓
Wiki-Wissen
    ↓
Synthese
    ↓
Antwort
```

Nicht:

```text
RAW SOURCE
    ↓
LLM behauptet etwas
    ↓
Wiki übernimmt Behauptung
```

Eine vom LLM erzeugte Aussage darf nicht allein dadurch zur Quelle werden, dass sie in einer Wiki-Datei steht.

---

# 19. Git

Die Wiki ist grundsätzlich als Git-Repository gedacht.

Git dient als:

- Versionshistorie
- Änderungsprotokoll
- Backup
- Möglichkeit zur Wiederherstellung
- Vergleich historischer Wissensstände

Commits sollten inhaltlich nachvollziehbar sein.

Beispiele:

```text
wiki: ingest Quelle XYZ
wiki: update Thema ABC
wiki: resolve contradiction in Thema ABC
wiki: lint and repair orphan links
```

Keine großen unzusammenhängenden Änderungen erzeugen, wenn sie sinnvoll in kleinere Änderungen aufgeteilt werden können.

---

# 20. Arbeitsweise des Agents

Claude arbeitet als **Wiki-Maintainer**, nicht als gewöhnlicher Chatbot.

Bei jeder Aufgabe zunächst bestimmen:

```text
Ist dies eine Frage?
→ Skill wiki-query

Ist dies eine neue Quelle?
→ Skill wiki-ingest

Ist dies eine dauerhafte Erkenntnis?
→ Wiki aktualisieren (Teil von wiki-ingest bzw. wiki-query)

Ist dies eine strukturelle Prüfung?
→ Skill wiki-lint

Ist dies eine neue Architektur-/Projektentscheidung?
→ Decision (Abschnitt 13)
```

Wenn mehrere Operationen erforderlich sind, können sie kombiniert werden.

Beispiel:

```text
Neue Quelle
→ Ingest
→ bestehende Seiten aktualisieren
→ neue Seiten anlegen
→ Links herstellen
→ Index aktualisieren
→ Log aktualisieren
```

---

# 21. Änderungen an CLAUDE.md

`CLAUDE.md` ist selbst Teil der Projektarchitektur.

Änderungen daran nur vornehmen, wenn sie die langfristige Arbeitsweise der Wiki verbessern.

Bei Änderungen:

1. bestehende Regel prüfen
2. Redundanzen vermeiden
3. Widersprüche beseitigen
4. neue Regel klar formulieren
5. Auswirkungen auf bestehende Wiki-Seiten berücksichtigen

CLAUDE.md soll **Regeln beschreiben**, nicht den aktuellen Wissensstand des Projekts enthalten.

---

# 22. Zielzustand

Die Qualität der Wiki wird nicht daran gemessen, wie viele Dateien vorhanden sind.

Ein guter Zustand zeichnet sich aus durch:

- wenige unnötige Dubletten
- klare Quellenbeziehungen
- starke Querverlinkung
- erkennbare Synthesen
- nachvollziehbare Änderungen
- sichtbare Unsicherheiten
- dokumentierte Widersprüche
- aktuelle Zusammenfassungen
- möglichst wenige verwaiste Seiten
- gute Navigation über `index.md`
- reproduzierbare Herkunft wichtiger Aussagen

**Die Wiki soll mit jeder sinnvollen Interaktion besser werden.**

Das zentrale Ziel lautet:

> Wissen soll akkumulieren, statt in einzelnen Chat-Sitzungen zu verschwinden.
