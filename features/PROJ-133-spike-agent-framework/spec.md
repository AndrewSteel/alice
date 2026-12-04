# PROJ-133: Spike Agent-Framework

**Erstellt:** 2026-11-24
**Phase:** 4.4

<!-- Der Status steht nur in features/INDEX.md. Diese Datei schreibt nur der Mensch (/write-spec, /refine). -->

> **Voraussetzung vor `/to-factory` (Mensch):** `.factory/setup.json` um einen Node/TypeScript-Check ergänzen — DeepSeek Harness ist als erster Prototyp gesetzt, die Factory darf die Datei nicht ändern.

## Abhängigkeiten
- Benötigt: PROJ-128 (Such-Tools als Service, `alice-search-tools`) — Dokument-, Mail- und Bildsuche, Details, strukturierte Abfragen
- Benötigt: PROJ-132 (Wiki-Tool, `alice-wiki-view`) — Wiki lesen, suchen, Links folgen
- Nutzt: `alice-calendar` (Kalender-Tool, für das Szenario Tool-Erweiterung), `alice-llm-gateway` (produktives LLM), `alice-chat-stream` (Ausgangswert)
- Liefert für: PROJ-134 (Agent-Kern auf neuem Framework) — mit der Entscheidung aus diesem Spike erfolgt der Übergang Alt → Neu dort sofort; PROJ-136 (Cloud-Recherche) — Cloud-Sub-Agent-Muster

## Ziel
Entscheiden, auf welchem Agent-Framework der neue Agent-Kern (PROJ-134) gebaut wird — so nah an der späteren Produktivbasis wie möglich: mit den produktiven Tools und gegen das produktive LLM, verglichen mit dem heutigen System.

Das Framework muss zwei Dinge können, sonst ist es ungeeignet, unabhängig von der Antwortqualität:
1. **Tool-Erweiterbarkeit:** weitere lokale Datenbestände (Kalender, künftige Quellen) lassen sich als Tools anbinden, ohne den Agent-Kern umzubauen.
2. **Cloud-LLM als Sub-Agent:** Der lokale Agent kann einen Cloud-Sub-Agenten einsetzen — für reine Internet-Recherche und hybrid, um eine lokale Anfrage mit externen Daten zu ergänzen. Private Daten (DMS, Mail, Wiki, Bilder, Kalender und weitere lokale Bestände) bleiben dabei lokal; die Cloud bekommt nur die für die externe Abfrage nötigen Angaben.

## User Stories
- Als Admin möchte ich die Agent-Framework-Kandidaten anhand fester Kriterien verglichen sehen, damit die Wahl nachvollziehbar ist und nicht auf Bauchgefühl beruht.
- Als Admin möchte ich die zwei aussichtsreichsten Kandidaten als Prototypen mit den echten Tools gegen das produktive LLM messen und mit dem heutigen System vergleichen, damit die Entscheidung auf dem Verhalten unter Produktivbedingungen beruht.
- Als Admin möchte ich sehen, dass ein Prototyp neue lokale Tools einfach aufnimmt und einen Cloud-Sub-Agenten ohne Abfluss privater Daten nutzt, damit das gewählte Framework die nächsten Ausbaustufen trägt.
- Als Admin möchte ich einen wiederverwendbaren Testkatalog mit Mess-Skript, damit ich die Antwortqualität jetzt und später (PROJ-134 ff.) gleich messen kann.

## Umfang

### Stufe 1 — Papier-Bewertung
- Kandidaten: DeepSeek Harness (Favorit), Pydantic AI, LangGraph, OpenAI Agents SDK, smolagents. Lösungen auf Basis von n8n sind ausgeschlossen.
- Bewertungsmatrix je Kandidat gegen diese Kriterien:
  - **K.-o.:** Tool-Erweiterbarkeit (neues Tool ohne Umbau des Agent-Kerns); Cloud-LLM als Sub-Agent des lokalen Agenten mit kontrollierbarer Datenweitergabe
  - mehrschrittige Planung, Sub-Agents, Tools über MCP oder Python
  - SSE-Streaming zur WebApp, Sessions/Gedächtnis
  - Modellwahl je Aufgabe/Sub-Agent; lokales LLM über OpenAI-kompatible API hinter `alice-llm-gateway`
  - i18n der Ausgaben (Sprache des Nutzers)
  - Ausführungs-Logs/Tracing: Sitzungsprotokoll, was getan wird/wurde, aktueller Kontext, aufgerufene Tools mit Ein- und Ausgaben
  - Lizenz, Reifegrad, Wartungsaktivität, Passung zum Stack (Python/FastAPI)
