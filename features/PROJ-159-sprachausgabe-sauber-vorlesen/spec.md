# PROJ-159: Sprachausgabe sauber vorlesen

**Erstellt:** 2026-12-21
**Phase:** 4.4

<!-- Der Status steht nur in features/INDEX.md. Diese Datei schreibt nur der Mensch (/write-spec, /refine). -->

Befunde aus PROJ-154 (AK-24) und dem Live-Test von PROJ-157/165 (2026-12-20):
- Die Satztrennung vor der Sprachausgabe trennt an jedem `.`, `!`, `?` und Zeilenumbruch. Ein Datum wie „15.01.2015“ oder „Mahnung vom 15.“ wird in „15.“, „01.“, „2015.“ zerlegt und mit Pausen gesprochen. „z. B.“ wurde in „z.“ und „B.“ zerlegt.
- Markdown aus der Antwort (z. B. `**123,45 EUR**`) geht unverändert an die Sprachausgabe.
- Ein Satz nur aus einem Emoji („😊“) ging an `alice-tts`, das den leeren Text ablehnte („nothing to synthesize“). Das Speech-Gateway beendete daraufhin die ganze Sitzung mit „TTS unavailable“.
- Symbole und Abkürzungen (€, km/h, Dr., z. B.) werden nicht verlässlich als Wort gesprochen. Ob die Normalisierung des TTS-Modells sie abdeckt, ist nicht belegt.

Dieses Feature sorgt dafür, dass an die Sprachausgabe nur sprechbarer, sauber getrennter und ausgeschriebener Text geht. Es betrifft nur die Sprachausgabe (WebApp-Sprachmodus und Voice PE). Die Textanzeige in der WebApp bleibt unverändert.

## Abhängigkeiten
- Benötigt: PROJ-144 (Sprachausgabe je Sprache): Sprache der Antwort steuert die Stimme
- Verwandt: PROJ-154 (Befund AK-24), PROJ-157/165 (Live-Test-Befunde)
- Verwandt: PROJ-103 (Sprecher-Erkennung): keine technische Abhängigkeit

## User Stories
- Als Haushaltsmitglied möchte ich, dass Alice Daten, Ordnungszahlen und Beträge am Stück und flüssig vorliest („15.01.2015“, „3. Mahnung“, „123,45 Euro“) statt in einzelnen Häppchen mit Pausen.
- Als Haushaltsmitglied möchte ich, dass Alice Formatierungszeichen und Emojis nicht vorliest und nicht darüber stolpert.
- Als Haushaltsmitglied möchte ich, dass „z. B.“, „Dr.“, „€“ oder „km/h“ als gesprochene Wörter ankommen.
- Als Haushaltsmitglied möchte ich, dass eine Antwort mit einem Emoji nicht die ganze Sprachsitzung beendet.

## Außerhalb des Umfangs
- Zahlen, Datums- und Uhrzeitformate selbst in Wörter umwandeln. Das bleibt der Normalisierung des TTS-Modells überlassen (Entscheidung 2026-12-21).
- Weitere Sprachen als Deutsch und Englisch. Andere Antwortsprachen bekommen Satztrennung und Bereinigung, aber keine Ersetzungstabelle.
- Eine NLP-Bibliothek zur Satzerkennung.
- Änderungen an der Textanzeige in der WebApp, an Chat-Verlauf oder gespeicherten Nachrichten.
- Änderungen an `alice-agent` (was das LLM schreibt) oder am Modell von `alice-tts`.
- Fehlerbehandlung bei echten TTS-Ausfällen (`alice-tts` nicht erreichbar). Sie bleibt wie heute.
- Ein Befehl „lies mir das vor, aber mit URLs“ oder ähnliche Einstellungen.

## Akzeptanzkriterien

