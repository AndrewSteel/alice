# PROJ-134: Agent-Kern ausbauen — Tool-Registry mit MCP-Anbindung, robuste Tool-Schleife, Modellwahl je Aufgabe, Antwortregeln, HA-Tool ohne n8n

**Erstellt:** 2026-12-07
**Phase:** 4.4

<!-- Der Status steht nur in features/INDEX.md. Diese Datei schreibt nur der Mensch (/write-spec, /refine). -->

Grundlage ist die Entscheidung aus dem Spike PROJ-133 (Weg A): Der bestehende Chat `alice-chat-stream` wird ausgebaut, es gibt kein neues Framework. Diese Spec ist das **Fundament**: Tools, auch von MCP-Servern, lassen sich ohne Umbau des Kerns einbinden. Planung und Sub-Agents (PROJ-148) und das vollständige Ausführungsprotokoll (PROJ-149) bauen darauf auf und sind eigene Features.

## Abhängigkeiten
- Benötigt: PROJ-128 (Such-Tools), PROJ-132 (Wiki-Tool) — die Tools, die der Chat nutzt
- Benötigt: PROJ-133 — Entscheidung Weg A, Ausgangswerte der Messung (Abschnitte 8 und 9 in `design.md`), Mess-Skript `alice-agent-eval`
- Wird gebraucht von: PROJ-150 (Home Assistant über MCP: Sensoren, Verlauf, Automationen), PROJ-148 (Planung und Sub-Agents), PROJ-136 (Cloud-Recherche: neues Tool ohne Umbau des Kerns), PROJ-135, PROJ-149

## User Stories
- Als Entwickler möchte ich ein neues Tool des Agenten mit einem einzigen Eintrag anmelden können (Name, Beschreibung und Parameter, Zieldienst, Statustext), damit weitere Datenbestände und Dienste ohne Umbau des Kerns anschließbar sind.
- Als Admin möchte ich einen MCP-Server nur durch Konfiguration einbinden (Adresse, Zugangsdaten, erlaubte Rollen), damit seine Tools dem Agenten zur Verfügung stehen wie die eigenen, z. B. später ein MCP-Server für Home Assistant.
- Als Haushaltsmitglied (`haushalt`/`admin`) möchte ich auf Fragen zu Dokumenten, Mails und Wiki Antworten bekommen, die ihre Quelle im Text nennen und nichts erfinden, damit ich nachprüfen kann, woher eine Aussage stammt.
- Als Haushaltsmitglied möchte ich auch bei sehr großen Abfrageergebnissen eine ehrliche Antwort bekommen („das ist unvollständig“) statt eines Fehlers oder einer erfundenen Antwort.
- Als Haushaltsmitglied möchte ich Smart-Home-Geräte per Chat auch dann steuern können, wenn der schnelle Pfad den Befehl nicht erkennt, und zwar nur im Rahmen meiner Rechte, ohne n8n.
- Als Admin möchte ich für Chat und Sitzungstitel jeweils ein eigenes Modell einstellen können, damit spätere Aufgaben (Sub-Agent, Cloud) ihr Modell wählen können.
- Als Betreiber möchte ich, dass der Prototyp aus dem Spike nach der Entscheidung vollständig verschwindet und nur das Mess-Skript für den Chat bleibt.

## Außerhalb des Umfangs
- Planung, Teilaufgaben und Sub-Agents (PROJ-148)
- Konkrete MCP-Server, insbesondere Home Assistant über MCP mit Sensorabfragen, Verlauf und Automationen (PROJ-150); hier nur die allgemeine Anbindung, getestet mit einem Fake-MCP-Server
- MCP-Server, die als lokaler Prozess im Chat-Container gestartet werden (stdio); angebunden werden MCP-Server über das Netzwerk
- Ersatz des HA-Schnellpfads durch MCP (früher erprobt und verworfen); der Schnellpfad bleibt
- Ausführungsprotokoll mit vollem Kontext und Admin-Ansicht (PROJ-149); die bestehende 300-Zeichen-Vorschau je Tool-Aufruf bleibt unverändert
- Cloud-Zugang (`claude -p`), Cloud-Recherche, Freigabe und Protokoll der Cloud-Aufrufe (PROJ-136, PROJ-137)
- Sichtbare Agent-Schritte im Chat (PROJ-135); Änderungen an der WebApp
- Rechteprüfung für den **Schnellpfad** (`ha_path`): Er prüft die HA-Rechte heute nicht. Das wird live geprüft und als eigener Roadmap-Eintrag geführt, hier nicht geändert (keine Regression, gleiche Antwortzeit)
- HA-Tool mit frei gewählten Domänen, Bereichen und Diensten durch das LLM (strukturierte Parameter)
- Änderungen an der Steuerung von Kalender, Listen, Timern, Voice und Gedächtnis (nur Anbindung, nichts am Verhalten)
- Datenfehler bei Wertpapieren (PROJ-147); neue Tools
- Das n8n-Monitoring im Admin-Dashboard bleibt bis PROJ-142

