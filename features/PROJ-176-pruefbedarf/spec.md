# PROJ-176: Prüfbedarf in der ETL-Status-Ansicht

**Erstellt:** 2026-12-29
**Phase:** 4.5

<!-- Der Status steht nur in features/INDEX.md. Diese Datei schreibt nur der Mensch (/write-spec, /refine). -->

## Abhängigkeiten
- Benötigt: PROJ-122 (ETL-Status-Ansicht) — Seite, Quellen-Detail, Kachel „ETL“
- Benötigt: PROJ-118/PROJ-119 (Klassifizierung, strukturierte Dokumentdaten) — Merker und Werte von Dokumenten, Kontoauszügen und Rechnungen
- Benötigt: PROJ-173 (Finanzdaten im ETL) — Merker der Wertpapierabrechnungen, Pflichtfelder einer Transaktion
- Benötigt: PROJ-131 (Wiki-Ansicht) — Quellenpanel mit Vorschaubild, Zusammenfassung und Text

## Überblick
Die ETL-Status-Ansicht bekommt den Bereich „Prüfbedarf“. Er zeigt dem Admin Dokumente, die technisch fehlerfrei verarbeitet wurden, deren Inhalt aber auffällig ist. Der Admin sieht die Rechnung hinter dem Merker, vergleicht sie mit dem Text und hakt geprüfte Fälle ab.

## Die Merker

| Merker | Gilt, wenn | Werte im Detail | Vergleichswert (Häkchen verfällt bei Änderung) |
|---|---|---|---|
| Saldo geht nicht auf | `balance_mismatch` | Anfangssaldo, Summe der Buchungen, erwarteter und gelesener Endsaldo, Differenz | Differenz |
| Positionen passen nicht zur Summe | `line_items_mismatch` | Summe der Positionen, Netto, Brutto, Differenz | Differenz |
| Beträge gehen nicht auf | `amount_mismatch` | Aktion, Stückzahl, Kurs bzw. Betrag je Stück, Devisenkurs, Brutto, Gebühren, Steuern, Endbetrag, Differenz | Differenz |
| Abrechnung ohne Transaktion | Wertpapierabrechnung, Stufe `database` ist `done`, keine Transaktion vorhanden | fehlende Pflichtangaben | Menge der fehlenden Angaben |
| Storno ohne Original | `cancellation_unmatched` | eigene und stornierte Auftragsnummer, Depot, ISIN | stornierte Auftragsnummer |
| Klassifizierung unsicher | `classification_uncertain` | erkannter Typ, Sicherheit in Prozent | erkannter Typ |
| Sprache der Zusammenfassung unsicher | `summary_language_uncertain` | Zusammenfassung | Text der Zusammenfassung |

- Gezählt werden Merker, nicht Dokumente. Ein Dokument mit zwei Merkern erscheint zweimal und wird je Merker abgehakt.
- **Offen** ist ein Merker ohne gültiges Häkchen. Gelöschte Quellen zählen nicht und erscheinen nicht.

## User Stories
- Als Admin möchte ich je Merker sehen, wie viele Dokumente auffällig sind, damit ich weiß, wo Daten falsch sein können.
- Als Admin möchte ich im Detail die Rechnung hinter dem Merker und den Text des Dokuments sehen, damit ich den Fall beurteilen kann.
- Als Admin möchte ich geprüfte Fälle abhaken, damit neue Fälle nicht zwischen alten untergehen.
- Als Admin möchte ich erkennen, welche Wertpapierabrechnungen in den Finanzdaten fehlen, damit Bestand und Gewinn stimmen.
- Als Admin möchte ich die Zahl der offenen Fälle auf dem Dashboard sehen, damit ich nicht eigens nachsehen muss.

## Außerhalb des Umfangs
- Werte in der WebApp korrigieren (bleibt Handkorrektur in der Quell-Markdown)
- Fehlende Zugänge im Depot nachtragen (PROJ-179)
- Neue Prüfungen, geänderte Toleranzen oder Schwellen, erneute Klassifizierung
- Einzelne Buchungen oder Rechnungspositionen als Tabelle
- Original-PDF öffnen oder herunterladen
- Mehrere Fälle auf einmal abhaken, Notizen zum Häkchen
- Benachrichtigungen, Zugriff für `haushalt` oder `guest`, Anzeige per Sprache
- Einfluss auf die Ampel der Kachel „ETL“

## Akzeptanzkriterien