### Satzende nur an echten Satzenden
- [ ] AK-1: Angenommen eine Antwort mit „Die Mahnung vom 15.01.2015 war offen.“, wenn sie als Token-Strom ankommt (beliebig zerstückelt, auch mitten in der Zahl), dann geht sie als ein Satz an die Sprachausgabe.
- [ ] AK-2: Angenommen „Die 3. Mahnung kam am 1. März.“, wenn sie verarbeitet wird, dann ist der Punkt nach einer Ziffer vor einem Wort kein Satzende, es gibt einen Satz.
- [ ] AK-3: Angenommen Dezimal- und Tausenderpunkte („1.234,56 Euro“, „3.5 km“, „v2.1“), wenn sie verarbeitet werden, dann trennen sie nicht.
- [ ] AK-4: Angenommen „Das waren 15 Euro. Danach kam die Miete.“, wenn sie verarbeitet wird, dann sind es zwei Sätze (Zahl ohne Punkt gefolgt von Satzende bleibt Satzende).
- [ ] AK-5: Angenommen ein Satz endet mit einer Zahl („Das macht 2015. Dann geht es weiter.“), wenn nach dem Punkt ein Großbuchstabe folgt und die Zahl nicht Teil eines Datums (Zahl.Zahl.Zahl) ist, dann ist der Punkt ein Satzende. Ein abschließender Punkt nach einem vollständigen Datum („am 15.01.2015. Danach …“) ist ebenfalls ein Satzende. Ordnungszahlen vor einem Wort („3. Mahnung“, „1. März“) trennen nicht (AK-2).
- [ ] AK-6: Angenommen die Abkürzungen z. B., d. h., u. a., usw., etc., ca., bzw., ggf., inkl., Nr., Dr., Prof., Hr., Fr., Str., sowie englisch e.g., i.e., etc., Mr., Mrs., Dr., Ms. (mit und ohne Leerzeichen zwischen den Teilen, Groß-/Kleinschreibung egal), wenn sie mitten im Satz stehen, dann trennt ihr Punkt nicht.
- [ ] AK-7: Angenommen „Das stimmt, usw. Dann weiter.“, wenn eine Abkürzung, die auch am Satzende stehen kann (usw., etc., u. a., bzw. nicht), direkt vor einem Großbuchstaben steht, dann ist der Punkt ein Satzende. Abkürzungen, die nur mitten im Satz vorkommen (z. B., d. h., ca., Dr., Nr., Prof.), trennen nie. Die Factory legt die Zuordnung fest und dokumentiert sie in `design.md`.
- [ ] AK-8: Angenommen eine Zeichenfolge ohne Satzende wird länger als ein Limit (Standard: 400 Zeichen), wenn weitere Tokens kommen, dann wird am nächsten Wortende getrennt, damit die erste Sprachausgabe nicht unbegrenzt wartet. Das Limit ist per Umgebungsvariable einstellbar.
- [ ] AK-9: Angenommen `!`, `?` und Zeilenumbruch, wenn sie vorkommen, dann trennen sie wie heute. Jeder Aufzählungspunkt auf eigener Zeile ist damit ein eigener Satz mit Pause.
- [ ] AK-10: Angenommen ein Antwortende ohne Satzzeichen, wenn der Strom endet, dann wird der Rest wie heute gesprochen.

### Markdown nicht vorlesen
- [ ] AK-11: Angenommen `**123,45 EUR**`, `*kursiv*`, `__fett__`, `` `code` ``, wenn der Satz an die Sprachausgabe geht, dann fehlen die Markierungszeichen und der Text bleibt („123,45 Euro“).
- [ ] AK-12: Angenommen Überschriften (`# …`), Aufzählungen (`- `, `* `, `1. `) und Zitate (`> `), wenn sie vorkommen, dann fehlen die Zeilenanfangs-Zeichen, der Text bleibt, jeder Punkt ist ein eigener Satz.
- [ ] AK-13: Angenommen ein Link `[Rechnung](https://beispiel.invalid/x)`, wenn er verarbeitet wird, dann wird nur „Rechnung“ gesprochen. Eine nackte URL und ein Codeblock (``` … ```) werden nicht gesprochen.
- [ ] AK-14: Angenommen eine Markdown-Tabelle, wenn sie verarbeitet wird, dann fehlen `|` und Trennzeilen (`---`), der Zellentext wird gesprochen, jede Zeile als eigener Satz.
- [ ] AK-15: Angenommen Markdown-Zeichen, die über Token-Grenzen verteilt ankommen (z. B. `**` in einem Token, der Text im nächsten), wenn der Satz zusammengesetzt ist, dann wird das Ergebnis wie in AK-11 bereinigt.
- [ ] AK-16: Angenommen Zeichen mit anderer Bedeutung im normalen Satz (ein einzelnes `*` als Fußnote, `3 * 4`, `_` in einem Dateinamen wie `rechnung_2024.pdf`), wenn sie verarbeitet werden, dann bleibt der Text lesbar und wird nicht verstümmelt.