## Akzeptanzkriterien

### Tool-Registry (Erweiterbarkeit)
- [ ] AK-1: Angenommen ein Test meldet ein neues Tool mit genau einem Eintrag an (Name, Beschreibung, Parameter, Zieldienst, Statustext), wenn ein Nutzer mit Zugriff eine Anfrage stellt, dann sieht das LLM das Tool in seiner Tool-Liste, ein Aufruf des Tools erreicht den Zieldienst (gemockt), der Statustext erscheint im Chat-Stream, und im Kern ist nichts geändert.
- [ ] AK-2: Angenommen die bisherigen Tools (Archiv, Wiki, Gedächtnis, Kalender, Listen, Home Assistant), wenn die Tool-Liste für eine Anfrage gebildet wird, dann sind Name, Beschreibung und Parameter jedes Tools für jede Kombination aus Rolle, Archivzugriff, Kalender- und Listenverfügbarkeit identisch mit dem Stand vor dieser Änderung (Vergleichstest gegen die festgehaltene Liste), und alle bisherigen Tests des Chat-Dienstes bleiben grün.
- [ ] AK-3: Angenommen ein Nutzer ohne Archivzugriff (Gast, nicht erkannter Sprecher), wenn die Tool-Liste gebildet wird oder das LLM ein Archiv- oder Wiki-Tool aufruft, dann ist das Tool nicht in der Liste und der Aufruf wird abgelehnt (unverändert zu PROJ-121).
- [ ] AK-4: Angenommen das LLM nennt einen Tool-Namen, den es nicht gibt, wenn die Tool-Schleife ihn ausführt, dann bekommt das LLM ein Ergebnis mit Fehlerhinweis, die Schleife läuft weiter, und die Anfrage endet mit einer Antwort.

### MCP-Server
- [ ] AK-5: Angenommen ein MCP-Server ist mit genau einem Konfigurationseintrag angemeldet (Name, Adresse, Zugangsdaten aus einer Umgebungsvariable, erlaubte Rollen), wenn ein Nutzer einer erlaubten Rolle eine Anfrage stellt, dann stehen die Tools des Servers mit Name, Beschreibung und Parametern, wie der Server sie meldet, in der Tool-Liste des LLM, ein Aufruf erreicht den Server (Fake-MCP-Server), und das Ergebnis geht an das LLM. Für einen weiteren MCP-Server ist keine Codeänderung nötig, nur Konfiguration und Neustart.
- [ ] AK-6: Angenommen ein Nutzer, dessen Rolle für einen MCP-Server nicht erlaubt ist, wenn die Tool-Liste gebildet wird oder das LLM ein Tool dieses Servers aufruft, dann ist das Tool nicht in der Liste und der Aufruf wird abgelehnt, ohne den Server zu erreichen. Nennt der Eintrag keine Rollen, ist nur `admin` erlaubt.
- [ ] AK-7: Angenommen der Eintrag eines MCP-Servers beschränkt die Tools auf eine Liste, wenn die Tool-Liste gebildet wird, dann sind nur diese Tools sichtbar und aufrufbar; ohne Liste alle Tools des Servers.
- [ ] AK-8: Angenommen ein MCP-Server meldet ein Tool, dessen Name schon vergeben ist (eigenes Tool oder anderer Server), wenn die Tool-Liste gebildet wird, dann sind beide eindeutig unterscheidbar (Name des Servers als Teil des Tool-Namens) und rufen jeweils das richtige Ziel auf.
- [ ] AK-9: Angenommen ein MCP-Server ist beim Start oder bei einer Anfrage nicht erreichbar, wenn eine Anfrage verarbeitet wird, dann fehlen seine Tools bzw. ihr Aufruf liefert ein Fehlerergebnis, alle übrigen Tools und der Chat funktionieren, es gibt einen Log-Eintrag, und sobald der Server wieder erreichbar ist, sind seine Tools ohne Neustart des Chat-Dienstes zurück.
- [ ] AK-10: Angenommen ein MCP-Tool wird aufgerufen, wenn es läuft und antwortet, dann gelten dieselben Regeln wie für eigene Tools: Zeitlimit je Tool-Aufruf, Kürzung zu großer Ergebnisse (AK-13), Statustext im Chat-Stream mit Server und Tool in der Sprache des Nutzers.
- [ ] AK-11: Angenommen Zugangsdaten eines MCP-Servers, wenn der Dienst läuft, dann stehen sie nur in Umgebungsvariablen bzw. der `.env` (Platzhalter in `.env.example`), nie im Repo, in Tool-Ergebnissen, im Chat-Stream oder im Log.

