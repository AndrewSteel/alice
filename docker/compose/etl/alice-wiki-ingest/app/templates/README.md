# Wiki — technisches Format

Dieses Wiki wird von Alice (`alice-wiki-ingest`, Stufe `wiki`) aus den Quell-Markdowns gepflegt. **Korrekturen
gehören in die Quell-Markdown, die Regeln in `SCHEMA.md`.** Hand-Änderungen an Seiten werden committet, sind aber
nicht geschützt und können beim nächsten Ingest überschrieben werden. Diese Datei wird vom Dienst gepflegt.

## Aufbau

```
wiki/
  README.md            diese Datei (Dienst)
  SCHEMA.md            fachliche Regeln (Mensch; der Dienst legt sie nur an, wenn sie fehlt)
  index.md             Startseite: Liste der Typ-Übersichten
  persons/             Personen              (type: person)
  organizations/       Organisationen        (type: organization)
  contracts/           Verträge              (type: contract)
  accounts/            Konten und Depots     (type: account)
  securities/          Wertpapiere           (type: security)
  places/              Orte                  (type: place)
  topics/              Themen                (type: topic)
    index.md           je Ordner eine Übersicht aller Seiten des Typs (Dienst, `type: index`)
    <titel>-<seiten-id>.md
```

## Seiten-Frontmatter

```yaml
---
type: organization          # person | organization | contract | account | security | place | topic | index
id: p-4k2m9x7qa1            # stabile Seiten-ID: "p-" + 10 Zeichen [a-z0-9]; ändert sich nie
title: Stadtwerke Musterstadt GmbH
aliases:                    # weitere Schreibweisen, auch in Originalschrift
- Stadtwerke Musterstadt
idents:                     # nur Konten, Depots, Wertpapiere: normalisierte Kennungen (IBAN/Konto-/Depotnummer gehasht, ISIN/WKN normalisiert)
- isin:LU2082999306
sources:                    # Quell-IDs, die auf der Seite belegt sind (Vereinigung aller Quellenlinks)
- a1b2c3d4e5f6
merged_ids:                 # optional: IDs von Seiten, die der nächtliche Lint in diese Seite zusammengeführt hat
- p-7h1q0z8w2c
schema: 1
---
```

`idents` ist maschinenlesbar: gleiche Kennung = gleiche Seite, auch bei anderem Namen. IBAN, Konto- und Depotnummern
stehen auf Seiten nur gekürzt (`…1234`), im Frontmatter nur als Hash. Der Seitentitel hat lateinische Buchstaben
(Originalschrift als Alias).

Der Dateiname (`<titel>-<seiten-id>.md`) folgt dem Titel und kann sich bei Umbenennung ändern; maßgeblich ist
die Seiten-ID im Frontmatter. Index-Seiten haben die ID `idx-<typ>` bzw. `idx-start`.

`merged_ids` setzt nur der Lint (siehe unten): Hatten zwei Seiten desselben Typs dieselbe harte Kennung, bleibt eine
Seite, die ID der anderen steht hier. Ein Link `page:<id>` auf eine solche ID führt zur verbleibenden Seite (PROJ-131/132
lösen das auf; der Lint schreibt die Links im Wiki selbst um).

## Links

| Ziel | Syntax | Auflösung |
|---|---|---|
| Quelle | `[Quelle](src:a1b2c3d4e5f6)` | Quell-`id` (12 Zeichen) → Register (`GET /sources/<id>`) liefert den aktuellen Pfad der Quell-Markdown bzw. das Original. Gültig auch nach Umbenennung oder Verschieben nach `deleted/`. |
| Seite | `[Titel](page:p-4k2m9x7qa1)` | Seiten-ID → die Seite, deren Frontmatter-`id` passt (Dateiname egal). |

## Aussagen

Jede Aussage ist ein Listenpunkt in einem Abschnitt (`## Abschnitt`) und trägt Zustand, Quellenlink(s) und eine
maschinenlesbare Markierung am Zeilenende:

```
- [**Zustand:** ]Text [Quelle](src:a1b2c3d4e5f6) [Quelle](src:...) <!-- s=3f9a1c2b state=fact date=2026-01 by=7b2e0d41 -->
```

| `state` | Anzeige-Präfix | Bedeutung |
|---|---|---|
| `fact` | — (kein Präfix) | belegter Fakt; ohne Markierung gilt eine Aussage als Fakt |
| `synthesis` | `**Synthese:**` | aus mehreren belegten Informationen abgeleitet |
| `interpretation` | `**Interpretation:**` | plausibel, nicht direkt belegt |
| `hypothesis` | `**Hypothese:**` | zu prüfende Annahme |
| `open_question` | `**Offene Frage:**` | Information fehlt |
| `contradiction` | `**Widerspruch:**` | Quellen sagen Unterschiedliches (beide Aussagen bleiben stehen) |
| `outdated` | `**Veraltet:**` | durch neuere Information überholt; `by` verweist auf die neuere Aussage |

Der Kommentar ist maßgeblich: `s` = Aussagen-ID (8 Zeichen), `state` = Zustand, `date` (optional) = Datum der
Aussage (`JJJJ`, `JJJJ-MM` oder `JJJJ-MM-TT`), `by` (optional) = ID der ablösenden Aussage. Eine Aussage ohne
Quellenlink gibt es nicht; auch Interpretation, Hypothese und Offene Frage verlinken die auslösende Quelle.

## Pflege durch den Dienst

- Je Quelle ein Ingest und ein Git-Commit `wiki: <quell-id> <titel>` des Autors „Alice ETL“ (Massenläufe:
  Sammel-Commits). Ein Ingest wirkt ganz oder gar nicht.
- Quellenlinks setzt der Dienst nur auf die verarbeitete Quelle, ihre Eltern-Mails und Quellen, die auf der
  betroffenen Seite schon belegt sind. Aussagen anderer Quellen werden nie gelöscht, nur als Widerspruch oder
  Veraltet markiert.
- Wird eine Quelle gelöscht oder geändert, entfernt der Dienst ihre Quellenlinks; Aussagen ohne verbleibende
  Quelle fallen weg.

## Nächtlicher Lint (`wiki/LINT.md`)

Jede Nacht (Standard 00:30) prüft der Dienst das ganze Wiki, Commits `wiki-lint: …` des Pipeline-Autors:

- **Mechanisch, ohne LLM:** kaputte Seitenlinks werden Klartext, Quellenlinks auf unbekannte oder gelöschte Quellen
  entfernt (Aussagen ohne Quellenlink entfallen), `sources` neu berechnet, Index-Seiten neu erzeugt, leere Seiten
  gelöscht, Seiten desselben Typs mit gleicher Kennung (`idents`) zusammengeführt (`merged_ids`, Links umgeschrieben).
- **LLM, nur markieren und ergänzen:** Widersprüche und Veraltetes zwischen Seiten (Zustand `contradiction` bzw.
  `outdated`, dazu Quellen- und Seitenlink der Gegenaussage) und Querverweise im Abschnitt „Verwandte Seiten“ — nur
  zwischen Seiten mit gemeinsamer Quelle. Nie löschen oder umformulieren.
- **Bericht `LINT.md`:** behoben / markiert / zu prüfen (Dubletten-Verdacht ohne gemeinsame Kennung, verwaiste Seiten,
  kaputte Seiten). Der Bericht ist keine Wiki-Seite und wird bei jedem Lauf überschrieben (Historie in Git).
