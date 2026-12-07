# PROJ-133: Spike Agent-Framework

**Erstellt:** 2026-11-24 · **Überarbeitet:** 2026-12-07
**Phase:** 4.4

<!-- Der Status steht nur in features/INDEX.md. Diese Datei schreibt nur der Mensch (/write-spec, /refine). -->

> **Zweite Runde (2026-12-07).** Die erste Runde ist gebaut und deployt. Ihre Messläufe sind nicht verwertbar (`design.md`, „Befunde zur Messung“): Die Prototypen hatten nicht die produktiven Tools, die Quellen wurden ungleich bewertet. Diese Fassung ist vollständig; die Factory baut den Unterschied zum vorhandenen Stand. DeepSeek Harness ist ausgeschieden.

## Abhängigkeiten
- Benötigt: PROJ-128 (Such-Tools als Service, `alice-search-tools`) — Dokument-, Mail- und Bildsuche, Details, strukturierte Abfragen
- Benötigt: PROJ-132 (Wiki-Tool, `alice-wiki-view`) — Wiki lesen, suchen, Links folgen
- Nutzt: `alice-calendar`, `alice-llm-gateway` (produktives LLM), `alice-chat-stream` (Ausgangswert und Vergleichsgegenstand)
- Liefert für: PROJ-134 (Agent-Kern) — Weg A (Chat ausbauen) oder Weg B (Umzug auf Pydantic AI); PROJ-136 (Cloud-Recherche) — Cloud-Sub-Agent-Muster

## Ziel
Entscheiden, wie der neue Agent-Kern (PROJ-134) entsteht:
- **Weg A:** die bestehende Chat-Version (`alice-chat-stream`) ausbauen, oder
- **Weg B:** auf Pydantic AI umziehen.

Grundlage sind eine faire Messung der Antwortqualität (gleiche Tools, gleiches LLM, gleiche Bewertung), die zwei Szenarien Kalender und Depotwert und eine Aufwandsschätzung für beide Wege.

Das Ziel-System muss zwei Dinge können, sonst ist es ungeeignet:
1. **Tool-Erweiterbarkeit:** weitere lokale Datenbestände lassen sich als Tools anbinden, ohne den Agent-Kern umzubauen.
2. **Cloud-LLM als Sub-Agent:** für reine Internet-Recherche und hybrid, um eine lokale Anfrage mit externen Daten zu ergänzen. Private Daten (DMS, Mail, Wiki, Bilder, Kalender und weitere lokale Bestände) bleiben lokal; die Cloud bekommt nur die für die externe Abfrage nötigen Angaben.

## User Stories
- Als Admin möchte ich den Pydantic-AI-Prototyp und die heutige Chat-Version unter gleichen Bedingungen messen, damit ich keinem verzerrten Ergebnis folge.
- Als Admin möchte ich wissen, was es kostet, der heutigen Chat-Version die fehlenden Fähigkeiten zu geben, und was es kostet, ihren Funktionsumfang auf Pydantic AI nachzubauen, damit ich zwischen beiden Wegen entscheiden kann.
- Als Admin möchte ich sehen, dass der Prototyp einen Cloud-Sub-Agenten ohne Abfluss privater Daten nutzt und Kalenderfragen richtig beantwortet.
- Als Admin möchte ich Antworten und Tool-Aufrufe je Messfrage nachlesen können, damit ich Fehlbewertungen erkenne.

## Umfang

### Bewertungsmatrix und Aufwandsschätzung
- Die Matrix aus der ersten Runde bleibt (fünf Kandidaten, K.-o.-Kriterien und übrige Kriterien) und bekommt zusätzlich die Spalte **`alice-chat-stream` (Ist)**, bewertet nach denselben Kriterien und am Code belegt.
- Kriterien: K.-o. Tool-Erweiterbarkeit; K.-o. Cloud-LLM als Sub-Agent mit kontrollierbarer Datenweitergabe; mehrschrittige Planung, Sub-Agents, Tools über MCP oder Python; SSE-Streaming, Sessions/Gedächtnis; Modellwahl je Aufgabe, lokales LLM über OpenAI-kompatible API; i18n der Ausgaben; Ausführungs-Logs/Tracing (Sitzungsprotokoll, Kontext, Tool-Aufrufe mit Ein- und Ausgaben); Lizenz; Reifegrad und Wartung; Passung zum Stack.
- **Aufwand Weg A (Chat ausbauen):** für jedes Kriterium, in dem die Chat-Version hinter Pydantic AI liegt.
- **Aufwand Weg B (Umzug auf Pydantic AI):** für jede Funktion, die die Chat-Version heute hat (u. a. SSE zur WebApp, Sessions und Gedächtnis, Sprache und Rechte des Nutzers, Home-Assistant-Schnellpfad und -Tool, Kalender-, Listen- und Timer-Antworten, Voice-Anbindung, Admin-Endpunkte, Metriken).
- **Größenstufen** (geänderte plus neue Codezeilen ohne Tests): klein bis 200, mittel bis 1.000, groß darüber. Keine Angabe in Tagen.

