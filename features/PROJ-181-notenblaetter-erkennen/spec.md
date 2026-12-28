# PROJ-181: Notenblätter erkennen

**Erstellt:** 2026-12-28
**Phase:** 4.6

<!-- Der Status steht nur in features/INDEX.md. Diese Datei schreibt nur der Mensch (/write-spec, /refine). -->

## Abhängigkeiten
- Benötigt: PROJ-117 (Text-Extraktion) — Inhaltsteil, `extraction` mit OCR-Seiten, Lesbarkeitsprüfung („echte Wörter“)
- Benötigt: PROJ-118 (Klassifizierung) — Titel mit Präfix, `summary`, `fields.tags`, `manual`-Schutz
- Benötigt: PROJ-115 (Quellen-Register) — Arbeit übernehmen/zurückgeben, Quell-Markdown schreiben, Commits, Folgestufen
- Benötigt: PROJ-111 (LLM-Gateway, `features/old/`) — Vision-Modell mit Hintergrund-Priorität; Aufrufweise wie in PROJ-125
- Vor: PROJ-146 (Wiki-Nachbesserung)

## Überblick
OCR kann Notenlinien nicht lesen und liefert bei Noten Zeichensalat. Daraus entstehen falsche Titel und Unsinn in Suche und Wiki (PROJ-117, AK-64). Mit PROJ-181 sieht das lokale Vision-Modell die erste Seite infrage kommender Dokumente als Bild an. Erkennt es ein Notenblatt, kommen Titel und Angaben vom Bild statt aus dem OCR-Text. Ziel ist, ein Notenblatt über Titel oder Komponist/Interpret zu finden. Die Noten selbst werden nicht abgeschrieben.

## User Stories
- Als Haushaltsmitglied möchte ich ein Notenblatt über Titel, Komponist oder Interpret finden, damit ich es nicht im Ordner suchen muss.
- Als Haushaltsmitglied möchte ich mit „Welche Noten von Schubert haben wir?“ die passenden Blätter genannt bekommen.
- Als Haushaltsmitglied möchte ich, dass Notenblätter sprechende Titel tragen, damit ich sie in Alice wiedererkenne.
- Als Haushaltsmitglied möchte ich, dass Suche und Wiki keinen Zeichensalat aus Noten enthalten.
- Als Haushaltsmitglied möchte ich, dass kein Brief seinen Text verliert, weil er für ein Notenblatt gehalten wurde.
- Als Admin möchte ich vor der Änderung des Bestands eine Liste der erkannten Notenblätter prüfen und Fehler ausnehmen können.

## Fachliches Modell

### Welche Dokumente angesehen werden (Kandidaten)
- Quellen der Art `document`, von denen mindestens eine Seite oder ein eingebettetes Bild an die OCR ging, auch wenn die OCR keinen Text geliefert hat.
- Dazu PDFs aus Notensatzprogrammen: Ihre Textebene enthält Notensymbole, oder sie verwenden eine Notenschrift. Gewöhnliche Aufzählungszeichen aus Symbolschriften (z. B. Wingdings) machen ein Dokument nicht zum Kandidaten.
- Alle anderen Dokumente werden dem Vision-Modell nicht gezeigt.

### Entscheidung
- Das Modell sieht **nur die erste Seite**, bei Textdokumenten ohne Text das erste eingebettete Bild. Sie entscheidet für das ganze Dokument.
- Auch das Deckblatt einer Notenausgabe gilt als Notenblatt.
- Einzelne Notenzeilen oder Notensymbole als Schmuck oder Beispiel in einem Brief, Artikel oder Programmheft machen ein Dokument nicht zum Notenblatt.
- Antwortet das Modell nicht eindeutig, gilt das Dokument nicht als Notenblatt.
- Ist es kein Notenblatt, läuft das Dokument unverändert weiter wie bisher.

### Angaben
- Erfasst werden: Titel des Stücks bzw. Hefts, Komponist, Textdichter, Bearbeiter, Interpret, erste Liedzeile.
- Das Bild hat Vorrang. Das Modell bekommt den Dateinamen als Hinweis und darf damit undeutlich lesbare Namen richtig schreiben oder fehlende Angaben füllen.
- **Nichts aus dem Modellwissen:** Es zählt nur, was auf dem Blatt oder im Dateinamen steht. Nicht sicher Lesbares bleibt leer.
- Steht der Name auf dem Blatt in nicht lateinischer Schrift, steht er in Originalschrift und in lateinischer Umschrift im Inhalt, damit beides auffindbar ist. Dasselbe gilt für den Titel des Stücks.

