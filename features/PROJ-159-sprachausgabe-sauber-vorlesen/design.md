# PROJ-159: Sprachausgabe sauber vorlesen — Design

**Spec:** `spec.md` (Vertrag, unverändert). Kein neuer Container, keine neue Tabelle, keine neue Abhängigkeit.

## Überblick

Alles passiert im Speech-Gateway (`alice-speech-gateway`) in `VoicePipeline.run_turn`. Beide Sprachpfade (WebApp-Sprachmodus und
Voice PE) laufen durch diese eine Pipeline, deshalb gilt die Aufbereitung für beide gleich (AK-29). Zwei reine Textfunktionen
ohne Netzwerk:

1. **Satztrennung** (`sentence_accumulator.py`): Token-Strom → Sätze.
2. **Aufbereitung** (`speech_text.py`, `prepare_speech(satz, sprache)`): Markdown, Emojis, Ersetzungstabelle. Ergebnis `None`
   heißt „nichts Sprechbares“.

Angezeigter Text, Verlauf und gespeicherte Nachrichten kommen von `alice-agent` und werden nicht angefasst: die Aufbereitung
sitzt erst direkt vor dem Aufruf an `alice-tts` (AK-28). Feste Ansagen (Warte-, Fehler-, Begrüßungstexte) laufen daran vorbei
(AK-26).

## Satzende-Regeln

Ein `.`, `!` oder `?` ist nur ein Satzende, wenn danach (ggf. nach schließenden Zeichen wie `"` `)` `*` `_`) ein Leerzeichen,
Zeilenumbruch oder das Pufferende folgt. Damit trennen `3.5`, `1.234,56`, `v2.1`, `12.345.678`, `rechnung_2024.pdf` und URLs nie.
Ein Zeilenumbruch trennt immer (AK-9). `!` und `?` am Pufferende trennen sofort wie bisher.

Für den `.` vor Leerzeichen gilt, in dieser Reihenfolge:

| Fall | Entscheidung |
|---|---|
| Wort endet auf Ziffer, Zahl hat 1–2 Ziffern („3.“, „1.“) | Ordnungszahl, **kein** Satzende |
| sonstige Zahl („2015.“, Datum „15.01.2015.“) | Satzende, wenn danach ein Großbuchstabe folgt, sonst nicht |
| Abkürzung, die auch am Satzende stehen kann: **usw., etc., u. a.** | Satzende nur vor Großbuchstabe (AK-7) |
| Abkürzung, die nur mitten im Satz steht: **z. B., d. h., ca., bzw., ggf., inkl., Nr., Dr., Prof., Hr., Fr., Str., e.g., i.e., Mr., Mrs., Ms.** | nie ein Satzende |
| einzelner Buchstabe („S.“, Teil von „z. B.“) | kein Satzende |
| sonstiges Wort | Satzende |

Ein `.` am Pufferende ist **unentschieden** (die nächsten Zeichen könnten `pdf` oder ` B.` sein). Es wird erst beim nächsten
Token entschieden; endet der Strom, liefert `flush()` den Rest (AK-10). Folge: der letzte Satz einer Antwort wird nicht eine
Token-Länge früher losgeschickt als vorher; der erste Satz startet um höchstens einen Token später, weil erst das folgende Token
bestätigt, dass der Punkt wirklich trennt.

Bei Mehrdeutigkeit wird **nicht** getrennt (Product Decision). Das Zeichenlimit trennt dann am nächsten Wortende hinter dem
Limit (AK-8, `SPEECH_MAX_SENTENCE_CHARS`, Standard 400, in `.env.example`). EC-2 („1. Miete 2. Strom“ in einer Zeile) fällt
unter die Ordnungszahl-Regel und läuft bis zum Limit.