### Robuste Tool-Schleife
- [ ] AK-12: Angenommen die Zahl der Tool-Runden ist konfiguriert (Standard 4, wie bisher), wenn das LLM in jeder Runde weitere Tools verlangt, dann endet die Schleife nach der konfigurierten Rundenzahl mit einer letzten Runde ohne Tools und einer Antwort.
- [ ] AK-13: Angenommen ein Tool liefert ein Ergebnis, das größer ist als die konfigurierte Grenze (Standard 12.000 Zeichen), wenn das Ergebnis an das LLM übergeben wird, dann ist es gekürzt und als gekürzt markiert (Gesamtlänge, gezeigte Länge, Hinweis), die Anfrage bricht nicht ab, und die Antwort enthält einen festen Hinweis in der Sprache des Nutzers, dass sie unvollständig ist. Der Hinweis wird nicht vom LLM erzeugt, sondern angefügt. Ein Ergebnis genau an der Grenze wird nicht gekürzt.
- [ ] AK-14: Angenommen das LLM meldet mitten in der Schleife einen Kontext-Überlauf (Fehler mit Hinweis auf Kontext/Token-Grenze), wenn die Anfrage verarbeitet wird, dann endet sie mit einer Antwort, die sagt, was ermittelt wurde und dass sie unvollständig ist, und nicht mit einem Fehler. Andere LLM-Fehler werden weiter als Fehler gemeldet.
- [ ] AK-15: Angenommen die Anfrage kommt per Sprache (`source=esphome:…`), wenn eine der Regeln aus AK-12 bis AK-14 greift, dann ist der Hinweis kurz, ohne Markdown und wird wie die übrige Antwort gesprochen.

### Modellwahl je Aufgabe
- [ ] AK-16: Angenommen für Chat und Sitzungstitel sind verschiedene Modelle konfiguriert, wenn eine Anfrage mit neuem Titel verarbeitet wird, dann nutzt der Chat-Aufruf das Chat-Modell und die Titelerzeugung das Titel-Modell (Fake-LLM prüft den gesendeten Modellnamen).
- [ ] AK-17: Angenommen für eine Aufgabe ist kein eigenes Modell gesetzt, wenn sie ausgeführt wird, dann nutzt sie das bisherige Modell (`OLLAMA_MODEL`); ohne neue Einstellungen ändert sich nichts.