### Prototyp Pydantic AI
- Er nutzt **dieselben Tools wie die Chat-Version** für einen Nutzer der Rolle `haushalt`: gleiche Namen, Parameter und Beschreibungen, einschließlich aller strukturierten Abfragen (Buchungen, Kontoauszüge, Rechnungen, Verträge, Wertpapiere, Dokumente), Bildsuche, Wiki und Kalender-Lesen.
- Er kennt das aktuelle Datum, den Wochentag und die Zeitzone.
- Zu große Tool-Ergebnisse führen nicht zum Abbruch der Anfrage.
- **Hybrid-Szenario Depotwert:** Bestand lokal aus den Wertpapierabrechnungen, aktueller Kurs je Wertpapier vom Cloud-Sub-Agenten (`claude -p`), dem **nur die ISIN** übergeben wird, Berechnung lokal. Schritt- und Zeitlimit des Agenten reichen für ein Depot mit mehreren Wertpapieren.
- Er protokolliert je Anfrage Tool-Aufrufe (Name, Argumente, Ergebnis) und Cloud-Aufrufe.
- Der DeepSeek-Harness-Prototyp aus der ersten Runde wird aus dem Repo entfernt.

### Testkatalog und Mess-Skript
- Katalogformat und Beispiel-Korpus bleiben; der echte Katalog (30 Fragen, Kategorien `dokument`, `mehrschrittig`, `mail`, `wiki`) liegt nur lokal und bleibt unverändert.
- **Zwei getrennte Werte, für alle Ziele nach derselben Regel:**
  - **Inhaltsquote:** die Kernaussage steht im Antworttext. Nur sie zählt für die Hürde.
  - **Quellenquote:** eine erwartete Quelle ist **im Antworttext** genannt (Titel, ID oder Wiki-Link). Mitgelieferte Quellenlisten, Tool-Ergebnisse oder Vorschaukarten zählen bei keinem Ziel. Wird nur berichtet.
- Ausgabe je Frage und gesamt, je Kategorie, Antwortzeit (Median, Maximum); Mittel über mehrere Läufe je Ziel.
- Die Ergebnisdateien enthalten je Frage auch Antworttext, Tool-Aufrufe (soweit das Ziel sie liefert) und Fehlertext. Sie enthalten private Daten und werden nie committet.
- Ziele: Pydantic-AI-Prototyp und `alice-chat-stream`. Die Chat-Version wird für die Messung nicht verändert.

### Betrieb für den Messlauf
- Eigener Container im Docker-Netz, ohne nginx-Route und ohne Zugang aus der WebApp, nur für Messläufe gestartet (Compose-Profil).
- Interner Endpunkt: Frage rein → Antwort, Quellen, Tool-Aufrufe raus. Tool-Aufrufe mit einem konfigurierten Nutzer der Rolle `haushalt` oder `admin`. Eigener Client-Key am `alice-llm-gateway`.
- Der Prototyp bleibt nach der Entscheidung bis PROJ-134 im Repo.

### Hürde und Entscheidung
- Jedes Ziel wird **dreimal** gemessen; verglichen wird das Mittel.
- **Pydantic AI nimmt die Hürde**, wenn
  1. die Inhaltsquote mindestens 80 % beträgt,
  2. sie höchstens 5 Prozentpunkte unter der Inhaltsquote der Chat-Version liegt und
  3. beide Szenarien (Kalender, Depotwert) im Live-Test bestanden sind.
- **Hürde genommen:** Der Mensch wählt Weg A oder Weg B anhand der Aufwandsschätzung. Quellenquote und Antwortzeit bewertet er mit, ohne feste Schwelle.
- **Hürde nicht genommen:** Weg A.
- Die Entscheidung wird mit Begründung im `design.md` dokumentiert; danach `/refine PROJ-134`.