- SSE, Sessions/Gedächtnis, Modellwahl, i18n und Ausführungs-Logs werden nur auf Papier bewertet; die K.-o.-Kriterien zusätzlich praktisch (Stufe 2).
- **Auswahl der Prototypen (ohne Zwischenhalt):** erster Prototyp DeepSeek Harness; fällt es bei einem K.-o.-Kriterium durch oder ist es nicht lauffähig, rückt der nächstbeste Kandidat nach. Zweiter Prototyp: der bestbewertete andere Kandidat der Matrix. Die Auswahl wird im Bericht begründet.

### Stufe 2 — Zwei Prototypen
- Beide Prototypen setzen dieselben Szenarien um und laufen durch dasselbe Mess-Skript.
- Sie nutzen die produktiven Tools aus PROJ-128 und PROJ-132 unverändert.
- **Katalog-Szenario:** Fragen aus dem Testkatalog beantworten, mit Quellenangabe.
- **Szenario Tool-Erweiterung:** ein weiteres vorhandenes lokales Tool anbinden — Kalender über `alice-calendar`. Dokumentiert wird, was dafür nötig war (Umfang, ob der Agent-Kern angefasst wurde).
- **Hybrid-Szenario Wertpapier:** Auf eine Frage wie „Was ist mein Depot bei Bank X aktuell wert?“ ermittelt der lokale Agent den Bestand aus dem DMS (Wertpapierabrechnungen), übergibt dem Cloud-Sub-Agenten **nur die ISIN** zur Abfrage des aktuellen Kurses und berechnet den Wert lokal. Bestandsmengen, Beträge, Namen und Dokumentinhalte gehen nicht an den Cloud-Sub-Agenten.
- **Cloud-Zugang:** wie in PROJ-136 vorgesehen über `claude -p`; in der Factory nur als Fake.
- Jeder Prototyp protokolliert je Anfrage die Tool-Aufrufe (Name, Argumente, Ergebnis) und die Aufrufe an den Cloud-Sub-Agenten.

### Testkatalog und Mess-Skript
- **Im Repo:** Katalogformat, Mess-Skript und ein kleiner synthetischer Beispiel-Korpus (ca. 5–8 erfundene Dokumente mit Beispielfragen in allen Kategorien), damit das Mess-Skript Ende-zu-Ende testbar ist.
- **Nur lokal, nicht im Repo:** der echte Katalog mit ~30 Fragen, Soll-Antworten und Quellen in einer gitignorierten Datei im selben Format; schreibt der Mensch.
- **Kategorien je Frage:** `dokument` (Einzelfakt aus einem Dokument), `mehrschrittig` (mehrere Quellen oder Aggregation), `mail`, `wiki`. Bildfragen gehören nicht in den Katalog. Verteilung legt der Mensch fest (Richtwert: etwa ein Drittel mehrschrittig).
- **Bewertung je Frage:** erwartete Kernaussage plus mindestens eine erwartete Quelle. Korrekt = Antwort enthält die Kernaussage und nennt die Quelle. Prüfung regelbasiert (Schlüsselwörter/Zahlen), kein LLM-as-Judge.
- **Ausgabe:** je Frage korrekt/falsch mit Grund (Kernaussage fehlt / Quelle fehlt), Antwortzeit; Gesamtquote, Quote je Kategorie, Antwortzeit (Median, Maximum).
- **Ziele des Mess-Skripts:** jeder Prototyp und das heutige System (`alice-chat-stream`, `POST /api/stream/chat`, als Ausgangswert der PRD-Metrik).
- Zielwert laut PRD (Metrik DMS-Antwortqualität): Gesamtquote ≥ 80 % korrekt mit Quellenangabe.