### Titel, Schlagwörter, Zusammenfassung
- Titel: `Notenblatt <Titel> – <Komponist>`, z. B. „Notenblatt Im Abendrot – Franz Schubert“. Davor steht der Zeitstempel-Präfix aus PROJ-118.
- Ohne Komponist steht an seiner Stelle der Interpret, ohne beide lautet der Titel `Notenblatt <Titel>`.
- Ist kein Stücktitel lesbar: `Notenblatt <Dateiname ohne Endung>`.
- `type` ist `Document`. `fields.tags` enthält immer „Noten“, dazu die erkannten Namen.
- `summary` ist ein kurzer deutscher Text allein aus den erkannten Angaben. Absender, Empfänger und Datum bleiben leer.
- Felder in `manual` bleiben geschützt.

### Inhaltsteil
- Oben stehen die erkannten Angaben und der Dateiname des Originals, lesbar beschriftet. Leere Angaben entfallen.
- **OCR-Seiten:** Ihr Text entfällt, weil die Angaben ihn ersetzen. Ausnahme: Besteht der Text einer Seite überwiegend aus echten Wörtern in zusammenhängenden Sätzen (z. B. Vorwort, fälschlich erkannter Brief), bleibt er stehen. Das wird **je Seite** entschieden, ohne LLM.
- **Seiten mit Textebene:** Ihr Text bleibt immer stehen.
- Steht `content` in `manual`, bleibt der Inhaltsteil unverändert.
- Das Frontmatter vermerkt, dass das Dokument als Notenblatt erkannt wurde und mit welchem Modell.

### Bestand: Probelauf und Freigabe
- Neue und geänderte Dokumente werden ab dem Deploy vollständig verarbeitet.
- Der Bestand wird nach dem Deploy einmalig im **Probelauf** angesehen. Dabei ändert sich an Quell-Markdowns, Titeln und Folgestufen nichts.
- Ergebnis ist eine Liste der erkannten Notenblätter mit Quell-`id`, Dateiname, bisherigem Titel, neuem Titel, Angaben und dem Hinweis, wie viele Seiten ihren OCR-Text verlieren bzw. behalten. Dazu kommen die Zahl der geprüften, der offenen und der fehlgeschlagenen Dokumente.
- Der Admin kann einzelne Dokumente **ausnehmen**. Ausgenommene Dokumente gelten dauerhaft nicht als Notenblatt, auch bei Neuextraktion und Neuaufbau. Das Ausnehmen lässt sich zurücknehmen und geht auch bei Dokumenten, die bereits als Notenblatt umgeschrieben sind; diese werden dann normal neu extrahiert und klassifiziert.
- Erst nach der **Freigabe** durch den Admin werden die erkannten, nicht ausgenommenen Blätter umgeschrieben, mit den Ergebnissen des Probelaufs und ohne erneuten Aufruf des Modells.
- Liste, Ausnehmen und Freigabe laufen über eine interne Schnittstelle, ohne Oberfläche.

### Last und Fehler
- Aufrufe laufen über `alice-llm-gateway` mit Hintergrund-Priorität und ohne Thinking. Chat und Sprache haben Vorrang, neue Dokumente gehen vor dem Bestand.
- Gateway nicht erreichbar oder Zeitüberschreitung: Das Dokument wartet ohne Fehlversuch. Es wird nicht vorläufig aus dem Zeichensalat klassifiziert.
- Leere oder unbrauchbare Antwort: neuer Versuch mit Backoff nach PROJ-115. Nach dem letzten Versuch läuft das Dokument wie bisher weiter, und im Log steht eine Warnung.

## Außerhalb des Umfangs
- Abschreiben der Noten, Tonart, Takt, Besetzung, vollständiger Liedtext
- Einzelne Stücke in Liederheften und Sammelbänden auflisten; Noten, die erst nach einer anderen ersten Seite beginnen
- Eigener Dokumenttyp, eigene Datenbankfelder, Zählen und exaktes Filtern nach Komponist
- Oberfläche für Liste, Ausnehmen und Freigabe
- Als Bild abgelegte Noten (`jpg`, `png` usw.); sie beschreibt PROJ-125
- Komponisten oder Titel aus dem Internet oder aus Modellwissen ergänzen
- Handschriften, Pläne und andere schlecht lesbare Dokumente

