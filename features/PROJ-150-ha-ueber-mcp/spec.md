# PROJ-150: Home Assistant über MCP — Sensoren, Verlauf, Automationen

**Erstellt:** 2026-12-18
**Phase:** 4.4

<!-- Der Status steht nur in features/INDEX.md. Diese Datei schreibt nur der Mensch (/write-spec, /refine). -->

Der Chat bekommt über einen Home-Assistant-MCP-Server neue Fähigkeiten, die der HA-Schnellpfad und das Tool `home_assistant` nicht haben: Zustände und Sensorwerte abfragen, historische Sensordaten auswerten und Automationen verwalten. Geräte schalten bleibt wie bisher beim Schnellpfad und beim Tool `home_assistant`. Die Anbindung nutzt die MCP-Registry aus PROJ-134; hier kommen der konkrete Server, die Rechte je Rolle und die erzwungene Bestätigung für Schreibaktionen dazu.

Hintergrund: Der Spike PROJ-82 (2026-09-03) hat gezeigt, dass `ha-mcp` Sensoren, Verlauf und Automationen zuverlässig kann, aber keine Rechte kennt (ein Token = voller HA-Zugriff) und für Sprachsteuerung zu langsam ist. Deshalb bleibt der Schnellpfad, und die Rechte werden in Alice durchgesetzt.

## Abhängigkeiten
- Benötigt: PROJ-134 (Agent-Kern: MCP-Anbindung, Tool-Registry, robuste Tool-Schleife, Kürzung großer Ergebnisse)
- Ersetzt: PROJ-101 (HA-Status-Abfragen per Sprache) — wird mit dieser Spec verworfen
- Wird gebraucht von: PROJ-161 (Historische Sensordaten aus InfluxDB) — nutzt den HA-Verlauf dieser Spec als Fallback
- Berührt: PROJ-153 (Lücken im Schnellpfad) und PROJ-103 (Sprechererkennung) — die Rechte per Sprache hängen von der Sprechererkennung ab, es wird aber nichts an ihnen geändert

## User Stories
- Als Haushaltsmitglied (`haushalt`/`admin`) möchte ich per Chat oder Sprache den Zustand von Sensoren und Geräten erfragen („Wie warm ist es im Wohnzimmer?“, „Ist das Fenster im Büro offen?“), damit ich nicht in die HA-Oberfläche muss.
- Als Haushaltsmitglied möchte ich historische Sensordaten auswerten lassen („Durchschnittstemperatur im Wohnzimmer letzte Woche?“, „Wann war die Haustür zuletzt offen?“), damit ich Verläufe ohne eigene Auswertung verstehe.
- Als Admin möchte ich Automationen im Chat anlegen, ändern, löschen, ein- und ausschalten, damit ich sie nicht von Hand in HA bauen muss.
- Als Admin möchte ich vor jeder Schreibaktion eine lesbare Vorschau sehen und sie ausdrücklich bestätigen, damit nichts ohne mein Wissen in meinem Smart Home geändert wird.
- Als Betreiber möchte ich, dass nur die freigegebenen Funktionen des HA-MCP-Servers erreichbar sind und die Rechte in Alice durchgesetzt werden, damit das Token mit vollem HA-Zugriff keine weiteren Türen öffnet.