### Betrieb für den Messlauf
- Jeder Prototyp läuft als eigener Container im Docker-Netz neben dem bestehenden System, ohne nginx-Route und ohne Zugang aus der WebApp.
- Die Prototyp-Container laufen nicht dauerhaft; der Mensch startet sie nur für Messläufe (z. B. über ein Compose-Profil).
- Jeder Prototyp hat einen internen Endpunkt: Frage rein → Antwort, Quellen und Tool-Aufrufe raus.
- Die Prototypen rufen die Tools mit einem konfigurierten Nutzer der Rolle `haushalt` oder `admin` auf.
- Jeder Prototyp hat einen eigenen Client-Key am `alice-llm-gateway`.
- Die Prototypen bleiben nach der Entscheidung als Referenz im Repo; PROJ-134 entfernt sie.

### Go/No-Go
- **Go für einen Kandidaten**, wenn
  1. beide Szenarien (Tool-Erweiterung, Hybrid-Wertpapier) im Live-Test funktionieren,
  2. die Gesamtquote ≥ 80 % ist und
  3. die Gesamtquote mindestens 10 Prozentpunkte über dem Ausgangswert von `alice-chat-stream` liegt. Erreicht schon der Ausgangswert ≥ 80 %, gilt nur diese Bedingung.
- Die Antwortzeit wird gemessen und berichtet, aber ohne harte Schwelle; der Mensch bewertet sie bei der Entscheidung.
- **Beide Go:** die höhere Gesamtquote entscheidet; liegen beide innerhalb von 5 Prozentpunkten, entscheiden die Papier-Kriterien (Reifegrad, Wartung, Passung zum Stack).
- **Beide No-Go:** Der Mensch wählt zwischen (a) Prototyp für den drittbesten Kandidaten der Matrix (neues Feature) und (b) `/refine PROJ-134` auf eine Verbesserung der bestehenden Tool-Schleife.
- **Wer entscheidet:** der Mensch, anhand des Berichts der Factory (Matrix, Prototyp-Doku, Testergebnisse mit Mocks) und der eigenen Messläufe. Die Entscheidung wird im `design.md` von PROJ-133 dokumentiert.

## Außerhalb des Umfangs
- Prototypen für mehr als zwei Kandidaten (die übrigen nur Papier-Bewertung)
- Messung mit gemocktem LLM als Entscheidungsgrundlage
- Praktischer Nachweis von SSE-Streaming, Sessions/Gedächtnis, Modellwahl je Sub-Agent, i18n und Ausführungs-Logs (nur Papier)
- Bildfragen im Testkatalog
- Anbindung der Prototypen an WebApp, Voice oder nginx
- Migration von `alice-chat-stream` (PROJ-134)
- Produktive Cloud-Recherche mit Freigabe pro Anfrage und Protokoll aller Cloud-Aufrufe (PROJ-136); Budget-Stopp (PROJ-137)
- Echte Katalogfragen oder personenbezogene Daten im Repo

## Akzeptanzkriterien

### Papier-Bewertung
- [ ] AK-1: Angenommen die fünf Kandidaten, wenn die Papier-Bewertung abgeschlossen ist, dann liegt eine Bewertungsmatrix vor, die jeden Kandidaten gegen jedes Kriterium aus „Stufe 1“ bewertet (mit Begründung je Zelle) und die K.-o.-Kriterien als erfüllt/nicht erfüllt ausweist.
- [ ] AK-2: Angenommen die Matrix, wenn die Prototyp-Kandidaten ausgewählt werden, dann ist DeepSeek Harness der erste (oder es ist begründet, warum es bei einem K.-o.-Kriterium durchfällt bzw. nicht lauffähig ist, und der Nachrücker ist benannt), und der zweite ist der bestbewertete andere Kandidat, mit Begründung.