Codeblöcke (```` ``` ````) verwirft der Accumulator selbst, auch wenn sie über viele Tokens und Sätze gehen (offene Blöcke am
Antwortende ebenfalls). Danach steht der Text hinter dem Block wieder normal im Strom.

## Aufbereitung (`prepare_speech`)

Je Zeile, in dieser Reihenfolge: Zeilenanfänge (`#`, `-`/`*`/`+`, `1.`, `>`) und Tabellen-Trennzeilen, Bilder/Links → nur Text,
nackte URLs weg, Inline-Code, `**`/`__`/`*`/`_`/`~~` → Text bleibt. Einzelne `*` (Fußnote, `3 * 4`) und `_` in Namen bleiben
(Betonung nur, wenn das Zeichen direkt am Wort klebt). Übrig gebliebene `**`/Backticks (EC-3) werden entfernt. Tabellenzeilen:
`|` → Komma, jede Zeile ist wegen des Zeilenumbruchs ein eigener Satz. Mehrere Tokens werden vorher zum Satz zusammengesetzt
und erst dann bereinigt, daher kein Problem mit Markdown über Token-Grenzen (AK-15).

Danach Emojis (Piktogramme, Flaggen, Hautton, ZWJ, Variationsselektoren) und Steuer-/Format-Zeichen entfernen (EC-4); Umlaute
und Akzente bleiben (EC-5). Bleibt kein Buchstabe oder keine Ziffer, ist der Satz nicht sprechbar.

**Ersetzungstabelle** nur für `de` und `en` (Sprache der Antwort der Runde, EC-6; andere Sprachen: AK-25 ohne Tabelle). Die
Tabelle steht in `speech_text.py` und folgt AK-21/AK-22 (zusätzlich in beiden Sprachen: km, kg, m², °C, EUR). Regeln:
Wortgrenze mit Bindestrich und Unterstrich als Wortzeichen (`Km-Stand`, `km_h`, `%d` bleiben, AK-24); Einheiten
beachten Groß-/Kleinschreibung, Abkürzungen mit Punkt nicht; Symbol vor oder nach der Zahl wird zu „Zahl Wort“ (AK-23).
Ersetzter Text enthält kein Symbol mehr, doppelte Ersetzung ist ausgeschlossen (AK-27, im Test geprüft).

## Pipeline-Änderung

In `_synth_stage` (für Antwortsätze, nicht für feste Ansagen): `prepare_speech` aufrufen; `None` → Satz überspringen, kein
Aufruf an `alice-tts`, nur ein Info-Log ohne Inhalt (AK-18, AK-30). Danach merkt sich die Runde, dass etwas übersprungen wurde.
Antwort nur aus Nicht-Sprechbarem bleibt dadurch still: die Ansage „KI fehlgeschlagen“ kommt nur, wenn weder gesprochen noch
übersprungen wurde (AK-19). Echte TTS-Fehler bei sprechbaren Sätzen laufen unverändert in `TTSError` (AK-20).

## Log (AK-30)

- Info: Sprache und Zeichenzahl des gesprochenen Satzes, „TTS sentence skipped: no speakable text“. Kein Antworttext.
  (Das bisherige Info-Log mit dem Satztext ist auf Debug gewandert.)
- Debug: gesprochener Text, und bei Änderung „vorher → nachher“.

## Was Phonon allein kann (AK-27)

Der Phonon-Code und seine Normalisierung sind in diesem Repo nicht enthalten: `alice-tts/app/voices.py` hält fest, dass Phonon die
Textnormalisierung (Zahlen, Abkürzungen, Symbole) **je Instanz fest** vorgibt, und konfiguriert sie nicht. Ohne das laufende
Modell (Gewichte, Hugging Face) ließ sich im Factory-Lauf nicht messen, welche Symbole es selbst vorliest. Belegt ist nur der
Befund aus dem Live-Test (2026-12-20): „z. B.“ wurde nicht verlässlich gesprochen. Deshalb bleibt die Tabelle vollständig
aktiv; sie ist unschädlich, falls Phonon einzelne Einträge schon beherrscht, weil der ersetzte Text keine Symbole mehr
enthält. Zahlen, Datum und Uhrzeit bleiben bewusst bei Phonon. **Offen für den Live-Test (AK-31–AK-34):** ob „15.01.2015“ am
Stück gesprochen wird und welche Einträge der Tabelle Phonon schon kennt, danach lässt sich die Tabelle kürzen.

## Abweichungen von der Spec

Keine. Zusätzlich über AK-21/22 hinaus: km, kg, m², °C, EUR auch auf Englisch („kilometers“, „kilograms“, „square meters“,
„degrees Celsius“, „euros“).

## Deployment

**Datum:** 2026-12-21 (PR #90). `.env` ergänzt, `sync-compose`, `alice-speech-gateway` neu gebaut, nginx neu geladen. Kein Schema-Update, keine n8n-Workflows, kein Frontend. Container gesund, Logs ohne Fehler.

**Live-Tests (Voice PE):**
- AK-31: ✅ (vertretbar) Daten kommen meistens am Stück. Die Satztrennung trennt sie nicht mehr. Einzelne Pausen kommen von der Aussprache durch Phonon.
- AK-32: ✅ „€“ wird als „Euro“ gesprochen, Tausenderpunkte werden nicht mitgelesen. Auffällig: „183,20 €“ wird zu „hundertdreiundachtzig Komma zwanzig Euro“ statt dem üblichen „hundertdreiundachtzig Euro zwanzig“. Zahlen bleiben laut Spec bei Phonon (Außerhalb des Umfangs), deshalb kein Fehler von PROJ-159.
- AK-33: ✅ Antwort auf „Vielen Dank.“: Ein Satz ohne sprechbaren Text wurde übersprungen (Log „TTS sentence skipped: no speakable text“). Die Sitzung lief weiter, und die Folgefrage „Wie spät ist es?“ wurde beantwortet.
- AK-34: ✅ „Dr.“ → „Doktor“ und „z. B.“ → „zum Beispiel“ werden fließend gesprochen (Log „cleaned … -> …“). Bei „„Dr.“-Titel“ war eine Pause hörbar. Laut Log ging der Text als ein Satz an die Sprachausgabe („„Doktor“-Titel gibt es …“). Die Pause kommt also von der Aussprache der Anführungszeichen durch Phonon, nicht von der Satztrennung.
- Beobachtung, nicht PROJ-159: Bei „Sage bitte wörtlich, ich gehe zu Dr. Müller.“ lief die erste Runde mit Suchpflicht rund 2,5 Minuten (13:23:50 → 13:26:17). Danach antwortete der Notversuch aus PROJ-165. Das Gateway hat den Satz um 13:26:29 an die Sprachausgabe gegeben, auf dem Voice PE kam aber nichts an, vermutlich weil das Gerät nicht mehr wartete. Die Ursache ist die Suchpflicht für eine Nicht-Datenfrage (PROJ-151/165), nicht die Sprachaufbereitung.
