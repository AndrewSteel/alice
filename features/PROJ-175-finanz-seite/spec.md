# PROJ-175: Finanz-Seite in der WebApp

**Erstellt:** 2026-12-28
**Phase:** 4.5

<!-- Der Status steht nur in features/INDEX.md. Diese Datei schreibt nur der Mensch (/write-spec, /refine). -->

## Abhängigkeiten
- Benötigt: PROJ-174 (Finanz-API): alle angezeigten Werte; Pfade und Felder stehen in dessen `design.md`
- Benötigt: PROJ-131 (Wiki-Ansicht): Quellenansicht für den Beleg
- Benötigt: PROJ-121 (Rollenmodell): `admin` und `haushalt` sehen alles, `guest` nichts
- Wird benötigt von: PROJ-179 (Zugänge nachtragen), PROJ-142 (Abschalten der alten Finanz-App)

## Ausgangslage
Die alte Finanz-App ist eine eigene Anwendung ohne Anmeldung, nur auf Deutsch, mit getrennten Ansichten für Wertpapiere und Transaktionen. Depotsummen, Jahreswerte, Steuern und Hinweise auf unvollständige Daten fehlen. Dieses Feature zeigt die Daten der Finanz-API als Seite der WebApp. Die Seite ist rein lesend; der PDF-Upload der alten App ist mit PROJ-173 entfallen.

## User Stories
- Als Haushaltsmitglied möchte ich alle Depots mit Wert, Einstand und Ergebnis auf einen Blick sehen und mich bis zur einzelnen Transaktion durchklicken.
- Als Haushaltsmitglied möchte ich je Wertpapier sehen, was es insgesamt gebracht hat, auch wenn es schon verkauft ist.
- Als Haushaltsmitglied möchte ich die Werte je Kalenderjahr sehen, für alle Depots, ein Depot oder ein Wertpapier.
- Als Haushaltsmitglied möchte ich erkennen, wo Daten fehlen oder nicht aufgehen, damit ich falschen Summen nicht vertraue und die Ursache finde.
- Als Haushaltsmitglied möchte ich zu einer Transaktion den Beleg ansehen.
- Als Haushaltsmitglied möchte ich die Seite auch am Handy nutzen.

## Außerhalb des Umfangs
- Daten erfassen, ändern oder löschen; fehlende Zugänge nachtragen (PROJ-179). Korrekturen geschehen in der Quell-Markdown
- PDF-Upload
- Gesamtliste aller Transaktionen mit Prüfbedarf (PROJ-176)
- Original-PDF öffnen oder herunterladen
- Ein Wertpapier über mehrere Depots zusammengefasst
- Diagramme, Export, Suche, Filter nach Zeitraum
- Automatisches Nachladen im Hintergrund
- Änderungen an Finanz-API, Kurs-Service und ETL
- Abschalten der alten Finanz-App: Ordner `finance_upload/`, Ausnahme in `scripts/deploy-frontend.sh`, n8n-Workflows und alte Datenbank bleiben unverändert (PROJ-142)

## Aufbau der Seite

Drei Ebenen, jede mit den Reitern **Aktuell** (Vorgabe) und **Jahre**. Ein Pfad oben führt zu den höheren Ebenen zurück.

**Ebene 1, Übersicht:** Kopf mit der Gesamtsumme, darunter je Depot eine Karte mit Bank, Depotnummer, Inhaber, aktuellem Wert, Einstandswert, Buchgewinn in EUR und %, Gesamtergebnis nach Steuern.

**Ebene 2, Depot:** Kopf mit der Depotsumme, darunter die Wertpapiere mit Bestand:

| Bereich | Inhalt |
|---|---|
| Spalten (Desktop) | Name mit ISIN und WKN, Bestand, Kurs mit Tagesänderung, Einstandswert, aktueller Wert, Buchgewinn in EUR und %, Gesamtergebnis nach Steuern |
| Karte (Handy) | Name, aktueller Wert, Buchgewinn, Gesamtergebnis nach Steuern |
| Verkaufte Wertpapiere | eingeklappter Bereich mit Anzahl; Name, realisierter Gewinn, Ausschüttungen, Gesamtergebnis nach Steuern |

**Ebene 3, Wertpapier:** Kopf mit Name, ISIN, WKN, Bestand, Kurs mit Tagesänderung und Zeitpunkt sowie allen Werten, darunter die Transaktionen:

| Bereich | Inhalt |
|---|---|
| Zeile | Handelstag, Aktion, Stückzahl, Kurs, Bruttobetrag, Summe Gebühren, Summe Steuern |
| Aufgeklappt | Wertstellung, Handelsplatz, Auftragsnummer, Devisenkurs, Ausschüttung je Stück, Gebühren und Steuern einzeln, Schaltfläche „Beleg“ |

**Kopf aller Ebenen („alle Werte“):** aktueller Wert, Einstandswert, Buchgewinn in EUR und %, realisierter Gewinn, Ausschüttungen, Gebühren, Steuern, Gesamtergebnis vor und nach Steuern.

**Reiter „Jahre“:** ein Eintrag je Jahr, neuestes zuerst.

| Bereich | Inhalt |
|---|---|
| Spalten (Desktop) | Jahr, Käufe inkl. Wiederanlagen, Verkäufe, Ausschüttungen, realisiertes Ergebnis nach Steuern, Wert am Jahresende, Gesamtergebnis nach Steuern |
| Karte (Handy) | Jahr, Wert am Jahresende, Gesamtergebnis nach Steuern |
| Aufgeklappt | Käufe und Wiederanlagen getrennt, realisierter Gewinn, Gebühren, Steuern, Einstandswert und Buchgewinn am Jahresende, realisiertes Ergebnis und Gesamtergebnis vor Steuern; am Handy auch die fehlenden Spalten |
| Summe | realisierter Gewinn, Ausschüttungen, Gebühren, Steuern, Gesamtergebnis vor und nach Steuern; für andere Werte keine Summe |

**Hinweise** (Warnzeichen mit Text):

| Fall | Am Wertpapier | An Depot, Gesamtsumme und Jahr |
|---|---|---|
| Zugang fehlt (`incomplete`) | „Zugang fehlt: 60 Stück ohne Kaufbeleg“ | Anzahl unvollständiger Wertpapiere |
| Kein Kurs | „Kein Kurs verfügbar“ | Anzahl ohne Kurs, „nicht im Wert enthalten“ |
| Kurs veraltet | „Kurs veraltet“ mit Zeitpunkt | Anzahl mit veraltetem Kurs (nicht am Jahr) |
| `amount_mismatch` | Anzahl betroffener Transaktionen | Anzahl betroffener Transaktionen (nicht am Jahr) |

## Akzeptanzkriterien

### Zugang und Navigation
- [ ] AK-1: Angenommen ein Nutzer mit Rolle `haushalt` oder `admin`, wenn er das Nutzermenü öffnet, dann steht dort direkt nach „Wiki“ der Eintrag „Finanzen“ und führt zur Übersicht. Auf der Finanz-Seite selbst fehlt der Eintrag, wie bei „Wiki“.
- [ ] AK-2: Angenommen ein Nutzer mit Rolle `guest`, wenn er das Nutzermenü öffnet, dann fehlt der Eintrag; ruft er die Adresse direkt auf, erscheint „Kein Zugriff“ und es geht keine Anfrage an `/api/finance/`.
- [ ] AK-3: Angenommen keine Anmeldung, wenn eine Adresse der Finanz-Seite aufgerufen wird, dann erscheint die Anmeldung wie bei den übrigen Seiten.
- [ ] AK-4: Angenommen die Übersicht, wenn der Nutzer ein Depot und dann ein Wertpapier anklickt, dann öffnen sich Ebene 2 und 3, und der Pfad oben führt zu jeder höheren Ebene zurück.
- [ ] AK-5: Angenommen eine beliebige Ebene mit einem beliebigen Reiter, wenn der Nutzer neu lädt oder die Adresse in einem neuen Tab öffnet, dann erscheinen dieselbe Ebene und derselbe Reiter; „Zurück“ und „Vor“ im Browser funktionieren. Das gilt auch hinter nginx.