### Übersicht und Liste
- [ ] AK-1: Angenommen ein `admin`, wenn er die ETL-Seite öffnet, dann gibt es neben den vorhandenen Bereichen den Bereich „Prüfbedarf“ mit der Anzahl offener Merker in der Beschriftung.
- [ ] AK-2: Angenommen Testdaten mit bekannter Anzahl je Merker, wenn der Bereich geöffnet wird, dann zeigt er alle sieben Merker mit genau ihrer Anzahl offener Fälle, auch bei 0.
- [ ] AK-3: Angenommen ein Klick auf einen Merker, wenn die Liste lädt, dann enthält sie genau dessen offene Fälle mit Titel, Dokumenttyp, Dokumentdatum, Merker und Kurzangabe (Differenz mit Währung, fehlende Angaben, Typ mit Sicherheit); ohne Auswahl enthält sie alle offenen Fälle.
- [ ] AK-4: Angenommen Fälle mit und ohne Dokumentdatum, wenn die Liste lädt, dann steht das neueste Datum oben und Fälle ohne Datum am Ende.
- [ ] AK-5: Angenommen 120 Fälle, wenn die Liste geöffnet wird, dann lädt sie seitenweise, und alle 120 sind erreichbar.
- [ ] AK-6: Angenommen ein bekannter Titelteil oder eine `id`, wenn der Admin danach sucht, dann zeigt die Liste nur passende Fälle.
- [ ] AK-7: Angenommen ein Dokument mit zwei Merkern, wenn die Liste ohne Auswahl geöffnet wird, dann erscheint es mit jedem Merker einmal, und die Gesamtzahl zählt beide.
- [ ] AK-8: Angenommen eine gelöschte Quelle mit Merker, wenn der Bereich geöffnet wird, dann ist sie weder gezählt noch gelistet.
- [ ] AK-9: Angenommen eine Wertpapierabrechnung ohne Bruttobetrag und ohne Transaktion, wenn ihre Stufe `database` auf `done` steht, dann gilt „Abrechnung ohne Transaktion“; steht die Stufe auf `pending`, `running` oder `failed`, gilt der Merker nicht.

### Detail
- [ ] AK-10: Angenommen ein Klick auf einen Fall, wenn das Quellen-Detail öffnet, dann steht oben der Abschnitt „Prüfbedarf“ mit jedem Merker der Quelle und den Werten laut Tabelle; fehlende Werte sind als „nicht erkannt“ gekennzeichnet.
- [ ] AK-11: Angenommen ein Kontoauszug mit Anfangssaldo 1.000,00, Buchungen −200,00 und +50,00 und Endsaldo 900,00, wenn das Detail öffnet, dann stehen dort Summe −150,00, erwartet 850,00, gelesen 900,00 und Differenz 50,00.
- [ ] AK-12: Angenommen eine Abrechnung ohne Depotnummer und ISIN, wenn das Detail öffnet, dann sind genau diese beiden Pflichtangaben als fehlend genannt.
- [ ] AK-13: Angenommen eine Quelle ohne Merker, wenn ihr Detail öffnet, dann fehlt der Abschnitt, und das Detail ist sonst unverändert.
- [ ] AK-14: Angenommen ein Fall im Detail, wenn der Admin „Inhalt ansehen“ klickt, dann öffnet das Quellenpanel mit Vorschaubild, Zusammenfassung und Text dieser Quelle; nach dem Schließen sind Detail und Liste mit Filter und Seite unverändert da.

### Abhaken
- [ ] AK-15: Angenommen ein offener Fall, wenn der Admin „Als geprüft markieren“ klickt, dann verschwindet er aus der Liste der offenen Fälle, alle Zahlen sinken um 1, und an der Quelle steht ein Ereignis mit Merker und Name des Admins.
- [ ] AK-16: Angenommen ein Dokument mit zwei Merkern, wenn einer abgehakt wird, dann bleibt der andere offen.
- [ ] AK-17: Angenommen abgehakte Fälle, wenn der Admin den Filter auf „geprüft“ stellt, dann sieht er genau diese mit Zeitpunkt und Name; mit „alle“ sieht er offene und geprüfte.
- [ ] AK-18: Angenommen ein abgehakter Fall, wenn der Admin die Markierung zurücknimmt, dann ist er wieder offen, und an der Quelle steht ein Ereignis.
- [ ] AK-19: Angenommen ein abgehakter Fall, wenn die Dokumentdaten der Quelle neu geschrieben werden (Neuaufbau) und der Vergleichswert laut Tabelle gleich bleibt, dann bleibt er abgehakt.
- [ ] AK-20: Angenommen ein abgehakter Fall, wenn sich der Vergleichswert laut Tabelle ändert (z. B. Differenz 50,00 → 70,00), dann ist er wieder offen.
- [ ] AK-21: Angenommen eine unsichere Klassifizierung ist abgehakt, wenn sich nur die Sicherheit ändert, der Typ aber nicht, dann bleibt sie abgehakt.
- [ ] AK-22: Angenommen ein Merker ist durch korrigierte Daten entfallen, wenn die Liste lädt, dann erscheint er in keinem Filter mehr.
- [ ] AK-23: Angenommen ein beliebiger Fall, wenn er abgehakt oder zurückgenommen wird, dann sind Quell-Markdown, Dokumentdaten, Finanzdaten und Stufen-Zustände unverändert.

