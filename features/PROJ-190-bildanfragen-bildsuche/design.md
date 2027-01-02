# PROJ-190: Design – Bildanfragen gehen direkt an die Bildsuche

## Idee
Eine Vorprüfung ohne LLM (Wortlisten, wie `needs_search` in PROJ-151) ordnet jede Nachricht ein: **klare Bildanfrage**,
**gemischte Anfrage**, **Folgefrage** oder **alles andere**. Je nach Art bietet die erste Runde andere Werkzeuge an.
Nur `alice-agent` ändert sich: kein neuer Container, keine Migration, SSE-Format, Tool-Namen und Schemas bleiben.

## Aufbau (alles in `alice-agent/app`)
1. **`answer_quality.image_request(message, history)`** liefert `image` / `mixed` / `followup` / `None`.
   - Bildwort: Bild, Foto, Aufnahme, Schnappschuss, photo, picture, image, auch Mehrzahl und Wortende
     („Urlaubsfotos“). Bildschirm, Bilderrahmen, Bildung, Fotovoltaik, Fotograf zählen nicht (Wortende-Regel).
   - Aufträge (Gerät schalten, Liste, Timer/Wecker, Kalender eintragen, Bild erstellen) mit Bildwort → `None`
     (wie bisher). Die Wörter „Leuchte“, „Heizung“, „Termin“ allein sperren eine Bildanfrage nicht mehr.
   - Folgefrage: kein Bildwort, höchstens 8 Wörter, kein Archivwort, nichts aus der Liste „anderes Thema“
     (`_NOT_OWN_DATA`), kein Dank, keine Bestätigung, kein Sprechauftrag – und die letzte Nutzernachricht davor ist
     eine klare Bildanfrage oder selbst eine Folgefrage (Kette rückwärts durch die Nutzernachrichten des Verlaufs).
     Ist der Verlauf nicht lesbar oder leer, gilt keine Folgefrage (EC-4).
2. **`SearchState`** bekommt die Art. Die Bildsuche ist kein Teil von `STORE_TOOLS` (sonst Quellenzeile, Nutzerbegriffe
   usw.), sondern wird getrennt geführt:
   - `image`: erste Runde nur `search_images`, danach nie weitere erzwungene Suche.
   - `followup` / `mixed`: erste Runde alle Suchen + `search_images`. Bildtreffer zählen bei `followup` als gefunden,
     bei `mixed` nicht (AK-11). Ist bei `followup` die Bildsuche gewählt und leer, wird nichts weiter erzwungen (AK-15).
   - Fehler der Bildsuche → keine weitere erzwungene Suche (`failed`, AK-16).
3. **`streaming.stream_chat`**: `force_search` auch bei Bildanfragen (auch wenn `needs_search` „kein Datenbezug“ sagt).
   Gäste und Listen-/Kalender-Aufträge (`halt_tools`) bleiben unverändert (ohne `archive_access` gibt es kein Tool).
4. **Zweiter Versuch (AK-13/14)**: nach einem Aufruf von `search_images` mit Ort, ohne Treffer und ohne Fehler, führt
   `streaming` ohne weitere LLM-Runde und ohne eigenen Schritt genau einmal dieselbe Suche aus: `location` leer,
   `query` = „Ort + Suchtext“; Zeitraum, Sortierung, Anzahl bleiben. Treffer bekommen `match_basis:
   "image_description_not_location"` und eine Anweisung (englisch, intern), das in der Sprache des Nutzers zu sagen.
5. **Hinweise an das LLM (AK-15/16)**: leeres Ergebnis → `note`: keine passenden Bilder, sagen und wonach gesucht wurde;
   Fehler → `note`: Bildsuche nicht verfügbar, nicht „nichts gefunden“.
6. Zählfragen (AK-12): die `total`-Zahl der Bildsuche steht unverändert im Ergebnis; Treffer → nichts mehr erzwungen.

## Tests
`tests/test_image_request.py`: Satzliste (≥ 20 klar, ≥ 10 gemischt, ≥ 20 andere, de/en, Zeit je Satz), Folgefragen-Ketten,
Streaming (erste Runde, Treffer, gemischt, zweiter Versuch, leer, Fehler, Gast).

## Annahmen
- „Direkt nach“ heißt: zwischen Bildanfrage und Folgefrage liegen nur weitere Folgefragen (Assistent-Antworten zählen nicht).
- Der zweite Versuch gilt für jeden Aufruf von `search_images` mit Ort, nicht nur bei erzwungener Suche.

## Deployment
**Deployt am 2027-01-02** (PR #146, Merge `1a36b9b`): nur `alice-agent` neu gebaut, nginx neu geladen. Keine Migration, kein Frontend.

**Live-Tests**
- **AK-20 bestanden:** „Zeige mir 3 Bilder aus Shanghai“ und „Und aus Peking?“ nutzen nur die Bildsuche.
- **AK-21 bestanden:** „Zeige mir Bilder vom Eiffelturm“.
- **AK-22 bestanden:** Frage zur Stromrechnung wie bisher, ohne Bildsuche.

**Befund aus dem Alltag (offen):** „Und 3 aus Peking.“ nach „Zeige mir 3 Bilder aus Hongkong.“ wird nicht als Folgefrage erkannt, weil `_FOLLOWUP_SHAPE` in `answer_quality.py` keine Anzahl zwischen „Und“ und „aus“ zulässt. Die erste Runde bietet dann die Bildsuche nicht an, die Bilder kommen erst nach den anderen Suchen. Gleiches gilt für „Und drei aus …“, „3 aus …“, „Und noch 3 aus …“ und „And 3 from …“.
