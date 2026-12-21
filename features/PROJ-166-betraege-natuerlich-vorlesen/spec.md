# PROJ-166: Beträge natürlich vorlesen

**Erstellt:** 2026-12-21
**Phase:** 4.4

<!-- Der Status steht nur in features/INDEX.md. Diese Datei schreibt nur der Mensch (/write-spec, /refine). -->

Befund aus dem Live-Test von PROJ-159 (AK-32, 2026-12-21): Die Sprachausgabe liest „183,20 €“ als „hundertdreiundachtzig Komma zwanzig Euro“. Üblich ist „hundertdreiundachtzig Euro zwanzig“. PROJ-159 ersetzt „€“ durch „Euro“ und lässt die Zahl unverändert; das Dezimalkomma liest die Sprachausgabe (Phonon) als „Komma“.

Dieses Feature stellt Geldbeträge mit Cent-Anteil in der Aufbereitung vor der Sprachausgabe in die übliche Sprechform um („183,20 €“ → „183 Euro 20“). Die Zahlen bleiben Ziffern, ausgesprochen werden sie weiter von Phonon. Es betrifft nur die Sprachausgabe (WebApp-Sprachmodus und Voice PE); die Textanzeige bleibt unverändert.

## Abhängigkeiten
- Benötigt: PROJ-159 (Sprachausgabe sauber vorlesen): Aufbereitung und Ersetzungstabelle vor der Sprachausgabe
- Benötigt: PROJ-144 (Sprachausgabe je Sprache): Sprache der Antwort

## User Stories
- Als Haushaltsmitglied möchte ich, dass Alice Geldbeträge so vorliest, wie man sie spricht („183 Euro 20“), statt „183 Komma 20 Euro“.
- Als Haushaltsmitglied möchte ich, dass Beträge ohne Cent-Anteil und große Beträge mit Tausenderpunkt weiter wie bisher klingen.

## Außerhalb des Umfangs
- Zahlen selbst in Wörter umwandeln („hundertdreiundachtzig“). Das bleibt Phonon überlassen (Entscheidung PROJ-159).
- Andere Dezimalzahlen als Geldbeträge („3,5 km“, „21,5 °C“, „0,3125 €/kWh“): weiter mit „Komma“.
- Weitere Währungen als Euro und Dollar und weitere Sprachen als Deutsch und Englisch.
- Beträge mit Einheitenwort zwischen Zahl und Währung („1,20 Mio. €“, „2,5 Millionen Euro“).
- Änderungen an der Textanzeige, am Verlauf und an gespeicherten Nachrichten.
- Änderungen an `alice-agent` (wie das LLM Beträge schreibt) oder am Modell von `alice-tts`.
- Umrechnung zwischen Währungen.

## Akzeptanzkriterien

### Deutsch: Euro
- [ ] AK-1: Angenommen eine Antwort auf Deutsch mit „183,20 €“, wenn der Satz an die Sprachausgabe geht, dann lautet der Text „183 Euro 20“.
- [ ] AK-2: Angenommen die Schreibweisen „183,20 €“, „183,20€“, „€ 183,20“, „183,20 EUR“ und „183,20 Euro“, wenn sie verarbeitet werden, dann ergeben alle „183 Euro 20“.
- [ ] AK-3: Angenommen ein Betrag ohne Cent („183,00 €“, „1,00 €“), wenn er verarbeitet wird, dann entfällt der Cent-Anteil („183 Euro“, „1 Euro“).
- [ ] AK-4: Angenommen ein Betrag mit einstelliger Cent-Zahl („183,05 €“), wenn er verarbeitet wird, dann lautet er „183 Euro 5“ (ohne führende Null).
- [ ] AK-5: Angenommen ein Betrag unter einem Euro („0,50 €“, „0,05 €“), wenn er verarbeitet wird, dann lautet er „50 Cent“ bzw. „5 Cent“; „0,00 €“ lautet „0 Euro“.
- [ ] AK-6: Angenommen ein Betrag mit nur einer Nachkommastelle („3,5 €“, „3,5 Euro“, „0,5 €“, „3,0 €“), wenn er verarbeitet wird, dann wird er wie die zweistellige Form gelesen („3 Euro 50“, „50 Cent“, „3 Euro“), also gleich wie „3,50 €“, „0,50 €“, „3,00 €“.
- [ ] AK-7: Angenommen ein Betrag mit Tausenderpunkten („1.234,56 €“), wenn er verarbeitet wird, dann lautet er „1.234 Euro 56“ (Tausenderpunkte bleiben an der Zahl wie bisher).
- [ ] AK-8: Angenommen ein negativer Betrag („-5,50 €“, „−5,50 €“), wenn er verarbeitet wird, dann bleibt das Vorzeichen an der Zahl („-5 Euro 50“).
- [ ] AK-9: Angenommen ein Betrag mit Dezimalpunkt statt Komma („183.20 €“, „3.5 €“), wenn ein oder zwei Ziffern auf den Punkt folgen, dann wird er wie „183,20 €“ bzw. „3,5 €“ behandelt. Drei Ziffern nach dem Punkt („1.234 €“) sind ein Tausenderpunkt und werden nicht als Cent gelesen.
- [ ] AK-10: Angenommen „183,20 €.“ am Satzende oder „(183,20 €)“ in Klammern, wenn sie verarbeitet werden, dann wird der Betrag umgestellt und das Satzzeichen bleibt.