### Home-Assistant-Tool ohne n8n
- [ ] AK-18: Angenommen Home Assistant ist konfiguriert, wenn die Tool-Liste gebildet wird, dann enthält sie das Tool `home_assistant` mit demselben Namen, derselben Beschreibung und demselben Parameter (`command`) wie bisher, ohne dass eine n8n-Webhook-Adresse nötig ist.
- [ ] AK-19: Angenommen ein Nutzer mit Steuerungsrecht für die Domäne, wenn das LLM `home_assistant` mit einem Befehlstext aufruft, den der Intent-Abgleich mit mindestens der Schwelle des Schnellpfads erkennt (z. B. „Wohnzimmerlicht einschalten“), dann sendet das Tool den passenden Dienstaufruf an Home Assistant (gemockt), und das Ergebnis nennt Gerät und Aktion.
- [ ] AK-20: Angenommen ein Nutzer ohne Steuerungsrecht für Domäne, Bereich oder Gerät, wenn er per `home_assistant` einen Befehl dafür auslöst, dann wird Home Assistant nicht aufgerufen, das Ergebnis nennt das Gerät und die fehlende Berechtigung, und die Prüfung läuft über `alice.check_ha_permission`.
- [ ] AK-21: Angenommen ein Befehlstext mit mehreren Teilen („Licht an und Heizung aus“), von denen ein Teil erlaubt und ein Teil nicht erlaubt ist, wenn das Tool ihn ausführt, dann wird der erlaubte Teil ausgeführt, der nicht erlaubte nicht, und das Ergebnis meldet beides getrennt.
- [ ] AK-22: Angenommen der Intent-Abgleich erkennt den Befehl nicht (unter der Schwelle), wenn das Tool ihn ausführt, dann erfolgt keine Aktion, das Ergebnis sagt „nicht erkannt“, und das LLM antwortet dem Nutzer entsprechend.
- [ ] AK-23: Angenommen der Befehl betrifft eine bestätigungspflichtige Domäne (Schloss, Alarmanlage), wenn das Tool ihn ausführt, dann wird er nicht ausgeführt, und das Ergebnis nennt die Bestätigungspflicht (wie im Schnellpfad).
- [ ] AK-24: Angenommen Home Assistant ist nicht erreichbar oder antwortet mit Fehler, wenn das Tool aufgerufen wird, dann liefert es ein Fehlerergebnis, die Anfrage endet mit einer Antwort, und es gibt keinen Absturz.
- [ ] AK-25: Angenommen der Chat-Dienst, wenn er die Tools ausführt, dann ruft er keinen n8n-Webhook für Home Assistant mehr auf; die Einstellung `N8N_TOOL_HA_URL` entfällt aus Code und `.env.example`. Der Schnellpfad ist unverändert, seine bestehenden Tests bleiben grün.

### Antwortregeln für Dokumente, Mails, Wiki
- [ ] AK-26: Angenommen ein Nutzer mit Archivzugriff, wenn die Anfrage an das LLM gebaut wird, dann enthält der System-Prompt die Regeln: Aussagen zu Dokumenten, Mails, Bildern und Wiki nur aus Tool-Ergebnissen, nie raten; die Quelle (Titel des Dokuments, der Mail oder der Wiki-Seite) im Antworttext nennen; Summen und Beträge über die exakten Abfragen holen, nicht selbst rechnen; bei gekürztem Ergebnis keine Vollständigkeit behaupten. Die Regeln folgen der Sprache des Nutzers.
- [ ] AK-27: Angenommen ein Nutzer ohne Archivzugriff, wenn die Anfrage an das LLM gebaut wird, dann enthält der Prompt diese Regeln nicht und die Ablehnung verhält sich wie bisher.

### Aufräumen nach dem Spike
- [ ] AK-28: Angenommen die Entscheidung für Weg A, wenn diese Spec umgesetzt ist, dann ist `alice-agent-pai` aus dem Repo entfernt (Verzeichnis, Eintrag in Makefile und README, Einträge in Test-Skripten und Prüfungen), und die Tests der übrigen Dienste sind grün.
- [ ] AK-29: Angenommen das Mess-Skript `alice-agent-eval`, wenn es nach dem Aufräumen läuft, dann misst es nur noch den Chat (`alice-chat-stream`): Das Ziel „Prototyp“ ist entfernt, Katalogprüfung, getrennte Inhalts- und Quellenquote, Mittel über mehrere Läufe und die Ergebnisdatei mit Antwort, Tool-Aufrufen und Fehlern funktionieren unverändert, und seine Tests sind grün. Katalog und Ergebnisse bleiben außerhalb des Repos (gitignoriert).
- [ ] AK-30: Angenommen die Deploy-Schritte in `design.md`, wenn der Mensch sie liest, dann nennen sie das Aufräumen auf dem Server: Container, Image und Verzeichnis von `alice-agent-pai`, den Gateway-Client `agent-pai` (Zeile entfernen, Gateway neu starten) und die lokale `.env`.

### Keine Regression
- [ ] AK-31: Angenommen die bisherigen Funktionen (HA-Schnellpfad, Kalender, Listen, Timer, Gedächtnis, Sitzungen, Voice-Anbindung, SSE-Format zur WebApp), wenn diese Spec umgesetzt ist, dann laufen alle bestehenden Tests des Chat-Dienstes unverändert grün, und das SSE-Format (token, thinking, tool_start, tool_end, vision_results, wiki_pages, done) ist unverändert.