### Mess-Skript und Katalog
- [ ] AK-3: Angenommen das Katalogformat, wenn eine Frage ohne Kernaussage, ohne erwartete Quelle oder mit unbekannter Kategorie geladen wird, dann bricht das Mess-Skript mit einer verständlichen Meldung ab, die die Frage benennt.
- [ ] AK-4: Angenommen der synthetische Beispiel-Korpus und ein gemockter Ziel-Endpunkt, wenn das Mess-Skript läuft, dann gibt es je Frage korrekt/falsch mit Grund und Antwortzeit aus, dazu Gesamtquote, Quote je Kategorie (`dokument`, `mehrschrittig`, `mail`, `wiki`) und Antwortzeit (Median, Maximum).
- [ ] AK-5: Angenommen eine Antwort, die die Kernaussage enthält, aber keine erwartete Quelle nennt, wenn das Mess-Skript sie bewertet, dann ist sie falsch mit Grund „Quelle fehlt“; umgekehrt (Quelle ohne Kernaussage) falsch mit Grund „Kernaussage fehlt“.
- [ ] AK-6: Angenommen eine Katalogdatei außerhalb des Repos, wenn das Mess-Skript mit ihrem Pfad aufgerufen wird, dann misst es mit diesem Katalog; der vorgesehene lokale Ablageort des echten Katalogs ist per `.gitignore` ausgeschlossen.
- [ ] AK-7: Angenommen ein gemockter `alice-chat-stream`-Endpunkt (SSE wie `POST /api/stream/chat`), wenn das Mess-Skript ihn als Ziel misst, dann liest es die vollständige gestreamte Antwort und bewertet sie wie die der Prototypen.
- [ ] AK-8: Angenommen ein Ziel, das bei einer Frage nicht antwortet oder einen Fehler liefert, wenn das Mess-Skript läuft, dann wird diese Frage als falsch mit Grund „Fehler/Zeitüberschreitung“ gewertet und der Lauf mit den übrigen Fragen fortgesetzt.

### Prototypen (Factory, mit Mocks)
- [ ] AK-9: Angenommen beide Prototypen mit gemocktem LLM (OpenAI-kompatibler Fake) und gemockten Tools, wenn sie die Beispielfragen beantworten, dann rufen sie die Tools aus PROJ-128/PROJ-132 mit deren unveränderter Schnittstelle auf und liefern Antwort, Quellen und Tool-Aufrufe in einem Format, das das Mess-Skript auswerten kann.
- [ ] AK-10: Angenommen beide Prototypen, wenn ihr interner Endpunkt aufgerufen wird, dann enthält die Antwort je Tool-Aufruf Name, Argumente und Ergebnis.
- [ ] AK-11: Angenommen beide Prototypen mit gemocktem `alice-calendar`, wenn eine Kalenderfrage gestellt wird, dann rufen sie das Kalender-Tool auf; die Prototyp-Doku beschreibt je Prototyp, welche Dateien für die Anbindung geändert/neu angelegt wurden und ob der Agent-Kern angefasst werden musste.
- [ ] AK-12: Angenommen beide Prototypen mit gemocktem LLM, gemockten Tools (Wertpapierabrechnung mit ISIN, Stückzahl, Betrag) und einem Fake-Cloud-Sub-Agenten (Fake-`claude`-Binary), wenn die Depotwert-Frage gestellt wird, dann erhält der Cloud-Sub-Agent die ISIN, die Antwort enthält den aus Stückzahl × Fake-Kurs lokal berechneten Wert, und der protokollierte Aufruf an den Cloud-Sub-Agenten enthält weder Stückzahl, Beträge, Namen noch Dokumentinhalte.
- [ ] AK-13: Angenommen beide Prototyp-Container, wenn sie mit den Wegwerf-Diensten gestartet werden, dann werden sie gesund (Healthcheck), haben keine nginx-Route und starten nicht ohne das vorgesehene Compose-Profil.
- [ ] AK-14: Angenommen die Prototypen, wenn sie konfiguriert werden, dann kommen LLM-Endpunkt, Client-Key, Tool-Dienste, Tool-Nutzer und Cloud-Zugang aus Umgebungsvariablen (Platzhalter in `.env.example`), nicht aus dem Code.