### Übersicht und Depot
- [ ] AK-6: Angenommen zwei Depots, wenn die Übersicht geöffnet wird, dann zeigt sie die Gesamtsumme mit allen Werten und je Depot die Karte aus „Aufbau der Seite“.
- [ ] AK-7: Angenommen ein Depot mit Beständen, wenn es geöffnet wird, dann zeigt es den Kopf mit allen Werten und die Wertpapiere mit den Spalten aus „Aufbau der Seite“, sortiert nach aktuellem Wert, größter zuerst.
- [ ] AK-8: Angenommen die Tabelle am Desktop, wenn der Nutzer auf eine Spaltenüberschrift klickt, dann wird danach sortiert, beim zweiten Klick umgekehrt; leere Werte stehen immer am Ende. Beträge werden als Zahlen sortiert, nicht als Text.
- [ ] AK-9: Angenommen 12 vollständig verkaufte Wertpapiere, wenn das Depot geöffnet wird, dann stehen sie im eingeklappten Bereich „Verkaufte Wertpapiere (12)“ mit dem Hinweis, dass sie in den Summen enthalten sind; aufgeklappt sind sie anklickbar. Ohne verkaufte Wertpapiere fehlt der Bereich.

### Wertpapier und Transaktionen
- [ ] AK-10: Angenommen ein Wertpapier, wenn es geöffnet wird, dann zeigt der Kopf alle Werte und den Zeitpunkt des Kurses, und die Transaktionen stehen neueste zuerst mit übersetzten Aktionen (Kauf, Verkauf, Wiederanlage, Ausschüttung, Vorabpauschale, Storno).
- [ ] AK-11: Angenommen eine Transaktion, wenn der Nutzer sie aufklappt, dann erscheinen die Angaben aus „Aufbau der Seite“; Angaben ohne Wert werden weggelassen.
- [ ] AK-12: Angenommen eine Transaktion mit Quell-ID, wenn der Nutzer „Beleg“ anklickt, dann öffnet sich die Quellenansicht wie im Wiki mit diesem Dokument, am Desktop neben der Liste, am Handy darüber. Nach dem Schließen ist die Liste unverändert.
- [ ] AK-13: Angenommen drei nicht zählende Transaktionen (Dublette, storniert, Storno), wenn das Wertpapier geöffnet wird, dann sind sie ausgeblendet und der Schalter „Nicht gezählte anzeigen (3)“ ist sichtbar. Eingeschaltet erscheinen sie grau, mit dem Grund als Text. Ohne solche Transaktionen fehlt der Schalter.
- [ ] AK-14: Angenommen eine nicht zählende Transaktion mit bekanntem Gegenstück, wenn der Nutzer den Verweis anklickt, dann wird das Gegenstück in der Liste sichtbar und hervorgehoben.

### Jahre
- [ ] AK-15: Angenommen der Reiter „Jahre“ auf Ebene 1, 2 oder 3, wenn er geöffnet wird, dann zeigt er die Jahreswerte für alle Depots, dieses Depot bzw. dieses Wertpapier in diesem Depot, neuestes Jahr zuerst, das laufende Jahr als „vorläufig“ markiert.
- [ ] AK-16: Angenommen Käufe von 1.000,10 und Wiederanlagen von 50,20 in einem Jahr, wenn das Jahr angezeigt wird, dann steht in der Spalte Käufe 1.050,30 und aufgeklappt stehen beide Werte getrennt.
- [ ] AK-17: Angenommen mehrere Jahre, wenn der Reiter geöffnet ist, dann zeigt die Summe nur die Werte aus „Aufbau der Seite“, übernommen aus der API.
- [ ] AK-18: Angenommen der Reiter „Jahre“, wenn der Nutzer das Info-Zeichen anklickt oder antippt, dann erklärt ein kurzer Text: Das realisierte Ergebnis enthält Verkäufe und Ausschüttungen, das Gesamtergebnis zusätzlich die Wertänderung der gehaltenen Stücke.

