# PROJ-166: Beträge natürlich vorlesen — Design

**Spec:** `spec.md` (Vertrag, unverändert). Kein neuer Container, keine neue Abhängigkeit, keine neue Umgebungsvariable.

## Überblick

Die Umstellung ist eine reine Textfunktion `_speak_money()` in `speech_text.py` (Speech-Gateway). Sie läuft in `prepare_speech()` auf dem fertigen Satz, nach Markdown-/Emoji-Bereinigung und **vor** der Ersetzungstabelle aus PROJ-159. Beide Sprachpfade (WebApp, Voice PE) nutzen dieselbe Pipeline (AK-22); Anzeige, Verlauf und gespeicherte Nachrichten werden nicht berührt (AK-21). Token-Grenzen sind egal, weil auf dem fertigen Satz gearbeitet wird (AK-19).

## Was als Betrag gilt

Eine Zahl mit **ein oder zwei Nachkommastellen** (Komma oder Punkt), direkt (mit optionalem Leerzeichen, auch geschützt/schmal) vor oder nach `€`, `$`, `EUR`, `Euro(s)`, `Dollar(s)`. Der Ganzzahlteil darf Tausendergruppen (`.` oder `,` + 3 Ziffern) haben und bleibt unverändert, ebenso das Vorzeichen.

| Eingabe | Ausgabe (de / en) |
|---|---|
| 183,20 € | 183 Euro 20 / 183 euros 20 |
| 183,00 € · 1,00 € | 183 Euro · 1 Euro (en: „1 euro“ Einzahl) |
| 183,05 € | 183 Euro 5 |
| 0,50 € · 0,05 € | 50 Cent · 5 Cent (en: „50 cents“, „1 cent“) |
| 3,5 € | 3 Euro 50 (eine Stelle = Zehntel) |

Nicht erfasst (bleiben wie in PROJ-159): mehr als zwei Nachkommastellen, ganze Beträge, Zahlen ohne Währung, Einheitenwort zwischen Zahl und Währung („1,20 Mio. €“), Kennungen (Wortgrenze links: Buchstabe, Ziffer, `_`, `.`, `,`), andere Sprachen. Deutsch und Englisch parsen gleich (Komma oder Punkt), deshalb wird „12,50 €“ auch auf Englisch zu „12 euros 50“ (AK-14).

## Entscheidung EC-4 (Preis pro Einheit)

„0,32 €/kWh“ und „2,49 €/kg“ werden **nicht** umgestellt (Lookahead `(?!/)`): ein „32 Cent pro Kilowattstunde“ würde die Einheit nur mit zusätzlichem Parsing sauber erhalten und liegt nicht im Umfang. Es bleibt das Verhalten aus PROJ-159 („0,32 Euro/Kilowattstunden“, „Komma“ bleibt).

## Debug-Log (AK-24)

`pipeline.py` loggt bereits „TTS sentence cleaned … vorher -> nachher“ auf Debug-Ebene, sobald sich der Satz ändert; das deckt die Umstellung mit ab. Zusätzlich loggt `_speak_money` eine Debug-Zeile. Auf Info-Ebene steht kein Antworttext.

## Abweichung zu PROJ-159-Tests (AK-23)

Drei bestehende Testfälle erwarteten „123,45 Euro“ für „123,45 €“ / „123,45€“ / „**123,45 EUR**“. Das widerspricht AK-1 direkt (Betrag mit Cent) und wurde auf „123 Euro 45“ angepasst. Alle anderen PROJ-159-Tests bleiben unverändert (ganze Beträge, andere Symbole).

## Tests

`tests/test_speech_text.py` (Abschnitt PROJ-166): parametrisierte Fälle für AK-1–AK-20 und EC-2/3/4/6/7.

## Deployment

**Datum:** 2026-12-21 (PR #94). `sync-compose`, `alice-speech-gateway` neu gebaut. Kein Schema-Update, keine neue Umgebungsvariable, keine n8n-Workflows, kein Frontend; das Gateway liegt nicht hinter nginx. Container gesund, Logs ohne Fehler.

**Prüfung im laufenden Container** (`prepare_speech` direkt aufgerufen):
- DE: „183,20 €“ → „183 Euro 20“, „3,5 Euro“ → „3 Euro 50“, „0,50 €“ → „50 Cent“, „1.234,56 €“ → „1.234 Euro 56“
- EN: „$12.50“ → „12 dollars 50“, „$1.00“ → „1 dollar“

**Live-Tests (Voice PE):**
- AK-25: ✅ Betrag mit Cent wird als „… Euro …“ ohne „Komma“ gesprochen.
- AK-26: ✅ Betrag unter einem Euro als „… Cent“, Betrag ohne Cent ohne „null“.
- AK-27: ✅ Englisch „$12.50“ als „twelve dollars fifty“.