## Außerhalb des Umfangs
- Geräte schalten und steuern über MCP: bleibt beim HA-Schnellpfad und dem Tool `home_assistant` (PROJ-134). Der MCP-Server wird dafür nicht freigegeben
- Dashboards (lesen oder ändern), Dateien/YAML-Konfiguration, Add-ons, Integrationen und alle übrigen Tools des HA-MCP-Servers
- Änderungen am Schnellpfad, an der Sprechererkennung und an der Rechteprüfung im Schnellpfad (PROJ-153, PROJ-103)
- Gäste und nicht erkannte Sprecher: keine MCP-Funktionen, auch nicht lesend
- Filterung lesbarer Entitäten nach `alice.permissions_home_assistant`: nicht nötig, solange nur `admin` und `haushalt` Zugriff haben; bei weiteren Rollen eigenes Feature
- Schreibaktionen per Sprache, auch nicht für den Admin
- Proaktive Hinweise aus Sensorwerten oder Automationen (z. B. Benachrichtigungen)
- Rückgängig-Funktion für geänderte oder gelöschte Automationen; die Vorschau zeigt den alten Stand, wiederherstellen muss der Admin von Hand
- Historische Sensordaten aus InfluxDB und deren Vorrang vor dem HA-Verlauf (PROJ-161); diese Spec nutzt nur den Verlauf und die Statistik von Home Assistant
- Ausführungsprotokoll mit Admin-Ansicht (PROJ-149); hier nur ein Log-Eintrag je Schreibaktion
- Änderungen an der WebApp (Vorschau und Bestätigung laufen als normale Chat-Nachrichten)

## Akzeptanzkriterien

### Anbindung und Auswahl der Funktionen
- [ ] AK-1: Angenommen der HA-MCP-Server ist über die MCP-Konfiguration aus PROJ-134 angemeldet (Adresse und Token aus Umgebungsvariablen), wenn ein Nutzer mit Recht eine Anfrage stellt, dann stehen genau die freigegebenen Tools (Zustand lesen, Verlauf/Statistik lesen, Automationen auflisten und lesen, Automationen anlegen/ändern/löschen/ein- und ausschalten) in seiner Tool-Liste. Alle übrigen Tools des Servers (Dashboards, Dateien, Gerätesteuerung u. a.) sind weder sichtbar noch aufrufbar (Fake-MCP-Server mit beiden Gruppen).
- [ ] AK-2: Angenommen das LLM nennt ein nicht freigegebenes Tool des HA-MCP-Servers, wenn die Tool-Schleife es ausführt, dann wird der Server nicht erreicht und das LLM bekommt ein Ergebnis mit Fehlerhinweis; die Anfrage endet mit einer Antwort.
- [ ] AK-3: Angenommen die Anfrage verlangt ein Gerät zu schalten („Mach das Licht an“), wenn das LLM Tools wählt, dann steht dafür nur das Tool `home_assistant` zur Verfügung, kein MCP-Tool schaltet Geräte. Der Schnellpfad und `home_assistant` verhalten sich unverändert (bestehende Tests grün).
- [ ] AK-4: Angenommen der Token und die Adresse des Servers, wenn der Dienst läuft, dann stehen sie nur in Umgebungsvariablen bzw. `.env` (Platzhalter in `.env.example`), nie im Repo, in Tool-Ergebnissen, im Chat-Stream oder im Log.

### Rechte je Rolle
- [ ] AK-5: Angenommen ein Nutzer der Rolle `haushalt` oder `admin`, wenn die Tool-Liste gebildet wird, dann enthält sie die lesenden Tools (Zustand, Verlauf/Statistik, Automationen auflisten und lesen).
- [ ] AK-6: Angenommen ein Nutzer der Rolle `haushalt`, wenn die Tool-Liste gebildet wird oder das LLM ein schreibendes Tool (anlegen, ändern, löschen, ein-/ausschalten) aufruft, dann ist das Tool nicht in der Liste und der Aufruf wird abgelehnt, ohne den Server zu erreichen. Verlangt der Nutzer eine Automation, sagt Alice, dass das nur der Admin darf.
- [ ] AK-7: Angenommen ein Gast oder ein nicht erkannter Sprecher, wenn die Tool-Liste gebildet wird oder das LLM ein Tool des HA-MCP-Servers aufruft, dann ist keines davon sichtbar und der Aufruf wird abgelehnt, ohne den Server zu erreichen.
- [ ] AK-8: Angenommen die Anfrage kommt per Sprache (`source=esphome:…`) von einem erkannten Admin, wenn das LLM ein schreibendes Tool aufrufen will, dann ist es nicht in der Liste, und Alice verweist kurz, ohne Markdown, auf die WebApp. Lesende Tools sind per Sprache für `admin` und `haushalt` verfügbar.