## Außerhalb des Umfangs
- DeepSeek Harness (ausgeschieden) und ein Prototyp für LangGraph oder weitere Kandidaten
- Änderungen an der produktiven Chat-Version (Weg A wird nur geschätzt, nicht gebaut)
- Umzug oder Migration auf Pydantic AI (PROJ-134)
- Behebung der fehlerhaften Wertpapierdaten (doppelte Abrechnungen, Vorzeichenfehler) — PROJ-147
- Bewertung, ob der berechnete Depotwert sachlich richtig ist
- Abschließende Messung der PRD-Metrik „korrekt mit Quellenangabe“; verlässliche Quellenangabe ist ein Kriterium für PROJ-134
- Praktischer Nachweis von SSE-Streaming, Sessions/Gedächtnis, Modellwahl je Sub-Agent, i18n und Ausführungs-Logs im Prototyp (nur Papier und Aufwandsschätzung)
- Produktive Cloud-Recherche mit Freigabe und Protokoll (PROJ-136), Budget-Stopp (PROJ-137)
- Bildfragen im Testkatalog; Anbindung des Prototyps an WebApp, Voice oder nginx
- Echte Katalogfragen, Messergebnisse mit Antworttexten oder personenbezogene Daten im Repo

## Akzeptanzkriterien

### Matrix und Aufwand
- [ ] AK-1: Angenommen die Bewertungsmatrix, wenn sie überarbeitet ist, dann enthält sie zusätzlich zu den fünf Kandidaten die Spalte `alice-chat-stream` (Ist) mit Bewertung und Begründung je Kriterium, die Begründung nennt die belegende Stelle im Code.
- [ ] AK-2: Angenommen der Stand der ersten Runde, wenn die zweite Runde gebaut ist, dann sind Container-Verzeichnis, Tests und Stack-Eintrag des DeepSeek-Harness-Prototyps aus dem Repo entfernt, alle Checks sind grün, und der Bericht begründet das Ausscheiden.
- [ ] AK-20: Angenommen jedes Kriterium, in dem die Chat-Version in der Matrix hinter Pydantic AI liegt, wenn die Aufwandsschätzung Weg A vorliegt, dann steht je Kriterium: was fehlt, was zu bauen ist, Größenstufe, betroffene Dateien, ungefährer Codeumfang und Risiko.
- [ ] AK-21: Angenommen der Funktionsumfang der Chat-Version, wenn die Aufwandsschätzung Weg B vorliegt, dann steht für jede Funktion (aus dem Code ermittelt, mindestens die im Umfang genannten): übernehmbar, neu anzubinden oder neu zu bauen, mit Größenstufe, betroffenen Dateien und Risiko.
- [ ] AK-22: Angenommen beide Schätzungen, wenn der Bericht erstellt ist, dann enthält er eine Gegenüberstellung (Summe je Größenstufe, größte Risiken, was nach jedem Weg weiterhin fehlt) und eine begründete Empfehlung.

### Mess-Skript
- [ ] AK-3: Angenommen das Katalogformat, wenn eine Frage ohne Kernaussage, ohne erwartete Quelle oder mit unbekannter Kategorie geladen wird, dann bricht das Mess-Skript mit einer verständlichen Meldung ab, die die Frage benennt.
- [ ] AK-4: Angenommen der Beispiel-Korpus und ein gemocktes Ziel, wenn das Mess-Skript läuft, dann gibt es je Frage Inhalt richtig/falsch und Quelle genannt/nicht genannt mit Antwortzeit aus, dazu Inhaltsquote und Quellenquote gesamt und je Kategorie sowie Median und Maximum der Antwortzeit.
- [ ] AK-5: Angenommen eine Antwort mit Kernaussage, deren erwartete Quelle nur in der mitgelieferten Quellenliste, in Tool-Ergebnissen oder Vorschaukarten steht, wenn sie bewertet wird, dann zählt der Inhalt als richtig und die Quelle als nicht genannt — bei Prototyp und Chat-Stream gleich.
- [ ] AK-6: Angenommen eine Katalogdatei außerhalb des Repos, wenn das Mess-Skript mit ihrem Pfad aufgerufen wird, dann misst es mit diesem Katalog; die vorgesehenen lokalen Ablageorte für Katalog und Ergebnisdateien sind per `.gitignore` ausgeschlossen.
- [ ] AK-7: Angenommen ein gemockter `alice-chat-stream`-Endpunkt (SSE), wenn das Mess-Skript ihn misst, dann liest es die vollständige gestreamte Antwort (ohne Denktext) und bewertet sie nach denselben Regeln wie den Prototyp.
- [ ] AK-8: Angenommen ein Ziel, das bei einer Frage nicht antwortet oder einen Fehler liefert, wenn das Mess-Skript läuft, dann zählt diese Frage in beiden Quoten als falsch, der Fehlertext steht in der Ergebnisdatei, und der Lauf geht weiter.
- [ ] AK-23: Angenommen ein Lauf mit Ergebnisdatei, wenn die Datei gelesen wird, dann enthält sie je Frage den Antworttext, die Tool-Aufrufe (soweit das Ziel sie liefert) und gegebenenfalls den Fehlertext.
- [ ] AK-24: Angenommen mehrere Ergebnisdateien desselben Ziels, wenn die Zusammenfassung aufgerufen wird, dann gibt sie das Mittel von Inhaltsquote und Quellenquote (gesamt und je Kategorie) aus.