## Akzeptanzkriterien

### Auswahl
- [ ] AK-1: Angenommen je ein Dokument mit `extraction.method` `ocr` und `mixed`, wenn es verarbeitet wird, dann geht genau ein Bild, das der ersten Seite, an das Vision-Modell (Mock prüft Zahl und Inhalt).
- [ ] AK-2: Angenommen ein PDF mit Textebene, die Notensymbole enthält oder eine Notenschrift verwendet, wenn es verarbeitet wird, dann wird die erste Seite dem Modell gezeigt.
- [ ] AK-3: Angenommen ein reines Text-PDF, ein Text-PDF mit Wingdings-Aufzählungszeichen und eine Office-Datei mit Text, wenn sie verarbeitet werden, dann wird das Vision-Modell nicht aufgerufen.
- [ ] AK-4: Angenommen ein gescanntes PDF, dessen OCR keinen Text liefert, wenn es verarbeitet wird, dann wird die erste Seite trotzdem dem Modell gezeigt.
- [ ] AK-5: Angenommen der Modell-Mock antwortet „kein Notenblatt“ oder nicht eindeutig, wenn das Dokument verarbeitet ist, dann sind Inhaltsteil, Titel, Typ und Felder dieselben wie ohne PROJ-181.

### Titel und Angaben
- [ ] AK-6: Angenommen der Mock liefert Titel „Im Abendrot“ und Komponist „Franz Schubert“, wenn das Dokument verarbeitet ist, dann ist `title` = Präfix + „Notenblatt Im Abendrot – Franz Schubert“, `type` = `Document`, `fields.tags` enthält „Noten“ und „Franz Schubert“, und Absender, Empfänger und Datum sind leer.
- [ ] AK-7: Angenommen der Mock liefert keinen Komponisten, aber einen Interpreten, dann steht dieser im Titel; fehlen beide, lautet der Titel nur „Notenblatt <Titel>“.
- [ ] AK-8: Angenommen der Mock liefert keinen Stücktitel und die Datei heißt `Scan_0012.pdf`, wenn das Dokument verarbeitet ist, dann lautet der Titel „Notenblatt Scan_0012“ mit Präfix.
- [ ] AK-9: Angenommen eine Anfrage an das Modell, wenn man sie am Mock prüft, dann enthält sie den Dateinamen, verbietet Ergänzungen aus eigenem Wissen, verlangt leere Werte für nicht sicher Lesbares und schließt Noten als Schmuck oder Beispiel aus.
- [ ] AK-10: Angenommen `title` oder `fields.tags` steht in `manual`, wenn das Dokument als Notenblatt verarbeitet wird, dann bleibt der Hand-Wert unverändert.
- [ ] AK-11: Angenommen der Mock liefert einen chinesischen Titel mit Umschrift, wenn das Dokument verarbeitet ist, dann stehen Originalschrift und Umschrift im Inhaltsteil.

### Inhaltsteil
- [ ] AK-12: Angenommen ein erkanntes Notenblatt mit unlesbarem OCR-Text, wenn es verarbeitet ist, dann enthält der Inhaltsteil die erkannten Angaben und den Dateinamen, aber nichts vom OCR-Text.
- [ ] AK-13: Angenommen ein erkanntes Notenblatt, dessen OCR-Seite 2 ein Vorwort in ganzen Sätzen und dessen Seite 3 Zeichensalat ist, wenn es verarbeitet ist, dann steht der Text von Seite 2 mit Seitenmarke im Inhaltsteil und der von Seite 3 nicht.
- [ ] AK-14: Angenommen ein gescannter deutscher bzw. chinesischer Brief, den der Mock fälschlich als Notenblatt meldet, wenn er verarbeitet ist, dann steht sein vollständiger Text weiterhin im Inhaltsteil.
- [ ] AK-15: Angenommen ein erkanntes Notensatz-PDF mit Textebene, wenn es verarbeitet ist, dann stehen die Angaben oben und der Text der Textebene vollständig darunter.
- [ ] AK-16: Angenommen `content` steht in `manual`, wenn das Dokument als Notenblatt verarbeitet wird, dann bleibt der Inhaltsteil unverändert.
- [ ] AK-17: Angenommen ein verarbeitetes Notenblatt, wenn das Original unverändert ist und die Verarbeitung mit gleicher Modellantwort erneut läuft, dann entsteht kein neuer Commit.
- [ ] AK-18: Angenommen ein umgeschriebenes Notenblatt, wenn die Folgestufen laufen, dann enthält der RAG-Index Titel, Komponist und Schlagwort „Noten“ und keinen Text des entfernten Zeichensalats.