### Live-Tests nach Deploy (Mensch)
- [ ] AK-32 (Live-Test nach Deploy): Angenommen der Katalog mit 30 Fragen und die Messbedingungen wie im Spike (Thinking-Modus beider Messungen gleich, LLM-Hintergrunddienste angehalten, Mittel aus 3 Läufen mit `alice-agent-eval`), wenn der Chat nach dem Umbau gemessen wird, dann liegt die Inhaltsquote bei mindestens 90 % (Ausgangswert 93,3 %), die Quellenquote bei mindestens 57,8 % (Ausgangswert 32,2 %, Prototyp 57,8 %) und der Median der Antwortzeit höchstens 20 % über dem Ausgangswert (14,4 s). Die Werte kommen in `design.md`.
- [ ] AK-33 (Live-Test nach Deploy): Angenommen dieselben drei Läufe, wenn die Ergebnisdateien geprüft werden, dann gibt es höchstens eine Antwort mit konkreten Beträgen, Daten oder Zahlen ohne jeden Tool-Aufruf (Ausgangswert: 2 von 90).
- [ ] AK-34 (Live-Test nach Deploy): Angenommen ein Befehl, den der Schnellpfad nicht erkennt, der aber für den Intent-Abgleich deutlich genug ist, wenn der Admin ihn im Chat stellt, dann schaltet das Gerät, und in den Logs steht kein n8n-Aufruf. Für Gäste gibt es keinen WebApp-Test (Gäste nur per Sprache); die Rechteprüfung ist durch AK-20 und AK-21 abgedeckt.

## Edge Cases
- EC-1: Ein Tool-Dienst (z. B. Such-Tools) ist nicht erreichbar → Das Tool liefert ein Fehlerergebnis, die Schleife läuft weiter, die Antwort sagt, dass die Information nicht ermittelt werden konnte; kein Absturz, keine erfundene Antwort.
- EC-2: Mehrere große Ergebnisse in einer Runde, die zusammen das Kontextfenster sprengen → jedes wird nach AK-13 gekürzt; reicht das nicht, greift AK-14.
- EC-3: Die Grenze für Tool-Ergebnisse ist größer als das Kontextfenster zulässt → AK-14 greift, die Anfrage bricht nicht ab.
- EC-4: Das für eine Aufgabe konfigurierte Modell gibt es im Gateway nicht → Fehler des LLM wie jeder andere (Chat: Fehlermeldung; Sitzungstitel: wie heute ohne Titel). Kein stiller Wechsel auf ein anderes Modell.
- EC-5: Das LLM ruft `home_assistant` ohne Befehlstext auf → Fehlerergebnis „Befehl fehlt“, keine Aktion.
- EC-6: Gast oder nicht erkannter Sprecher löst einen HA-Befehl über das Tool aus → es gelten nur seine freigegebenen HA-Funktionen (AK-20); ohne Eintrag in den Rechten keine Aktion.
- EC-7: Der Tool-Name des neuen Eintrags (AK-1) kollidiert mit einem vorhandenen → die Anmeldung scheitert beim Start mit klarer Meldung statt zwei Tools mit demselben Namen.
- EC-8: Die Antwortregeln (AK-26) widersprechen der Kalender-/Listen-Steuerung (Vorlagenantworten ohne LLM-Runde) → die Vorlagenantworten bleiben unverändert, die Regeln gelten nur für LLM-Antworten.
- EC-9: Das Ergebnis eines Tools enthält keine Quelle (z. B. Kalender, Gedächtnis) → die Quellenregel greift nur dort, wo ein Dokument, eine Mail, ein Bild oder eine Wiki-Seite die Aussage trägt.
- EC-10: Ein MCP-Server meldet ein Tool mit ungültiger Parameterbeschreibung → dieses Tool wird ausgelassen und geloggt, die übrigen Tools des Servers bleiben nutzbar.
- EC-11: Ein MCP-Server meldet sehr viele Tools, die Tool-Liste wird für das Kontextfenster zu groß → Abhilfe ist die Beschränkung im Eintrag (AK-7); der Chat bricht nicht ab (AK-14).