### Zustände und Sensoren lesen
- [ ] AK-9: Angenommen ein Nutzer mit Recht fragt nach dem Wert eines Sensors oder Gerätezustands, wenn das LLM das lesende Tool aufruft, dann nennt die Antwort Wert, Einheit und Gerätenamen aus dem Tool-Ergebnis; sie erfindet nichts (Fake-MCP-Server liefert den Wert, der Test prüft, dass er in der Antwort steht).
- [ ] AK-10: Angenommen die Frage ist mehrdeutig („Wie warm ist es?“ mit Sensoren in mehreren Räumen), wenn das LLM keinen eindeutigen Sensor findet, dann nennt die Antwort die gefundenen Kandidaten oder fragt nach, statt einen zu raten.
- [ ] AK-11: Angenommen die Entität gibt es nicht oder sie hat den Zustand „nicht verfügbar“, wenn danach gefragt wird, dann sagt die Antwort das ausdrücklich und nennt keinen Wert.
- [ ] AK-12: Angenommen der System-Prompt für Nutzer mit Recht, wenn die Anfrage an das LLM gebaut wird, dann enthält er die Regeln: Werte und Zustände nur aus Tool-Ergebnissen, nie raten; Einheit und Zeitpunkt der Messung nennen, wenn das Ergebnis sie enthält. Nutzer ohne Recht bekommen diese Regeln nicht. Die Regeln folgen der Sprache des Nutzers.

### Verlauf auswerten
- [ ] AK-13: Angenommen eine Frage nach Mittel-, Minimal-, Maximal- oder Summenwert eines Zeitraums, wenn das LLM antwortet, dann stammen die Kennzahlen aus dem Tool-Ergebnis (Statistik bzw. Verlauf von HA), und der System-Prompt verbietet dem LLM, sie aus Rohdaten selbst zu berechnen. Die Antwort nennt Zeitraum und Einheit.
- [ ] AK-14: Angenommen ein Verlaufsergebnis ist größer als die Grenze aus PROJ-134, wenn es an das LLM übergeben wird, dann ist es gekürzt, die Anfrage bricht nicht ab, und die Antwort enthält den festen Hinweis, dass sie unvollständig ist.
- [ ] AK-15: Angenommen es gibt im gefragten Zeitraum keine Daten, wenn danach gefragt wird, dann sagt die Antwort, dass keine Daten vorliegen, und nennt keine Zahl.

### Automationen lesen
- [ ] AK-16: Angenommen ein Nutzer mit Recht fragt nach vorhandenen Automationen („Welche Automationen gibt es für das Licht im Flur?“), wenn das LLM die lesenden Tools aufruft, dann nennt die Antwort Name, Zustand (an/aus) und eine kurze Beschreibung von Auslöser und Aktion in der Sprache des Nutzers.