### Dashboard-Kachel
- [ ] AK-24: Angenommen 7 offene Merker, wenn das Dashboard angezeigt wird, dann hat die Kachel „ETL“ die zusätzliche Zeile „Prüfbedarf“ mit 7; ein Klick darauf öffnet die ETL-Seite direkt im Bereich „Prüfbedarf“.
- [ ] AK-25: Angenommen offene Merker und sonst alle Bedingungen für Grün, wenn die Kachel angezeigt wird, dann bleibt die Ampel grün.

### Zugang, Darstellung, Last
- [ ] AK-26: Angenommen ein `haushalt`-, ein `guest`-Nutzer und ein nicht angemeldeter Aufruf, wenn sie die neuen Schnittstellen (Lesen, Abhaken, Zurücknehmen) aufrufen, dann antworten sie mit 403 bzw. 401 und ändern nichts.
- [ ] AK-27: Angenommen Sprache Deutsch bzw. Englisch, wenn der Admin Bereich, Detail und Kachel öffnet, dann sind alle Oberflächentexte in dieser Sprache, technische Merkernamen erscheinen nicht, und Beträge und Daten sind passend formatiert.
- [ ] AK-28: Angenommen eine Bildschirmbreite von 375 px, wenn der Admin den Bereich bedient, dann sind alle Aktionen erreichbar, und die Seite scrollt nicht horizontal.
- [ ] AK-29: Angenommen 60.000 Quellen und 5.000 Merker in der Wegwerf-DB, wenn Zahlen bzw. eine Listenseite abgerufen werden, dann dauert das jeweils < 1 s, ohne Zugriff auf Repo oder NAS.
- [ ] AK-30 (Live-Test nach Deploy): Der Admin vergleicht die Anzahl je Merker mit der Datenbank, prüft je einen vorhandenen Fall pro Merker gegen das Dokument, hakt einen ab und nimmt ihn zurück.

## Edge Cases
- EC-1: Kein offener Fall → „Kein Prüfbedarf“ statt leerer Tabelle.
- EC-2: Der Vergleichswert ändert sich, während das Detail offen ist → Das Abhaken wird mit Hinweis abgelehnt, die Ansicht lädt neu; nie wird ein ungesehener Wert abgehakt.
- EC-3: Abhaken oder Zurücknehmen aus zwei Tabs → Die zweite Aktion ändert nichts und meldet keinen Fehler.
- EC-4: `amount_mismatch` ohne Differenz → Der Fall erscheint mit „Differenz nicht bestimmbar“ und ist abhakbar.
- EC-5: Ein Merker entfällt und kommt mit demselben Vergleichswert zurück → Das Häkchen gilt wieder.
- EC-6: Quelle gelöscht und zurückgekehrt → Das Häkchen gilt weiter, wenn der Vergleichswert gleich ist.
- EC-7: Datenbank nicht erreichbar → wie PROJ-122: Banner, letzte Daten als „veraltet“, Aktionen deaktiviert.
- EC-8: Quellenpanel nicht erreichbar → Fehler im Panel mit „Erneut versuchen“, das Detail bleibt nutzbar.
- EC-9: Die Seite aktualisiert sich automatisch → Auswahl, Filter, Suche und Listenseite bleiben erhalten.

## Technische Anforderungen
- Kein neuer Container
- Häkchen überstehen einen Neuaufbau aller Stufen; bei Verlust der Datenbank dürfen sie verloren gehen (Sicherung über das Datenbank-Backup)

## Offene Fragen
- Keine

## Product Decisions
- _Abhaken statt reiner Anzeige_: Nicht korrigierbare Fälle blieben sonst dauerhaft stehen und verdeckten neue. (2026-12-29)
- _Häkchen verfällt bei geändertem Vergleichswert_: Ein neuer Wert ist ungeprüft. Die Sicherheit der Klassifizierung zählt nicht, weil sie bei jedem Lauf leicht schwanken kann. (2026-12-29)
- _„Abrechnung ohne Transaktion“ aufgenommen_: Diese Abrechnungen fehlen in Bestand und Gewinn, bisher ohne Hinweis. (2026-12-29)
- _Sprach-Merker aufgenommen_: Die alte Kachel mit dieser Warnung entfällt mit PROJ-142. (2026-12-29)
- _Rechnung und Text statt Tabelle_: Der erkannte Text reicht zum Nachsehen. (2026-12-29)
- _Zahl auf der Kachel, keine Wirkung auf die Ampel_: Die Ampel stünde sonst dauerhaft auf Gelb und verdeckte echte Störungen. (2026-12-29)
- _Kein Sammel-Abhaken_: Jeder Fall soll einzeln angesehen werden. (2026-12-29)
- _Häkchen nur in der Datenbank_: Sie sind Arbeitsstand des Admins, keine Aussage über das Dokument, und gehören nicht in die Quell-Markdown. (2026-12-29)