### Emojis und nicht sprechbare Zeichen
- [ ] AK-17: Angenommen Emojis, Piktogramme und Steuerzeichen im Satz („Gern geschehen 😊“), wenn der Satz an die Sprachausgabe geht, dann sind sie entfernt („Gern geschehen“).
- [ ] AK-18: Angenommen ein Satz, der nach der Bereinigung keinen sprechbaren Text mehr enthält (nur Emoji, nur Satzzeichen, nur Markdown), wenn er an der Reihe ist, dann wird er übersprungen: kein Aufruf an `alice-tts`, kein Fehler, die Sitzung läuft weiter und der nächste Satz wird gesprochen.
- [ ] AK-19: Angenommen eine ganze Antwort besteht nur aus nicht sprechbarem Text („😊“), wenn die Runde endet, dann bleibt die Sitzung bestehen. Es wird nichts gesprochen und es gibt keinen „TTS unavailable“-Abbruch. Die bestehende Ansage „KI fehlgeschlagen“ wird für diesen Fall nicht gesprochen.
- [ ] AK-20: Angenommen ein echter TTS-Fehler bei einem sprechbaren Satz (`alice-tts` nicht erreichbar oder Fehler), wenn er auftritt, dann ist das Verhalten unverändert zu heute.

### Symbole und Abkürzungen als Wörter
- [ ] AK-21: Angenommen eine Antwort auf Deutsch, wenn der Satz an die Sprachausgabe geht, dann werden aus einer festen Tabelle ersetzt: € → „Euro“, EUR → „Euro“, $ → „Dollar“, % → „Prozent“, °C → „Grad Celsius“, km/h → „Kilometer pro Stunde“, km → „Kilometer“, kg → „Kilogramm“, m² → „Quadratmeter“, kWh → „Kilowattstunden“, z. B. → „zum Beispiel“, d. h. → „das heißt“, u. a. → „unter anderem“, usw. → „und so weiter“, ca. → „circa“, bzw. → „beziehungsweise“, ggf. → „gegebenenfalls“, Nr. → „Nummer“, Dr. → „Doktor“, Prof. → „Professor“.
- [ ] AK-22: Angenommen eine Antwort auf Englisch, wenn der Satz an die Sprachausgabe geht, dann werden die englischen Entsprechungen ersetzt: € → „euros“, $ → „dollars“, % → „percent“, e.g. → „for example“, i.e. → „that is“, etc. → „et cetera“, Mr. → „Mister“, Dr. → „Doctor“, km/h → „kilometers per hour“, kWh → „kilowatt hours“.
- [ ] AK-23: Angenommen ein Betrag oder ein Wert mit Symbol („123,45 €“, „123,45€“, „€ 5“, „5 %“, „21°C“, „50 km/h“), wenn er ersetzt wird, dann steht das Wort nach der Zahl („123,45 Euro“, „5 Euro“, „5 Prozent“, „21 Grad Celsius“, „50 Kilometer pro Stunde“), und die Zahl bleibt unverändert.
- [ ] AK-24: Angenommen ein Text, der das Symbol nur als Teil eines Wortes oder einer Kennung enthält („Km-Stand“, „km_h“, `%d` im Code), wenn er verarbeitet wird, dann wird nur ersetzt, wo das Symbol oder die Abkürzung für sich steht (Wortgrenze).
- [ ] AK-25: Angenommen eine Antwort in einer anderen Sprache als Deutsch oder Englisch, wenn sie verarbeitet wird, dann gelten Satztrennung, Markdown- und Emoji-Bereinigung, aber keine Ersetzungstabelle.
- [ ] AK-26: Angenommen die feste Ansage (Warte-, Fehler- und Begrüßungstexte aus der Konfiguration), wenn sie gesprochen wird, dann ändert sich nichts an ihrem Wortlaut durch die Normalisierung (die Texte enthalten keine Symbole).
- [ ] AK-27: Angenommen Phonon (`alice-tts`) normalisiert ein Symbol oder eine Abkürzung schon richtig, wenn die Factory das prüft, dann wird es trotzdem in der Tabelle belassen. Doppelte Ersetzung ist ausgeschlossen: der ersetzte Text („Euro“) enthält kein Symbol mehr. Die Factory dokumentiert in `design.md`, was Phonon allein kann.

### Nur die Sprachausgabe
- [ ] AK-28: Angenommen eine Antwort mit Markdown, Emojis und Symbolen, wenn sie in der WebApp angezeigt wird, dann bleibt der angezeigte Text, der Verlauf und die gespeicherte Nachricht unverändert (Markdown, Emojis, „€“ usw.).
- [ ] AK-29: Angenommen der Sprachpfad der WebApp und der Sprachpfad von Voice PE, wenn dieselbe Antwort gesprochen wird, dann verhalten sich beide gleich (eine gemeinsame Aufbereitung).

### Nachvollziehbarkeit
- [ ] AK-30: Angenommen ein Satz wurde bereinigt oder übersprungen, wenn er an der Reihe ist, dann steht im Log des Speech-Gateways auf Debug-Ebene der gesprochene Text. Übersprungene Sätze werden mit Grund („kein sprechbarer Text“) protokolliert, ohne den Inhalt der Antwort auf Info-Ebene.