### Automationen schreiben (nur admin, erzwungene Bestätigung)
- [ ] AK-17: Angenommen ein Admin bittet im Chat, eine Automation anzulegen, wenn das LLM das Tool zum Anlegen aufruft, dann wird beim ersten Aufruf nichts an Home Assistant gesendet; das Ergebnis ist eine lesbare Vorschau (Name, Auslöser, Bedingungen, Aktionen) in der Sprache des Nutzers mit der Aufforderung, zu bestätigen. Der Vorschlag wird für diese Sitzung gemerkt.
- [ ] AK-18: Angenommen ein gemerkter Vorschlag und der Admin bestätigt in der nächsten Nachricht ausdrücklich, wenn das LLM denselben Aufruf wiederholt, dann wird die Automation an Home Assistant gesendet (Fake-MCP-Server prüft Inhalt) und die Antwort bestätigt das Anlegen mit Name.
- [ ] AK-19: Angenommen ein gemerkter Vorschlag, wenn das LLM den Aufruf mit anderem Inhalt wiederholt als in der Vorschau, dann wird nichts gesendet; es entsteht eine neue Vorschau und eine neue Bestätigung ist nötig.
- [ ] AK-20: Angenommen ein gemerkter Vorschlag, wenn der Admin nicht bestätigt (Ablehnung, anderes Thema) oder wenn mehr als 10 Minuten vergehen oder die Sitzung wechselt, dann verfällt der Vorschlag und es wird nichts gesendet. Ein Aufruf ohne gültigen Vorschlag erzeugt nur eine neue Vorschau.
- [ ] AK-21: Angenommen das LLM ruft ein schreibendes Tool im selben Zug auf, in dem die Vorschau erzeugt wurde (ohne dass der Nutzer dazwischen geantwortet hat), wenn die Tool-Schleife es ausführt, dann wird nichts gesendet. Die Bestätigung muss eine eigene Nachricht des Nutzers sein.
- [ ] AK-22: Angenommen der Admin bittet, eine bestehende Automation zu ändern, zu löschen oder ein- bzw. auszuschalten, wenn das LLM das Tool aufruft, dann gilt derselbe Ablauf (Vorschau, Bestätigung, Ausführung). Die Vorschau zeigt bei Ändern den alten und den neuen Stand, bei Löschen den vollständigen alten Stand, bei Ein-/Ausschalten Name und neuen Zustand.
- [ ] AK-23: Angenommen die genannte Automation gibt es nicht oder der Name passt auf mehrere, wenn der Admin ändern, löschen oder umschalten will, dann wird nichts gesendet; Alice nennt die Kandidaten oder sagt, dass sie nicht gefunden wurde.
- [ ] AK-24: Angenommen eine ausgeführte Schreibaktion, wenn sie abgeschlossen ist, dann steht im Log ein Eintrag mit Nutzer, Art der Aktion und Name der Automation, ohne Token und ohne vollständigen Inhalt.
- [ ] AK-25: Angenommen der System-Prompt für den Admin, wenn die Anfrage gebaut wird, dann enthält er die Regel: Schreibaktionen erst nach der Vorschau und ausdrücklichen Bestätigung ausführen, nie behaupten, etwas angelegt oder geändert zu haben, wenn das Tool es nicht gemeldet hat. Die Regel ersetzt nicht die Erzwingung aus AK-17 bis AK-21.

### Fehler und Ausfälle
- [ ] AK-26: Angenommen der HA-MCP-Server oder Home Assistant ist nicht erreichbar oder antwortet mit Fehler, wenn ein Tool aufgerufen wird, dann liefert es ein Fehlerergebnis, alle übrigen Tools und der Chat funktionieren, die Antwort sagt, dass die Information nicht ermittelt oder die Aktion nicht ausgeführt werden konnte, und es gibt einen Log-Eintrag. Sobald der Server wieder erreichbar ist, sind die Tools ohne Neustart des Chat-Dienstes zurück (PROJ-134 AK-9).
- [ ] AK-27: Angenommen das Anlegen oder Ändern schlägt in Home Assistant fehl (z. B. ungültige Automation), wenn die bestätigte Aktion ausgeführt wird, dann nennt die Antwort die Fehlermeldung von HA verständlich und behauptet kein Gelingen; der Vorschlag ist verbraucht.
- [ ] AK-28: Angenommen eine Sprachanfrage, wenn eine der obigen Regeln greift (keine Daten, nicht erreichbar, mehrdeutig, Schreibaktion nur in der WebApp), dann ist die Antwort kurz und ohne Markdown und wird wie die übrige Antwort gesprochen.

### Keine Regression
- [ ] AK-29: Angenommen die bisherigen Funktionen (HA-Schnellpfad, Tool `home_assistant`, Kalender, Listen, Timer, Gedächtnis, Dokumente/Mail/Wiki-Tools, SSE-Format), wenn diese Spec umgesetzt ist, dann laufen alle bestehenden Tests des Chat-Dienstes unverändert grün. Ist der HA-MCP-Server nicht konfiguriert, ändert sich nichts.