### Bestand
- [ ] AK-19: Angenommen ein Bestand mit Kandidaten und anderen Dokumenten, wenn der Dienst nach dem Deploy läuft, dann werden alle Kandidaten einmal angesehen, und es entsteht kein Commit und keine Änderung an Titeln oder Stufen des Bestands.
- [ ] AK-20: Angenommen der Probelauf ist abgeschlossen, wenn der Admin die Liste abruft, dann enthält sie alle erkannten Notenblätter mit den oben genannten Angaben sowie die Zahl der geprüften, offenen und fehlgeschlagenen Dokumente.
- [ ] AK-21: Angenommen ein Dokument der Liste wurde ausgenommen, wenn der Admin freigibt, dann bleibt es unverändert, alle übrigen werden mit Sammel-Commits umgeschrieben, und das Modell wird dafür nicht erneut aufgerufen.
- [ ] AK-22: Angenommen ein ausgenommenes Dokument, wenn es neu extrahiert oder neu aufgebaut wird, dann gilt es weiterhin nicht als Notenblatt; wird die Ausnahme zurückgenommen, wird es wieder geprüft.
- [ ] AK-23: Angenommen ein bereits umgeschriebenes Dokument, wenn der Admin es ausnimmt, dann wird es normal neu extrahiert und klassifiziert, und sein OCR-Text steht wieder im Inhaltsteil.
- [ ] AK-24: Angenommen der Dienst startet während des Probelaufs oder nach dem Abschluss neu, dann setzt er den Probelauf fort bzw. wiederholt ihn nicht; ohne Freigabe wird auch nach einem Neustart nichts umgeschrieben.
- [ ] AK-25: Angenommen der Bestand ist nicht freigegeben, wenn ein neues Notenblatt eintrifft, dann wird es vor dem Bestand und vollständig verarbeitet.

### Betrieb
- [ ] AK-26: Angenommen ein Aufruf des Vision-Modells, wenn man ihn am Mock prüft, dann geht er über das LLM-Gateway mit Hintergrund-Priorität und `enable_thinking=false`.
- [ ] AK-27: Angenommen das Gateway ist nicht erreichbar, wenn ein neuer Kandidat eintrifft, dann wartet er ohne Fehlversuch, wird nicht klassifiziert und läuft nach Rückkehr des Gateways selbstständig weiter.
- [ ] AK-28: Angenommen das Modell liefert dauerhaft unbrauchbare Antworten, wenn die Versuche aufgebraucht sind, dann läuft das Dokument wie ohne PROJ-181 weiter, und im Log steht eine Warnung.
- [ ] AK-29: Angenommen die interne Schnittstelle, wenn man sie von außerhalb des Docker-Netzes aufrufen will, dann ist sie nicht erreichbar; es gibt keine nginx-Route.

### Live-Tests nach Deploy
- [ ] AK-30 (Live-Test nach Deploy): Angenommen der abgeschlossene Probelauf, wenn der Admin die Liste prüft, dann sind darin `d3wwpkkafyol` und `a3owa9nk4wbr` mit richtigem Titel, und falsch erkannte Briefe oder Formulare sind höchstens Einzelfälle, die ausgenommen werden können.
- [ ] AK-31 (Live-Test nach Deploy): Angenommen die Freigabe und die Folgestufen sind durchgelaufen, wenn ein Haushaltsmitglied im Chat nach einem Notenblatt über Titel und über Komponist fragt, dann nennt Alice das richtige Blatt.
- [ ] AK-32 (Live-Test nach Deploy): Angenommen ein neu eingescanntes Notenblatt, einmal aufrecht und einmal gedreht, wenn es verarbeitet ist, dann stimmt der Titel in beiden Fällen.