### Hinweise auf unvollständige Daten
- [ ] AK-19: Angenommen eine Position mit `incomplete` und 60 ungedeckten Stücken, wenn Übersicht, Depot, Wertpapier und Jahre geöffnet werden, dann erscheinen die Hinweise aus der Tabelle „Hinweise“, am Wertpapier mit der Stückzahl.
- [ ] AK-20: Angenommen eine Position ohne Kurs, wenn sie angezeigt wird, dann stehen bei aktuellem Wert, Buchgewinn und Gesamtergebnis „–“ und der Hinweis; Depot und Gesamtsumme zeigen die Teilsumme mit der Anzahl und beim Gesamtergebnis „–“. Nirgends wird aus einem fehlenden Wert eine 0.
- [ ] AK-21: Angenommen ein veralteter Kurs, wenn Übersicht, Depot und Wertpapier geöffnet werden, dann erscheinen die Hinweise aus der Tabelle, am Wertpapier mit dem Zeitpunkt des Kurses.
- [ ] AK-22: Angenommen eine Transaktion mit `amount_mismatch`, wenn der Nutzer den Hinweisen folgt, dann sieht er die Anzahl an Gesamtsumme, Depot und Wertpapier und an der Transaktion das Zeichen mit der Differenz in EUR.
- [ ] AK-23: Angenommen die Transaktion mit `amount_mismatch` zählt nicht und ist ausgeblendet, wenn der Nutzer am Wertpapier den Hinweis anklickt, dann werden die nicht gezählten eingeblendet und die betroffene Transaktion ist sichtbar.
- [ ] AK-24: Angenommen ein Warnzeichen, wenn der Nutzer es am Handy antippt oder per Tastatur auswählt, dann ist der Text lesbar; er hängt nicht vom Überfahren mit der Maus ab.

### Laden und Fehler
- [ ] AK-25: Angenommen eine geöffnete Ebene, wenn der Nutzer die Ebene oder den Reiter wechselt oder „Aktualisieren“ anklickt, dann werden die Daten neu von der API geladen; ohne Aktion des Nutzers wird nicht nachgeladen.
- [ ] AK-26: Angenommen schon geladene Daten, wenn „Aktualisieren“ läuft, dann bleiben die Zahlen sichtbar und das Laden ist erkennbar; schlägt es fehl, bleiben sie mit Fehlerhinweis und „Erneut versuchen“ stehen.
- [ ] AK-27: Angenommen das erste Laden, wenn es läuft, dann erscheinen Platzhalter; schlägt es fehl, ein Fehlertext mit „Erneut versuchen“.
- [ ] AK-28: Angenommen `depot_not_found`, `instrument_not_found` oder `invalid_id`, wenn die Seite geladen wird, dann erscheint „Depot nicht gefunden“ bzw. „Wertpapier nicht gefunden“ mit einem Link zur Übersicht.
- [ ] AK-29: Angenommen ein Fehler der API, wenn er angezeigt wird, dann als übersetzter Text, nie als Fehlercode oder technische Meldung.

### Darstellung und Sprache
- [ ] AK-30: Angenommen die Spracheinstellung Deutsch oder Englisch, wenn die Seite angezeigt wird, dann folgen alle Texte, Zahlen und Daten dieser Sprache (1.234,56 € bzw. €1,234.56); im Code stehen keine festen Anzeigetexte.
- [ ] AK-31: Angenommen beliebige Werte, wenn sie angezeigt werden, dann haben Beträge und Prozentwerte 2 Nachkommastellen, Kurse 2 bis 4, und Stückzahlen erscheinen ungerundet ohne überflüssige Nullen.
- [ ] AK-32: Angenommen Gewinne und Verluste, wenn sie angezeigt werden, dann sind sie an Farbe und Vorzeichen erkennbar, im hellen und im dunklen Design.
- [ ] AK-33: Angenommen eine Bildschirmbreite von 375 Pixeln, wenn alle Ebenen und Reiter geöffnet werden, dann erscheinen Wertpapiere und Jahre als Karten und die Seite lässt sich nicht waagerecht verschieben.

### Alte Finanz-App
- [ ] AK-34: Angenommen die Seitenleiste und die Dienste-Kachel im Dashboard, wenn sie angezeigt werden, dann fehlt der Link „Finance Upload“; alle anderen Links sind unverändert.
- [ ] AK-35: Angenommen das Frontend-Deploy, wenn `scripts/deploy-frontend.sh` läuft, dann bleibt der Ordner `finance_upload/` erhalten (Skript unverändert).

### Live-Test nach Deploy
- [ ] AK-36 (Live-Test nach Deploy): Alle Depots, Wertpapiere und Jahre lassen sich mit echten Daten am Desktop und am Handy öffnen; die Werte entsprechen der API.
- [ ] AK-37 (Live-Test nach Deploy): Die bekannte Position mit Verkauf ohne Zugang ist über die Hinweise auffindbar, ebenso jeder offene `amount_mismatch`; der Nutzer sieht diese an und entscheidet je Fall über Korrektur oder Annahme.
- [ ] AK-38 (Live-Test nach Deploy): Der Beleg einer Transaktion öffnet das richtige Dokument.
- [ ] AK-39 (Live-Test nach Deploy): Die alte Finanz-App ist über ihre direkte Adresse weiter erreichbar.