### Prototyp (Factory, mit Mocks)
- [ ] AK-9: Angenommen die Tools, die `alice-chat-stream` einem Nutzer der Rolle `haushalt` aus PROJ-128, PROJ-132 und dem Kalender (lesend) anbietet, wenn die Tools des Prototyps damit verglichen werden, dann stimmen Namen, Parameter und Beschreibungen überein; ein automatischer Test schlägt fehl, sobald sie voneinander abweichen.
- [ ] AK-10: Angenommen der Prototyp, wenn sein interner Endpunkt aufgerufen wird, dann enthält die Antwort je Tool-Aufruf Name, Argumente und Ergebnis.
- [ ] AK-11: Angenommen gemocktes `alice-calendar`, wenn eine Kalenderfrage gestellt wird, dann ruft der Prototyp das Kalender-Tool mit einem gültigen Zeitraum-Wert auf.
- [ ] AK-25: Angenommen eine feste Testuhr, wenn eine Anfrage an das LLM geht, dann enthält der Kontext das Datum, den Wochentag und die Zeitzone dieser Uhr.
- [ ] AK-12: Angenommen gemocktes LLM, gemockte Tools mit mehreren Wertpapieren (eines ohne ermittelbaren Kurs) und Fake-`claude`, wenn die Depotwert-Frage gestellt wird, dann nennt die Antwort je Wertpapier mit Kurs Stückzahl, Kurs und Wert sowie die Summe, benennt das Wertpapier ohne Kurs ohne Schätzung, weist darauf hin, dass der Bestand aus den Abrechnungen berechnet ist und abweichen kann, und jeder Cloud-Aufruf enthält nur eine ISIN.
- [ ] AK-26: Angenommen ein Fake-LLM, das zu große Anfragen mit einem Kontextfehler ablehnt, und ein Tool, das ein sehr großes Ergebnis liefert, wenn die Frage gestellt wird, dann endet die Anfrage mit einer Antwort statt mit einem Fehler, und die Antwort behauptet keine Vollständigkeit, die nicht gegeben ist.
- [ ] AK-13: Angenommen der Prototyp-Container, wenn er mit den Wegwerf-Diensten gestartet wird, dann wird er gesund, hat keine nginx-Route und startet nicht ohne das Compose-Profil.
- [ ] AK-14: Angenommen der Prototyp, wenn er konfiguriert wird, dann kommen LLM-Endpunkt, Modell, Client-Key, Tool-Dienste, Tool-Nutzer, Cloud-Zugang und Limits aus Umgebungsvariablen (Platzhalter in `.env.example`).
- [ ] AK-27: Angenommen die Dienst-Adressen und der Modellname in der `.env.example` des Prototyps, wenn sie mit den Ports der Nachbardienste und der Modellangabe der Chat-Vorlage im Repo verglichen werden, dann stimmen sie überein (automatischer Test).

### Bericht und Live-Tests
- [ ] AK-15: Angenommen der abgeschlossene Bau, wenn der PR erstellt wird, dann enthält `design.md` Matrix, Aufwandsschätzung, Mock-Testergebnisse, Messanleitung (drei Läufe je Ziel, Mittel, Prototyp starten und stoppen) und die Deploy-Schritte inklusive Aufräumen des ausgeschiedenen Prototyps (Container, Image, Gateway-Client, lokale Konfiguration); die Ergebnisse der ersten Runde bleiben als nicht verwertbar gekennzeichnet erhalten.
- [ ] AK-16 (Live-Test nach Deploy, Mensch): Angenommen der echte Katalog und das produktive LLM, wenn `alice-chat-stream` dreimal gemessen wird, dann liegen Mittel von Inhaltsquote, Quellenquote und Antwortzeiten vor.
- [ ] AK-17 (Live-Test nach Deploy, Mensch): Angenommen dieselben Bedingungen, wenn der Pydantic-AI-Prototyp dreimal gemessen wird, dann liegen dieselben Werte vor.
- [ ] AK-18 (Live-Test nach Deploy, Mensch): Angenommen `alice-calendar` und `claude -p`, wenn nach den Terminen von morgen, übermorgen und nächster Woche sowie nach dem Depotwert gefragt wird, dann nennen die Kalenderantworten die Termine des richtigen Zeitraums, und die Depotantwort erfüllt innerhalb von 5 Minuten die Punkte aus AK-12.
- [ ] AK-19 (Mensch): Angenommen die Ergebnisse aus AK-16 bis AK-18 und die Aufwandsschätzung, wenn die Hürde angewendet ist, dann ist die Entscheidung (Weg A oder Weg B) mit Begründung in `design.md` dokumentiert.