### Live-Tests nach Deploy (Mensch)
- [ ] AK-30 (Live-Test nach Deploy): Angenommen der Admin im Chat, wenn er nach dem Wert eines echten Sensors fragt („Wie warm ist es im Wohnzimmer?“), dann stimmt die Antwort mit der HA-Oberfläche überein; dasselbe per Sprache für ein erkanntes Haushaltsmitglied.
- [ ] AK-31 (Live-Test nach Deploy): Angenommen der Admin im Chat, wenn er die Durchschnittstemperatur eines Raums für die letzte Woche erfragt, dann stimmt der Wert mit der Statistik in HA überein.
- [ ] AK-32 (Live-Test nach Deploy): Angenommen der Admin im Chat, wenn er eine einfache Test-Automation anlegen lässt, bestätigt und sie in HA prüft, dann existiert sie mit dem Inhalt der Vorschau; Ausschalten, Ändern und Löschen derselben Automation funktionieren mit Vorschau und Bestätigung. Das echte Ergebnis (Zeit bis zur Antwort per Sprache bei Lesefragen) wird in `design.md` festgehalten.
- [ ] AK-33 (Live-Test nach Deploy): Angenommen ein Haushaltsmitglied (`haushalt`) im Chat, wenn es eine Automation verlangt, dann lehnt Alice ab und Home Assistant bleibt unverändert. Für Gäste gibt es keinen WebApp-Test (Gäste nur per Sprache); ihre Ablehnung ist durch AK-7 abgedeckt.

## Edge Cases
- EC-1: Der Admin bestätigt, aber zwischen Vorschau und Bestätigung wurde die Automation in HA anderweitig geändert → Änderungen und Löschen prüfen vor dem Ausführen den Stand; weicht er von der Vorschau ab, wird nichts gesendet und eine neue Vorschau erzeugt.
- EC-2: Der Admin schickt zwei Anfragen kurz hintereinander (zwei Vorschläge in einer Sitzung) → Es gilt nur der letzte Vorschlag; eine Bestätigung bezieht sich immer auf ihn.
- EC-3: Die Bestätigung kommt in einer anderen Sitzung oder von einem anderen Nutzer → kein gültiger Vorschlag, nichts wird gesendet.
- EC-4: Die Frage betrifft eine Automation, die der Admin „sofort ausführen“ will → Auslösen einer Automation ist nicht Teil der freigegebenen Tools; Alice sagt, dass sie das nicht kann.
- EC-5: Eine Automation, die der Admin beschreibt, würde ein Schloss oder eine Alarmanlage steuern → Die Vorschau weist ausdrücklich darauf hin; Anlegen bleibt möglich, da der Admin sie bestätigt.
- EC-6: Der Admin wünscht eine Automation, die zu allgemein beschrieben ist („Mach das Licht schön“) → Alice fragt nach fehlenden Angaben, statt eine Vorschau zu raten.
- EC-7: Sehr viele Automationen oder Entitäten im Ergebnis → Kürzung nach PROJ-134, die Antwort nennt die Unvollständigkeit; Abhilfe ist eine genauere Frage.
- EC-8: Ein Sensor liefert einen Zustand ohne Einheit oder mit Text („on“, „unknown“) → die Antwort gibt ihn so wieder, ohne Einheit zu erfinden.
- EC-9: Ein Haushaltsmitglied fragt per Sprache, wird aber nicht sicher erkannt → es gilt wie bisher der nicht erkannte Sprecher: keine MCP-Funktionen (AK-7).
- EC-10: Eine Lese-Anfrage und das Schalten in einem Satz („Wie warm ist es, und mach das Licht an“) → beide Teile laufen über ihr jeweiliges Tool; scheitert eins, wird das Ergebnis getrennt gemeldet.