## Edge Cases
- EC-1: Keine Finanzdaten → Übersicht mit dem Text „Noch keine Depotdaten vorhanden“ und kurzer Erklärung, dass Abrechnungen automatisch aus Dokumenten und Mails übernommen werden; ebenso ein leerer Text im Reiter „Jahre“.
- EC-2: Depot nur mit verkauften Wertpapieren → Hinweis „Keine Wertpapiere im Bestand“, der Bereich der verkauften ist aufgeklappt.
- EC-3: Kurs-Service nicht erreichbar → die API antwortet erst nach bis zu 8 Sekunden; die Seite wartet darauf und zeigt dann alle Positionen ohne Kurs nach AK-20.
- EC-4: Ein Neuaufbau hat die Kennung eines Depots geändert → alte Lesezeichen führen zu AK-28.
- EC-5: Beleg inzwischen gelöscht oder nicht gefunden → die Quellenansicht zeigt ihren vorhandenen Hinweis, die Finanz-Seite bleibt bedienbar.
- EC-6: Schneller Wechsel zwischen Depots → eine verspätete Antwort überschreibt nie die Anzeige des zuletzt gewählten Depots.
- EC-7: Anmeldung läuft während der Nutzung ab → Verhalten wie auf den übrigen Seiten.
- EC-8: Transaktion ohne Quell-ID → die Schaltfläche „Beleg“ fehlt.
- EC-9: Nur nicht zählende Transaktionen vorhanden → Hinweis statt leerer Liste, der Schalter ist sichtbar.
- EC-10: Steuererstattung → negativer Betrag bei den Steuern, als solcher sichtbar.
- EC-11: Sehr lange Wertpapiernamen → werden umgebrochen oder gekürzt, der volle Name steht auf Ebene 3.

## Technische Anforderungen
- Teil der bestehenden WebApp (statischer Export), kein neuer Container, keine Änderung an API oder Datenbank.
- Die Seite rechnet nicht selbst. Einzige Ausnahme ist die Summe aus Käufen und Wiederanlagen (AK-16), centgenau.
- Die vorhandene Quellenansicht wird wiederverwendet; das Wiki verhält sich unverändert.
- Beträge, Inhaber und Depotnummern erscheinen nicht in der Browser-Konsole und werden nicht im Browser gespeichert. In Adressen stehen nur Depot-Kennung und ISIN.
- Tests im Browser mit nachgestellter API; Testdaten sind erfunden. Das Repo ist öffentlich: keine echten Depotnummern, Namen oder Bestände.

## Offene Fragen
- Keine

## Product Decisions
- **Eine Seite mit drei Ebenen statt getrennter Ansichten:** In der alten App musste man Depot und Wertpapier für Transaktionen neu auswählen (2026-12-28)
- **Jahreswerte als Reiter auf jeder Ebene:** Sie beziehen sich so immer auf das, was gerade angezeigt wird (2026-12-28)
- **Wenige Spalten, übrige Werte im Kopf und auf Ebene 3:** Mehr als 15 Werte nebeneinander sind nicht lesbar (2026-12-28)
- **Verkaufte Wertpapiere eingeklappt:** Der Bestand steht im Vordergrund, die Summen bleiben nachvollziehbar (2026-12-28)
- **Nicht zählende Transaktionen ausgeblendet, aber einblendbar:** Sie stören im Alltag, sind aber zur Klärung nötig (2026-12-28)
- **Beleg über die Quellenansicht des Wikis:** vorhanden und ausreichend; das Öffnen der Original-PDF beträfe alle Dokumente und wäre ein eigenes Feature (2026-12-28)
- **Kein Diagramm:** vom Nutzer nicht gewünscht, später ergänzbar (2026-12-28)
- **Kein automatisches Nachladen:** Die Seite dient dem Überblick, nicht dem Handel (2026-12-28)
- **Alte App verliert nur den Link:** Ohne die Ausnahme im Deploy-Skript würde das erste Frontend-Deploy sie löschen, noch vor dem Vergleich im Live-Test; das Aufräumen übernimmt PROJ-142 (2026-12-28)