## Technische Anforderungen
- Kein neuer Container: Die Änderungen liegen im bestehenden Chat-Dienst `alice-chat-stream`; das SSE-Format und die WebApp bleiben unverändert.
- Alle neuen Einstellungen (Rundenzahl, Grenze für Tool-Ergebnisse, Modell je Aufgabe) kommen aus Umgebungsvariablen mit Standardwerten, die das heutige Verhalten ergeben, und stehen mit Platzhaltern in der `.env.example`.
- Keine Schema-Migration.
- Die Factory testet mit einem Fake-LLM (mit steuerbarem Kontext-Überlauf), gemockten Tool-Diensten und gemocktem Home Assistant; das Verhalten des produktiven LLM und der Antwortqualität prüft nur der Mensch (AK-32 bis AK-34).
- MCP-Server werden über das Netzwerk angebunden (HTTP-Transport des MCP-Standards). Die Factory testet mit einem Fake-MCP-Server.
- Die Rechteprüfung des HA-Tools nutzt die vorhandene Funktion `alice.check_ha_permission`.

## Offene Fragen
- [ ] Rechteprüfung im HA-Schnellpfad: Zuerst live prüfen, ob die Lücke real ist, dann als eigenen Roadmap-Eintrag aufnehmen (nicht blockierend für diese Spec).

## Product Decisions
- **PROJ-134 wird in drei Specs geteilt** (Fundament, Planung und Sub-Agents = PROJ-148, Ausführungsprotokoll = PROJ-149): Die Planung berührt den Kern mit hohem Risiko für Voice und HA und soll das Fundament nicht blockieren; das Protokoll braucht eine Schema-Migration und Regeln für private Daten (2026-12-07).
- **MCP-Anbindung gehört ins Fundament, Home Assistant über MCP wird eigene Spec (PROJ-150):** Tools und MCP-Server sollen gleich einfach einzubinden sein; Sensorabfragen, Verlauf und Automationen über einen HA-MCP sind eine neue Funktion mit eigenen Rechte- und Bestätigungsfragen (2026-12-07).
- **Der HA-Schnellpfad bleibt, MCP kommt zusätzlich:** Ein MCP-Ersatz für den Schnellpfad wurde früher erprobt und verworfen. Das HA-Tool ohne n8n bleibt in dieser Spec (2026-12-07).
- **MCP-Server ohne Rollenangabe nur für `admin`:** Ein fremder Server kann private Daten lesen oder Geräte steuern; freigegeben wird bewusst (2026-12-07).
- **Weg A statt neuem Framework:** Pydantic AI hatte in der Messung dieselbe Inhaltsquote (92,2 % gegen 93,3 %), Weg A kostet ca. 900 Zeilen weniger und berührt den produktiven Kern nur einmal (PROJ-133, 2026-12-07).
- **HA-Tool bleibt und nutzt die Logik des Schnellpfads** (Intent-Abgleich, direkter HA-Aufruf), mit Rechteprüfung je Aktion über `alice.check_ha_permission`: Kein n8n mehr, kein Funktionsverlust, kein Umbau auf frei gewählte Parameter (2026-12-07).
- **Rechteprüfung des Schnellpfads nicht in dieser Spec:** Er soll sich nicht ändern (PRD: keine Regression, gleiche Antwortzeit); die Lücke wird erst live bestätigt (2026-12-07).
- **Antwortregeln in dieser Spec statt in PROJ-148:** Die bessere Quellenquote des Prototyps (57,8 % gegen 32,2 %) kam aus seinem Prompt („Quelle immer nennen“, „rate nie“, „Summen über die exakten Abfragen“). Das PRD-Ziel verlangt ≥ 80 % korrekt mit Quelle; die Regeln sind billig und werden mit dem Katalog gemessen (2026-12-07).
- **Messziele aus den Messwerten des Spikes:** Inhalt ≥ 90 % (Ausgangswert 93,3 %), Quelle ≥ 57,8 % (Wert des Prototyps), Antwortzeit höchstens 20 % über 14,4 s, ≤ 1 Antwort ohne Tool-Aufruf mit erfundenen Zahlen (2 von 90). Das PRD-Ziel ≥ 80 % mit Quelle wird erst mit PROJ-148 erwartet (2026-12-07).
- **Rundenlimit bleibt bei 4:** Mit 4 Runden erreichte der Chat 93,3 %; das Limit wird nur konfigurierbar, nicht erhöht (2026-12-07).
- **Hinweis zu gekürzten Ergebnissen kommt als fester Text, nicht vom LLM:** Das LLM behauptete im Spike trotz Kürzung teils Vollständigkeit; ein fester Hinweis ist testbar (2026-12-07).
- **Prototyp raus, Mess-Skript bleibt:** Der Katalog dient als Regressionsmessung für PROJ-134 und PROJ-148 (2026-12-07).