## Technische Anforderungen
- Kein Ersatz des Schnellpfads. Die Anbindung nutzt die MCP-Registry aus PROJ-134 (HTTP-Transport), der Server läuft als eigener Dienst im Compose-Stack. Anpassungen am Kern von `alice-chat-stream` sind nur nötig für: Freigabeliste je Server, Rollen je Tool-Gruppe (lesen: `admin` und `haushalt`; schreiben: `admin`) und die erzwungene Bestätigung (AK-17 bis AK-22).
- Der Server bekommt ein eigenes HA-Token nur für diesen Zweck (so lange wie möglich eng gefasst; HA kennt kein granulares Scoping). Das Token liegt nur in der `.env`.
- Die Bestätigung wird vom System erzwungen, nicht vom LLM; die Prompt-Regel (AK-25) ist nur zusätzlich.
- Die Factory testet mit einem Fake-MCP-Server (freigegebene und nicht freigegebene Tools, steuerbare Fehler), Fake-LLM und gemockter Rollen-/Sitzungsprüfung; echtes Home Assistant und das produktive LLM prüft nur der Mensch (AK-30 bis AK-33).
- Keine Schema-Migration vorgesehen; der gemerkte Vorschlag ist kurzlebig (10 Minuten, an Sitzung und Nutzer gebunden).
- Neue Einstellungen (Adresse, Token, Freigabeliste, Gültigkeit des Vorschlags) kommen aus Umgebungsvariablen oder der MCP-Konfiguration mit Platzhaltern in der `.env.example`.
- Alle Nutzertexte (Vorschau, Hinweise, Fehler) folgen der Sprache des Nutzers (i18n).

## Offene Fragen
- [ ] Welche Betriebsart von `ha-mcp` (Docker, HTTP-Transport) die freigegebenen Tools vollständig abdeckt, klärt die Factory in `design.md`; der Spike PROJ-82 hat sie im Docker-Modus bestätigt. Nicht blockierend.

## Product Decisions
- **Rechte:** Lesen (Zustände, Verlauf, Automationen auflisten) für `admin` und `haushalt`, Schreiben von Automationen nur für `admin`; Gäste und nicht erkannte Sprecher nichts. Ein reiner Admin-Zugriff wäre nicht zielführend, weil beide Haushaltsmitglieder Sensoren abfragen wollen (2026-12-18).
- **Alle Entitäten lesbar:** Da nur `admin` und `haushalt` Zugriff haben, keine Filterung nach `alice.permissions_home_assistant` (2026-12-18).
- **Funktionsumfang:** Lesen sowie Anlegen, Ändern, Löschen, Ein-/Ausschalten von Automationen; kein Auslösen, keine Dashboards, keine Dateien, keine Gerätesteuerung (Gerätesteuerung bleibt beim Schnellpfad und `home_assistant`) (2026-12-18).
- **Bestätigung vom System erzwungen:** Vorschau im Chat, Ausführung erst nach ausdrücklicher Bestätigung in einer eigenen Nachricht; ein Prompt allein ist nicht verlässlich und nicht testbar (2026-12-18).
- **Schreiben nur in der WebApp:** Per Sprache sind nur lesende Tools verfügbar, da die Sprechererkennung unsicher ist (PROJ-103) und eine gesprochene Vorschau schwer zu prüfen ist (2026-12-18).
- **Verlauf über Aggregate von HA:** Das LLM rechnet nicht selbst, analog zur Regel für Beträge im Archiv (2026-12-18).
- **PROJ-101 verworfen:** Zustandsfragen laufen jetzt über die MCP-Lesetools (2026-12-18).
- **InfluxDB als eigene Spec (PROJ-161):** Die genaueren Messreihen aus InfluxDB 2 sind eine eigene Datenquelle mit eigenem Zugang und eigener Zuordnung von Sensoren; diese Spec befasst sich nur mit dem HA-MCP-Server. Der HA-Verlauf bleibt hier, weil er für PROJ-161 der Fallback ist (2026-12-18).
- **Vorschlag verfällt nach 10 Minuten** (Annahme der Spec; änderbar mit `/refine`) (2026-12-18).