## Edge Cases
- EC-1: Erste Seite ist gedreht oder eine Doppelseite → das Modell bekommt sie, wie sie ist; bei zwei Stücken auf der Doppelseite zählt das erste.
- EC-2: Dateiname und Blatt widersprechen sich → das Blatt gewinnt, der Dateiname steht zusätzlich im Inhalt.
- EC-3: Ein Brief liegt als erste Seite vor den Noten → kein Notenblatt, Verhalten wie bisher.
- EC-4: Die erste Seite ist leer → kein Notenblatt, Verhalten wie bisher.
- EC-5: Liedblatt mit viel gut lesbarem Liedtext → der Text darf stehen bleiben, die Angaben stehen darüber.
- EC-6: Liedblatt nur mit Text und Akkorden, ohne Notenlinien → kein Notenblatt.
- EC-7: Titel länger als 80 Zeichen oder mit Sonderzeichen → Kürzung und Dateiname nach PROJ-118/PROJ-115.
- EC-8: Original wird zwischen Probelauf und Freigabe geändert → es wird als geändertes Dokument neu geprüft; das alte Ergebnis verfällt.
- EC-9: Original wird zwischen Probelauf und Freigabe gelöscht → es wird übergangen, kein Fehler.
- EC-10: Dasselbe Stück liegt mehrfach vor → gleiche Titel sind erlaubt, wie in PROJ-118.
- EC-11: Original auf dem NAS nicht erreichbar → Arbeit wartet ohne Fehlversuch, wie in PROJ-117.
- EC-12: Mehrere Fundorte mit verschiedenen Dateinamen → ein Name genügt als Hinweis und Ersatztitel; im Inhalt stehen alle verschiedenen Namen.

## Technische Anforderungen
- Testbar ohne GPU und NAS: Vision-Modell als OpenAI-kompatibler Mock, Testdateien als Originale, Wegwerf-Datenbanken, temporäres Git-Repo.
- Schreiben der Quell-Markdowns nur über PROJ-115; das Original wird nie verändert.
- Die Liste enthält private Dateinamen und Titel: Sie wird nicht ins Projekt-Repo geschrieben und nicht vollständig geloggt.
- Schwelle für „lesbarer Text“ und Zeitgrenze je Aufruf konfigurierbar; neue Variablen nur als Platzhalter in `.env.example`.
- Keine echten Pfade, Hostnamen oder personenbezogenen Daten im Code oder in Testdaten.

## Offene Fragen
- Keine

## Product Decisions
- Kandidaten sind alle Dokumente mit OCR-Seiten und Notensatz-PDFs, nicht nur schlecht lesbare: Noten mit viel Liedtext wirken lesbar und würden sonst durchrutschen; reine Textdokumente bleiben unberührt (2026-12-28)
- OCR-Text wird ersetzt, eine echte Textebene bleibt: Zeichensalat soll aus Suche und Wiki verschwinden, Titel und Stimmbezeichnungen in Notensatz-PDFs sind dagegen sauber lesbar (2026-12-28)
- Lesbarer OCR-Text bleibt trotz Erkennung stehen, je Seite geprüft: Ein fälschlich erkannter Brief darf seinen Text nicht verlieren (2026-12-28)
- Kein eigener Dokumenttyp, Schlagwort „Noten“ genügt: Das Ziel ist Finden über Titel und Komponist; ein eigener Typ müsste an über zehn Stellen ergänzt werden (2026-12-28)
- Die erste Seite entscheidet, Deckblätter zählen mit: Der Bestand besteht überwiegend aus einzelnen Stücken (2026-12-28)
- Bild vor Dateiname, nichts aus dem Modellwissen: Viele Lieder wurden mehrfach vertont, falsche Zuordnungen fallen kaum auf (2026-12-28)
- Bestand erst nach Probelauf und Freigabe durch den Admin: Ob normale Briefe fälschlich als Noten gelten, zeigt erst das echte Modell am echten Bestand (2026-12-28)
- Kandidaten warten bei einem Ausfall des Gateways: Die Klassifizierung braucht das LLM ohnehin, und so entstehen keine falschen Titel (2026-12-28)