### Bericht und Live-Tests
- [ ] AK-15: Angenommen der abgeschlossene Bau, wenn der PR erstellt wird, dann enthält `design.md` den Bericht: Matrix, Prototyp-Auswahl, Prototyp-Doku (inkl. Tool-Erweiterung und Hybrid-Szenario), Mock-Testergebnisse und eine Anleitung für die Messläufe (Prototypen starten, Mess-Skript gegen Prototypen und `alice-chat-stream`, Prototypen stoppen).
- [ ] AK-16 (Live-Test nach Deploy, Mensch): Angenommen der echte Katalog und das produktive LLM, wenn das Mess-Skript gegen `alice-chat-stream` läuft, dann liegt der Ausgangswert (Gesamtquote, Quoten je Kategorie, Antwortzeiten) vor und ist in `design.md` dokumentiert.
- [ ] AK-17 (Live-Test nach Deploy, Mensch): Angenommen der echte Katalog und das produktive LLM, wenn das Mess-Skript gegen beide Prototypen läuft, dann liegt je Prototyp das Ergebnis vor und ist in `design.md` dokumentiert.
- [ ] AK-18 (Live-Test nach Deploy, Mensch): Angenommen beide Prototypen mit `alice-calendar` und `claude -p`, wenn die Kalenderfrage und die Depotwert-Frage gestellt werden, dann funktionieren beide Szenarien, und im Protokoll des Cloud-Aufrufs steht nur die ISIN.
- [ ] AK-19 (Mensch): Angenommen die Ergebnisse aus AK-16 bis AK-18, wenn die Go/No-Go-Regeln angewendet werden, dann ist die Entscheidung (gewähltes Framework oder No-Go-Weg a/b) mit Begründung in `design.md` dokumentiert.

## Edge Cases
- EC-1: Kein Prototyp erreicht Go → Mensch wählt No-Go-Weg (a) oder (b), siehe Go/No-Go.
- EC-2: DeepSeek Harness (Developer Preview) bricht durch Breaking Changes oder ist nicht lauffähig → nächstbester Kandidat der Matrix rückt nach, begründet im Bericht.
- EC-3: Das heutige System erreicht bereits ≥ 80 % → Go nur bei ≥ 10 Prozentpunkten Vorsprung vor dem Ausgangswert.
- EC-4: Ein Tool-Dienst (`alice-search-tools`, `alice-wiki-view`, `alice-calendar`) ist während des Messlaufs nicht erreichbar → betroffene Fragen werden falsch mit Grund gewertet; der Mensch wiederholt den Lauf, bevor er entscheidet.
- EC-5: Das LLM ist durch den Chat oder die nächtlichen ETL-Läufe belegt → Messläufe nur zu Zeiten ohne Chat-Nutzung und außerhalb der nächtlichen Läufe; Antwortzeiten sonst nicht vergleichbar.
- EC-6: Der Cloud-Sub-Agent antwortet nicht oder liefert keinen Kurs → der Prototyp nennt den Bestand aus dem DMS und sagt, dass der aktuelle Kurs nicht ermittelt werden konnte; er erfindet keinen Wert.
- EC-7: Im DMS gibt es zu einer Bank mehrere Wertpapiere → je ISIN ein Kurs, der Gesamtwert ist die lokale Summe; die Cloud sieht nur die ISINs.

## Technische Anforderungen
- Lokales LLM über die OpenAI-kompatible API hinter `alice-llm-gateway`; neue LLM-Aufrufer müssen den Thinking-Modus bewusst steuern (Standard ist an und blockiert sonst den Chat).
- Neuer Client-Key am Gateway je Prototyp; das Gateway liest Clients nur beim Start (Deploy-Schritt: Gateway neu starten).
- Prototypen nur im Docker-Netz, kein nginx, keine WebApp-Anbindung, kein Dauerbetrieb.
- Die Factory spricht nie das produktive LLM, das echte `claude` oder produktive Tool-Dienste an: LLM per OpenAI-kompatiblem Fake-Server, Cloud per Fake-`claude`-Binary, Tools per Mock.
- Node/TypeScript-Runtime für den DeepSeek-Harness-Prototyp; der Node-Check in `.factory/setup.json` wird vom Menschen vor der Übergabe gesetzt.