### Deutsch: Dollar
- [ ] AK-11: Angenommen eine Antwort auf Deutsch mit „12,50 $“, „$12,50“ oder „12,50 Dollar“, wenn der Satz an die Sprachausgabe geht, dann lautet der Text „12 Dollar 50“. Ohne Cent („12,00 $“) lautet er „12 Dollar“, unter einem Dollar („0,50 $“) „50 Cent“.

### Englisch
- [ ] AK-12: Angenommen eine Antwort auf Englisch mit „$12.50“, wenn der Satz an die Sprachausgabe geht, dann lautet der Text „12 dollars 50“. „€12.50“, „12.50 EUR“ und „12.50 euros“ ergeben „12 euros 50“.
- [ ] AK-13: Angenommen englische Beträge mit Sonderfall, wenn sie verarbeitet werden, dann gilt: „$12.00“ → „12 dollars“, „$1.50“ → „1 dollar 50“ (Einzahl bei genau 1), „$0.50“ → „50 cents“, „$0.01“ → „1 cent“, „$1,234.56“ → „1,234 dollars 56“, „$3.5“ → „3 dollars 50“ (eine Nachkommastelle wie AK-6).
- [ ] AK-14: Angenommen eine Antwort auf Englisch mit „12,50 €“ (Komma als Dezimalzeichen), wenn sie verarbeitet wird, dann wird der Betrag wie „€12.50“ behandelt („12 euros 50“).

### Abgrenzung
- [ ] AK-15: Angenommen Zahlen mit anderer Genauigkeit oder ohne Währung („0,3125 €/kWh“ mit mehr als zwei Nachkommastellen, „3,5 km“, „12,50 Uhr“, „1,20 Mio. €“), wenn sie verarbeitet werden, dann bleibt die Zahl unverändert (bisheriges Verhalten aus PROJ-159, „Komma“).
- [ ] AK-16: Angenommen ein ganzer Betrag ohne Dezimalteil („183 €“, „15 Euro“), wenn er verarbeitet wird, dann bleibt er wie in PROJ-159 („183 Euro“, „15 Euro“).
- [ ] AK-17: Angenommen eine Antwort in einer anderen Sprache als Deutsch oder Englisch, wenn sie verarbeitet wird, dann wird kein Betrag umgestellt (wie die Ersetzungstabelle in PROJ-159, AK-25).
- [ ] AK-18: Angenommen mehrere Beträge in einem Satz („Die Rechnung kostet 183,20 € statt 200,00 €“), wenn er verarbeitet wird, dann wird jeder Betrag einzeln umgestellt („183 Euro 20 statt 200 Euro“).
- [ ] AK-19: Angenommen ein Betrag, der über Token-Grenzen verteilt ankommt („183,2“ + „0 €“), wenn der Satz zusammengesetzt ist, dann wird er wie in AK-1 umgestellt (die Umstellung läuft auf dem fertigen Satz).
- [ ] AK-20: Angenommen eine Zahl, die Teil einer Kennung ist („Rechnung_183,20€.pdf“, „IBAN DE12 …“), wenn sie verarbeitet wird, dann wird nur umgestellt, wo Zahl und Währung für sich stehen (Wortgrenze wie PROJ-159, AK-24).

### Nur die Sprachausgabe
- [ ] AK-21: Angenommen eine Antwort mit „183,20 €“, wenn sie in der WebApp angezeigt wird, dann bleiben angezeigter Text, Verlauf und gespeicherte Nachricht unverändert („183,20 €“).
- [ ] AK-22: Angenommen der Sprachpfad der WebApp und der von Voice PE, wenn dieselbe Antwort gesprochen wird, dann verhalten sich beide gleich (eine gemeinsame Aufbereitung aus PROJ-159).
- [ ] AK-23: Angenommen die bestehenden Tests und Kriterien aus PROJ-159, wenn die Umstellung aktiv ist, dann bleiben sie unverändert grün (die Ersetzung „€“ → „Euro“ für ganze Beträge und andere Symbole ändert sich nicht).