### Live-Tests nach Deploy
- [ ] AK-31 (Live-Test nach Deploy): Angenommen Voice PE, wenn Alice eine Frage mit einem Datum und einer Ordnungszahl beantwortet („Wann kam die 3. Mahnung?“), dann wird das Datum am Stück und ohne Pausen mitten in Zahlen gesprochen.
- [ ] AK-32 (Live-Test nach Deploy): Angenommen Voice PE, wenn Alice einen Betrag mit „€“ nennt, dann hört man „Euro“ und keine Markdown-Zeichen.
- [ ] AK-33 (Live-Test nach Deploy): Angenommen Voice PE oder WebApp-Sprachmodus, wenn Alice mit einem Emoji antwortet (z. B. auf „Danke“), dann läuft die Sitzung weiter und die nächste Frage wird beantwortet.
- [ ] AK-34 (Live-Test nach Deploy): Angenommen ein Satz mit „z. B.“ und „Dr.“, wenn Alice ihn spricht, dann hört man „zum Beispiel“ und „Doktor“ ohne Pause mitten im Satz.

## Edge Cases
- EC-1: Ein Datum am echten Satzende („Das war am 15.01.2015. Danach …“): Zahl.Zahl.Zahl bleibt zusammen, der abschließende Punkt vor Leerzeichen und Großbuchstabe trennt (AK-5).
- EC-2: Eine Aufzählung „1. Miete 2. Strom 3. Versicherung“ in einer Zeile. Es gibt keine eindeutige Regel. Im Zweifel nicht trennen, bis das Limit aus AK-8 erreicht ist.
- EC-3: Eine Markdown-Formatierung bleibt am Antwortende offen (z. B. `**Summe` ohne schließendes `**`). Das Zeichen wird entfernt, der Text gesprochen.
- EC-4: Emoji mit Hautton-Modifikator, Flaggen und zusammengesetzte Emojis. Sie werden vollständig entfernt, keine Reste.
- EC-5: Umlaute, ß und Akzente bleiben unverändert erhalten.
- EC-6: Die Antwortsprache wechselt zwischen den Runden. Die Tabelle gilt je Runde nach der Sprache dieser Antwort (wie PROJ-144, EC-2 dort).
- EC-7: Barge-in (Unterbrechung) während die Aufbereitung läuft. Verhalten wie heute, kein Hängen und kein Rest im Puffer der nächsten Runde.
- EC-8: Ein sehr langer Satz ohne Satzzeichen (z. B. eine Aufzählung ohne Punkt) wird nach AK-8 getrennt.
- EC-9: Zahlen mit Punkt in Kennungen (IP-Adressen, Versionsnummern, Aktenzeichen „12.345.678“) trennen nicht (AK-3).

## Technische Anforderungen
- Kein neuer Container. Die Aufbereitung geschieht im Speech-Gateway, gemeinsam für WebApp-Sprachpfad und Voice PE (AK-29).
- Keine neue Python-Abhängigkeit für die Satzerkennung (nur Regeln und Listen).
- Satzende-Regeln und Ersetzungstabelle sind ohne Netzwerk und ohne `alice-tts` testbar (reine Textfunktionen).
- Neue Umgebungsvariable nur für das Satzlimit (AK-8), mit Eintrag in `.env.example`.
- Laufzeit der Aufbereitung pro Satz vernachlässigbar (< 5 ms), der erste Satz soll nicht später starten als heute.

## Offene Fragen
- Keine.

## Product Decisions
- **Satzende per Regeln und fester Abkürzungsliste** statt Bibliothek: vorhersagbar bei gestreamten Tokens, gut testbar, keine neue Abhängigkeit (2026-12-21).
- **Normalisierung als kleine feste Tabelle für Deutsch und Englisch**: deckt die Alltagsfälle ab, vermeidet Doppelkonvertierung mit Phonon, ist später erweiterbar. Zahlen, Datum und Uhrzeit bleiben Phonon überlassen (2026-12-21).
- **Markdown: Zeichen entfernen, Text behalten**; Links nur als Linktext, URLs und Codeblöcke nicht vorlesen; Tabellen als Zeilen (2026-12-21).
- **Sätze ohne sprechbaren Text werden übersprungen** statt die Sitzung zu beenden (Befund Live-Test 2026-12-20). Eine Antwort ganz ohne sprechbaren Text bleibt still, ohne Fehleransage (2026-12-21).
- **Nur die Sprachausgabe wird bereinigt**, Anzeige, Verlauf und gespeicherte Nachrichten bleiben unverändert (2026-12-21).
- **Bei mehrdeutigen Fällen nicht trennen, bis zum Zeichenlimit (AK-8)**: eine unnötige Pause im Satz stört mehr als ein später gesprochener erster Satz (2026-12-21).