## Edge Cases
- EC-1: Pydantic AI nimmt die Hürde nicht → Weg A.
- EC-3: Beide Ziele liegen unter 80 % → Weg A; der Bericht der Messläufe nennt die Fragen, an denen beide scheitern.
- EC-4: Ein Tool-Dienst ist während des Messlaufs nicht erreichbar → betroffene Fragen zählen als falsch; der Mensch wiederholt den Lauf, bevor er mittelt.
- EC-5: Das LLM ist durch Chat oder Hintergrundverarbeitung belegt → Messläufe nur ohne Chat-Nutzung und bei angehaltener Hintergrundverarbeitung.
- EC-6: Der Cloud-Sub-Agent antwortet nicht oder liefert keinen Kurs → das Wertpapier wird ohne Wert genannt; es wird nichts geschätzt.
- EC-7: Mehrere Wertpapiere → je ISIN ein Kurs, die Summe wird lokal gebildet; die Cloud sieht nur ISINs.
- EC-8: Das Depot-Szenario erreicht das Schritt- oder Zeitlimit → die Antwort sagt, was ermittelt wurde und was fehlt; nie eine leere Antwort.
- EC-9: Die Chat-Version ändert ihre Tools nach dem Bau → der Vergleichstest aus AK-9 schlägt fehl; vor einem Messlauf muss der Stand wieder gleich sein.

## Technische Anforderungen
- Lokales LLM über die OpenAI-kompatible API hinter `alice-llm-gateway`, dasselbe Modell wie die Chat-Version; Thinking-Modus bewusst steuern und in der Messanleitung angeben, mit welcher Einstellung beide Ziele laufen.
- Prototyp nur im Docker-Netz, kein nginx, keine WebApp-Anbindung, kein Dauerbetrieb.
- Die Factory spricht nie das produktive LLM, das echte `claude` oder produktive Tool-Dienste an.

## Offene Fragen
_Keine._

## Product Decisions
- **Zweite Runde nach nicht verwertbarer Messung:** Die Prototypen hatten nicht die produktiven Tools, die Quellen wurden ungleich bewertet. Gleiche Tools werden jetzt per automatischem Test erzwungen (2026-12-07)
- **DeepSeek Harness ausgeschieden und aus dem Repo entfernt:** kein Qualitätsvorsprung, langsamer, Depot-Szenario ohne Antwort, auf Papier bei Reife und Stack-Passung am schwächsten (2026-12-07)
- **Chat-Version als eigene Spalte in der Matrix, Aufwand in beide Richtungen:** Der Chat erfüllt viele Kriterien nicht, der Prototyp hat dafür den Funktionsumfang des Chats nicht; nur eine Richtung zu schätzen wäre verzerrt. Größenstufen statt Tage (2026-12-07)
- **Quote ist eine Hürde, nicht die Entscheidung:** mindestens 80 % und höchstens 5 Punkte unter dem Chat, Mittel aus 3 Läufen (Streuung einzelner Läufe 10–13 Punkte). Ersetzt die Regel „10 Punkte besser“, die bei hohem Ausgangswert unerreichbar ist; LangGraph als Nachrücker entfällt (2026-12-07)
- **Inhalt und Quelle getrennt bewertet, Quelle nur im Antworttext:** gleiche Regel für alle Ziele ohne Umbau des produktiven Chats; nur die Inhaltsquote zählt für die Hürde, verlässliche Quellenangabe wird Kriterium für PROJ-134 (2026-12-07)
- **Depot-Szenario prüft den Mechanismus:** Die Wertpapierdaten sind fehlerhaft (PROJ-147), ein richtiger Gesamtwert ist derzeit nicht ableitbar (2026-12-07)

### Erste Runde (die Entscheidungen zu DeepSeek Harness, Quellenbewertung und Go/No-Go sind durch die obigen ersetzt)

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