### Nachvollziehbarkeit
- [ ] AK-24: Angenommen ein Betrag wurde umgestellt, wenn der Satz an der Reihe ist, dann zeigt das Debug-Log des Speech-Gateways die Zeile „vorher → nachher“ wie in PROJ-159 (AK-30). Auf Info-Ebene steht kein Antworttext.

### Live-Test nach Deploy
- [ ] AK-25 (Live-Test nach Deploy): Angenommen Voice PE, wenn Alice einen Betrag mit Cent nennt („183,20 €“), dann hört man „hundertdreiundachtzig Euro zwanzig“.
- [ ] AK-26 (Live-Test nach Deploy): Angenommen Voice PE, wenn Alice einen Betrag unter einem Euro und einen Betrag ohne Cent nennt, dann hört man „fünfzig Cent“ bzw. „zwanzig Euro“, ohne „Komma“ und ohne „null“.
- [ ] AK-27 (Live-Test nach Deploy): Angenommen Voice PE oder WebApp-Sprachmodus mit englischer Antwort, wenn Alice „$12.50“ nennt, dann hört man „twelve dollars fifty“.

## Edge Cases
- EC-1: Ein Betrag am Satzende mit Punkt („Das macht 183,20 €.“): Die Satztrennung aus PROJ-159 trennt erst hinter dem Betrag, Betrag und Punkt bleiben im selben Satz.
- EC-2: Betrag mit geschütztem Leerzeichen oder schmalem Leerzeichen vor dem Symbol („183,20 €“ mit U+00A0 / U+202F): wird wie ein normales Leerzeichen behandelt.
- EC-3: Betrag mit Bruttoangabe oder Zusatz („183,20 € brutto“, „183,20 € pro Monat“): nur der Betrag wird umgestellt, der Zusatz bleibt.
- EC-4: Preis pro Einheit („0,32 €/kWh“, „2,49 €/kg“): zwei Nachkommastellen mit Währungssymbol, aber direkt gefolgt von „/Einheit“. Die Factory legt fest, ob das als Betrag („32 Cent pro Kilowattstunde“) oder unverändert behandelt wird, und dokumentiert es in `design.md`; die Umstellung darf die Einheit nicht verstümmeln.
- EC-5: Die Antwortsprache wechselt zwischen den Runden: gilt je Runde nach der Sprache dieser Antwort (PROJ-159, EC-6).
- EC-6: Sehr große Beträge („1.234.567,89 €“): wie AK-7, Tausenderpunkte bleiben.
- EC-7: Zahl mit ein oder zwei Nachkommastellen ohne Währung in der Nähe („Der Zähler steht auf 183,20“): unverändert (AK-15).

## Technische Anforderungen
- Kein neuer Container, keine neue Abhängigkeit. Die Umstellung gehört zur Aufbereitung im Speech-Gateway aus PROJ-159 und ist eine reine Textfunktion (ohne Netzwerk und ohne `alice-tts` testbar).
- Laufzeit pro Satz vernachlässigbar (< 5 ms), der erste Satz startet nicht später als heute.
- Keine neue Umgebungsvariable.

## Offene Fragen
- Keine.

## Product Decisions
- **Form „183 Euro 20“ als Ziffern**: Phonon spricht Zahlen weiterhin selbst; wir geben nur die Reihenfolge vor und entfernen „Komma“ (2026-12-21).
- **Umfang Euro (de, en) und Dollar (de, en)**; andere Währungen und Sprachen bleiben unverändert (2026-12-21).
- **Sonderfälle natürlich**: „,00“ entfällt, „,05“ → „5“, unter einem Euro nur „Cent“ (2026-12-21).
- **Alle Schreibweisen erfasst, auch das Wort „Euro“**: das LLM schreibt Beträge häufig mit Wort statt Symbol (2026-12-21).
- **Ein oder zwei Nachkommastellen mit direkt folgender Währung gelten als Betrag**: „3,5 €“ ist derselbe Betrag wie „3,50 €“ und wird gleich gesprochen. Mehr als zwei Stellen („0,3125 €/kWh“) und Zahlen ohne Währung bleiben unverändert (2026-12-21, auf Hinweis des Nutzers erweitert).
- **Anzeige bleibt unverändert**, nur die Sprachausgabe wird umgestellt (Entscheidung PROJ-159, 2026-12-21).