## Offene Fragen
_Keine._

## Product Decisions
- Testkatalog-Format, Mess-Skript und synthetischer Beispiel-Korpus im Repo; echter Katalog nur lokal (gitignoriert); regelbasierte Bewertung (Kernaussage + Quelle), kein LLM-as-Judge: Repo ist öffentlich, Factory muss das Skript testen können, Bewertung soll reproduzierbar sein (2026-11-24)
- Zweistufig: Papier-Bewertung aller Kandidaten, Prototypen für die zwei besten (DeepSeek Harness + beste Alternative): fairer Vergleich unter gleichen Bedingungen mit geprüfter Rückfalloption, ohne fünf Prototypen (2026-11-24)
- Prototypen nur mit den neuen, produktiven Tools (PROJ-128, PROJ-132): Wer mit den alten Tools am besten abschneidet, muss mit den neuen nicht am besten umgehen (2026-11-24)
- Messung gegen das produktive LLM statt gegen einen Mock: Was mit dem Mock gut ist, muss mit dem produktiven LLM nicht gut sein — so nah an der Basis wie möglich (2026-11-24)
- Spike wird nicht aufgeteilt und startet erst nach PROJ-132; dadurch entfällt die Parallelität zur ETL-Kette. Mit der Entscheidung erfolgt der Übergang Alt → Neu in PROJ-134 sofort (2026-11-24)
- Ausgangswert mit dem heutigen `alice-chat-stream`: Er nutzt seit PROJ-128/PROJ-132 dieselben Tools und dasselbe LLM, der Vergleich misst also genau Tool-Schleife gegen Framework-Planung; ohne Ausgangswert ist „besser“ nicht belegbar (2026-12-04)
- Gemischter Katalog mit Kategorien (`dokument`, `mehrschrittig`, `mail`, `wiki`), Gesamtquote zählt für die PRD-Metrik, Kategorie-Quoten zur Diagnose; keine Bildfragen, da regelbasiert schlecht prüfbar (2026-12-04)
- Tool-Erweiterbarkeit und Cloud-LLM als Sub-Agent sind K.-o.-Kriterien und werden praktisch gezeigt (Kalender-Anbindung, Hybrid-Szenario Wertpapier): Ein Framework, das das nicht kann, ist für Alice ungeeignet, egal wie gut seine Quote ist (2026-12-04)
- Datenschutzgrenze im Hybrid-Szenario: Die Cloud bekommt nur die ISIN; Bestand und Rechnung bleiben lokal. Private Datenbestände (DMS, Mail, Wiki, Bilder, Kalender und weitere lokale Bestände) verlassen das System nicht (2026-12-04)
- SSE, Sessions/Gedächtnis, Modellwahl, i18n und Ausführungs-Logs/Tracing nur auf Papier: für die Entscheidung reicht die Bewertung, die praktische Umsetzung folgt in PROJ-134/PROJ-135 (2026-12-04)
- Go-Regel: beide Szenarien live ok, ≥ 80 % und ≥ 10 Prozentpunkte über Ausgangswert; Antwortzeit ohne harte Schwelle; bei Gleichstand (≤ 5 Punkte) Papier-Kriterien; bei No-Go entscheidet der Mensch zwischen drittem Kandidaten und Verbesserung der Tool-Schleife (2026-12-04)
- Prototypen als eigene, nur bei Bedarf gestartete Container ohne nginx/WebApp, eigener Gateway-Key je Prototyp; bleiben bis PROJ-134 als Referenz (2026-12-04)
- Kein Zwischenhalt nach der Papier-Bewertung: Die Factory wählt nach festen Regeln, der Mensch kann im PR-Review ablehnen; dafür setzt der Mensch den Node-Check vor der Übergabe (2026-12-04)
