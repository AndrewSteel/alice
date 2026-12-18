# PROJ-135: Agent-Schritte im Chat sichtbar — aufklappbare Tool-Schritte und Kennzeichnung bei Cloud-Nutzung

**Erstellt:** 2026-12-18
**Phase:** 4.4

<!-- Der Status steht nur in features/INDEX.md. Diese Datei schreibt nur der Mensch (/write-spec, /refine). -->

Ausgangslage: Die WebApp zeigt heute für jeden Tool-Aufruf eine kompakte Zeile (Statustext, Spinner/Haken/Warnung) und darunter eine kurze Zusammenfassung aus `tool_end`. Nicht sichtbar ist, *womit* gesucht wurde (Suchbegriff, Zeitraum, weitere Argumente), wie lange ein Schritt dauerte und ob Daten an einen Cloud-Dienst gingen. Die Zusammenfassungen sind fest auf Deutsch. Nach dem Neuladen einer Sitzung erscheinen Tool-Ergebnisse nur als einfache erledigte Zeilen ohne Details. Der ursprünglich geplante Plan-Teil entfällt, weil PROJ-148 verworfen ist.

## Abhängigkeiten
- Benötigt: PROJ-134 (Agent-Kern): Tool-Registry, MCP-Anbindung, Tool-Schleife und SSE-Stream in `alice-agent`
- Wird gebraucht von: PROJ-136 (Cloud-Recherche): markiert sein Tool als Cloud-Tool und bekommt die Kennzeichnung dadurch ohne Änderung an WebApp oder Kern

## User Stories
- Als Haushaltsmitglied (`haushalt`/`admin`) möchte ich bei jedem Schritt des Agenten nachsehen können, mit welchem Suchbegriff und welchen Angaben ein Werkzeug aufgerufen wurde, damit ich verstehe, wie eine Antwort zustande kam, und eine schlechte Antwort selbst einordnen kann.
- Als Haushaltsmitglied möchte ich sehen, wie lange jeder Schritt gedauert hat, damit ich erkenne, wo eine Antwort Zeit verliert.
- Als Haushaltsmitglied möchte ich sofort erkennen, wenn eine Antwort Daten an einen Cloud-Dienst geschickt oder Ergebnisse aus der Cloud genutzt hat, damit ich weiß, dass nicht alles lokal geblieben ist.
- Als Haushaltsmitglied möchte ich, dass die Schritte nach Fertigstellung der Antwort zusammengefasst werden, damit der Chat übersichtlich bleibt.
- Als Haushaltsmitglied möchte ich die Schritte einer Sitzung auch nach dem Neuladen oder in einer per Sprache geführten Sitzung sehen.
- Als Haushaltsmitglied mit anderer Spracheinstellung möchte ich alle Schritt-Texte in meiner Sprache lesen.
- Als Entwickler möchte ich ein Tool oder einen MCP-Server mit einer einzigen Angabe als Cloud-Tool markieren können, damit die Kennzeichnung ohne Änderung an WebApp oder Kern entsteht.

## Außerhalb des Umfangs
- Plan-Schritt, Teilaufgaben, Sub-Agents (PROJ-148, verworfen)
- Warnung oder Bestätigung *vor* dem Senden an einen Cloud-Dienst
- Gesprochene Kennzeichnung von Cloud-Nutzung bei Sprach-Anfragen (entscheidet PROJ-136); am Voice-Verhalten ändert sich nichts
- Ein echtes Cloud-Tool und Cloud-Zugang (PROJ-136, PROJ-137); hier nur die Markierung, geprüft mit einem Test-Tool
- Ausführungsprotokoll mit vollem Kontext, vollständigen Tool-Ergebnissen und Admin-Ansicht über alle Nutzer (PROJ-149)
- Anzeige der vollständigen Tool-Ergebnisse (Rohdaten) im Chat
- Nachträgliches Ergänzen von Schritt-Details für Sitzungen von vor diesem Feature
- Änderungen an den Thinking-Blöcken
- Änderungen an Tool-Auswahl, Tool-Schleife, Antwortinhalt oder Antwortzeit des LLM-Pfads
- Gast-Konten in der WebApp (Gäste nur per Sprache)

## Akzeptanzkriterien

### Schritt-Details
- [ ] AK-1: Angenommen eine Anfrage, bei der das LLM ein Tool aufruft, wenn der Schritt in der WebApp erscheint, dann ist er weiterhin eine kompakte Zeile (Statustext und Status-Symbol wie bisher) und lässt sich per Klick oder Tastatur (Enter/Leertaste) aufklappen und wieder zuklappen.
- [ ] AK-2: Angenommen ein aufgeklappter, abgeschlossener Schritt, wenn er angezeigt wird, dann zeigt er: Name des Werkzeugs in lesbarer Form, die Argumente des Aufrufs, die Ergebnis-Zusammenfassung und die Dauer des Schritts (z. B. „1,3 s“, Zahlenformat nach Spracheinstellung).
- [ ] AK-3: Angenommen ein Schritt läuft noch, wenn er aufgeklappt wird, dann zeigt er Werkzeug und Argumente sofort; Ergebnis-Zusammenfassung und Dauer erscheinen, sobald der Schritt endet, ohne dass der Nutzer erneut klicken muss.
- [ ] AK-4: Angenommen die Argumente eines Aufrufs, wenn sie angezeigt werden, dann erscheinen sie als lesbare Liste „Feld: Wert“, nicht als rohes JSON. Listen werden als kommagetrennte Werte gezeigt, verschachtelte Objekte als eingerückte Unterliste.
- [ ] AK-5: Angenommen ein eigenes Tool von `alice-agent`, wenn seine Argumente angezeigt werden, dann kommen die Feldnamen übersetzt aus der i18n-Schicht (z. B. `query` → „Suchbegriff“ / „Search term“). Fehlt für ein Feld eine Übersetzung, erscheint der Feldname unverändert.
- [ ] AK-6: Angenommen ein Tool eines MCP-Servers, wenn seine Argumente angezeigt werden, dann erscheinen die Feldnamen unverändert, wie der Server sie meldet.
- [ ] AK-7: Angenommen ein Argumentwert ist länger als 200 Zeichen, wenn er angezeigt wird, dann ist er nach 200 Zeichen gekürzt und als gekürzt erkennbar (z. B. „…“). Ein Wert mit genau 200 Zeichen wird nicht gekürzt.
- [ ] AK-8: Angenommen ein Argument, dessen Feldname auf Zugangsdaten hinweist (mindestens: enthält `token`, `password`, `passwort`, `secret`, `api_key`, `apikey`, `authorization`, `credential`, ohne Beachtung der Groß-/Kleinschreibung), wenn der Schritt angezeigt oder gespeichert wird, dann erscheint der Wert nicht, sondern ein fester Platzhalter (z. B. „verborgen“ / „hidden“). Der Wert steht weder im Stream noch in der Datenbank.
- [ ] AK-9: Angenommen ein Argumentwert sieht nach Zugangsdaten aus (mindestens: beginnt mit `Bearer `, ist ein JWT mit drei Base64-Teilen, oder entspricht dem Wert einer konfigurierten Zugangs-Umgebungsvariable des Agenten), wenn der Schritt angezeigt oder gespeichert wird, dann wird er wie in AK-8 ersetzt.
- [ ] AK-10: Angenommen ein Schritt schlägt fehl (Fehler, Zeitüberschreitung, Werkzeug nicht verfügbar), wenn er aufgeklappt wird, dann zeigt er statt der Ergebnis-Zusammenfassung einen Fehlertext in der Sprache des Nutzers und die Dauer bis zum Fehler; die eingeklappte Zeile zeigt das Warnsymbol wie bisher.
- [ ] AK-11: Angenommen ein Tool-Aufruf ohne Argumente, wenn der Schritt aufgeklappt wird, dann fehlt der Argument-Bereich oder er zeigt „keine Angaben“ / „no arguments“; es gibt keinen leeren Kasten und keinen Fehler.

### Sprache
- [ ] AK-12: Angenommen die Spracheinstellung des Nutzers ist Englisch, wenn eine Anfrage mit Tool-Aufrufen läuft und danach abgeschlossen ist, dann sind Statustext, Ergebnis-Zusammenfassung (z. B. „3 documents found“), Fehlertext, Feldnamen eigener Tools, Dauer-Angabe, Sammelzeile und Cloud-Hinweis auf Englisch. Bei Deutsch entsprechend auf Deutsch.
- [ ] AK-13: Angenommen die WebApp, wenn Schritt-Texte angezeigt werden, dann stammen alle festen Texte der WebApp aus der i18n-Schicht; es gibt keine fest eingebauten deutschen oder englischen Texte im Frontend-Code für diese Anzeige.

### Sammelzeile nach Abschluss
- [ ] AK-14: Angenommen eine Anfrage läuft, wenn Tool-Schritte entstehen, dann erscheinen sie einzeln wie bisher, in der Reihenfolge ihres Starts.
- [ ] AK-15: Angenommen eine Anfrage mit mindestens zwei Tool-Schritten ist abgeschlossen (Antwort fertig, `done`), wenn der Chat angezeigt wird, dann sind ihre Schritte zu einer Sammelzeile zusammengefasst, die Anzahl und Gesamtdauer nennt (z. B. „3 Schritte · 4,2 s“ / „3 steps · 4.2 s“). Gesamtdauer ist die Zeit vom Start des ersten bis zum Ende des letzten Schritts.
- [ ] AK-16: Angenommen eine Sammelzeile, wenn der Nutzer sie anklickt (oder per Tastatur auslöst), dann erscheinen die einzelnen Schritte, jeder für sich nach AK-1 aufklappbar; ein weiterer Klick klappt sie wieder zusammen.
- [ ] AK-17: Angenommen eine abgeschlossene Anfrage mit genau einem Tool-Schritt, wenn der Chat angezeigt wird, dann gibt es keine Sammelzeile; der Schritt bleibt direkt sichtbar und aufklappbar.
- [ ] AK-18: Angenommen mindestens ein Schritt einer Sammelzeile ist fehlgeschlagen, wenn die Sammelzeile angezeigt wird, dann zeigt sie das Warnsymbol.
- [ ] AK-19: Angenommen eine Anfrage wird abgebrochen (Stopp-Knopf, Sitzungswechsel) oder endet mit einem Fehler, wenn sie danach angezeigt wird, dann bleiben laufende Schritte nicht mit Spinner stehen (wie bisher als Fehler markiert), und die Zusammenfassung zur Sammelzeile gilt wie bei einer abgeschlossenen Anfrage.

### Cloud-Kennzeichnung
- [ ] AK-20: Angenommen ein Test meldet ein Tool an, dessen Registry-Eintrag es als Cloud-Tool markiert (optional mit Anbieter-Namen), wenn das LLM es aufruft, dann zeigt die eingeklappte Zeile des Schritts ein Cloud-Symbol und „Cloud“; aufgeklappt steht zusätzlich der Anbieter, sofern angegeben. Am Kern der Tool-Schleife und an der WebApp ist dafür nichts tool-spezifisch geändert.
- [ ] AK-21: Angenommen ein MCP-Server, dessen Konfigurationseintrag ihn als Cloud markiert (optional mit Anbieter), wenn eines seiner Tools aufgerufen wird, dann ist der Schritt wie in AK-20 gekennzeichnet (Fake-MCP-Server). Ohne Markierung gelten Tools und MCP-Server als lokal.
- [ ] AK-22: Angenommen in einer Anfrage lief mindestens ein Cloud-Schritt erfolgreich, wenn die Antwort fertig ist, dann steht unter der Antwortblase ein kleiner Hinweis in der Sprache des Nutzers (z. B. „Diese Antwort nutzt Ergebnisse aus der Cloud.“ / „This answer uses results from the cloud.“).
- [ ] AK-23: Angenommen alle Cloud-Schritte einer Anfrage sind fehlgeschlagen, oder es gab keinen Cloud-Schritt, wenn die Antwort fertig ist, dann erscheint der Hinweis aus AK-22 nicht; ein fehlgeschlagener Cloud-Schritt trägt in seiner Zeile trotzdem das Cloud-Symbol.
- [ ] AK-24: Angenommen eine Sammelzeile enthält mindestens einen Cloud-Schritt, wenn sie angezeigt wird, dann trägt sie das Cloud-Symbol.
- [ ] AK-25: Angenommen eine Anfrage nur mit lokalen Tools, wenn sie angezeigt wird, dann gibt es nirgends ein Cloud-Symbol oder einen Cloud-Hinweis.

### HA-Schnellweg
- [ ] AK-26: Angenommen ein Befehl läuft über den HA-Schnellweg (ohne LLM), wenn er in der WebApp angezeigt wird, dann erscheint er als Schritt „Home Assistant (Schnellweg)“ (übersetzt), aufklappbar mit dem erkannten Befehl (Gerät, Aktion, Bereich, soweit erkannt), Ergebnis und Dauer.
- [ ] AK-27: Angenommen der HA-Schnellweg, wenn die Server-Antwortzeit mit und ohne diese Änderung verglichen wird (Test mit gemocktem Home Assistant, Mittel über mindestens 20 Aufrufe), dann ist sie um höchstens 10 ms länger.

### Speichern und Neuladen
- [ ] AK-28: Angenommen eine abgeschlossene Anfrage mit Tool-Schritten, wenn die Sitzung neu geladen wird (Seite neu laden oder Sitzung wechseln und zurück), dann erscheinen dieselben Schritte mit Werkzeug, Argumenten (bereits gekürzt und bereinigt nach AK-7 bis AK-9), Ergebnis-Zusammenfassung, Dauer, Status und Cloud-Kennzeichnung, als Sammelzeile nach AK-15 bzw. Einzelschritt nach AK-17, und der Cloud-Hinweis nach AK-22 steht unter der Antwort.
- [ ] AK-29: Angenommen eine Sitzung wurde per Sprache (Voice PE) geführt, wenn der Nutzer sie in der WebApp öffnet, dann erscheinen ihre Tool-Schritte und Schnellweg-Schritte wie in AK-28.
- [ ] AK-30: Angenommen eine Sitzung von vor diesem Feature (Schritte ohne gespeicherte Details), wenn sie geladen wird, dann wird sie wie bisher angezeigt; solche Schritte sind nicht aufklappbar, es gibt keinen Fehler und keine leeren Detail-Bereiche.
- [ ] AK-31: Angenommen ein beim Neuladen angezeigter Schritt, wenn seine Texte erscheinen, dann folgen sie der aktuellen Spracheinstellung des Nutzers, nicht der zum Zeitpunkt der Anfrage (Ausnahme: Feldnamen von MCP-Tools nach AK-6 und Argumentwerte).

### Rechte und Abgrenzung
- [ ] AK-32: Angenommen Nutzer A und Nutzer B, wenn A seine Sitzungen lädt, dann sieht A nur die Schritte seiner eigenen Anfragen; Schritt-Details einer Sitzung von B sind über die API für A nicht abrufbar (wie die Sitzungen selbst).
- [ ] AK-33: Angenommen `admin` und `haushalt`, wenn sie ihre eigenen Sitzungen ansehen, dann sehen beide dieselben Schritt-Details; es gibt keine zusätzlichen Details nur für `admin`.

### Kompatibilität
- [ ] AK-34: Angenommen die bestehenden Abnehmer des Chat-Streams (`alice-speech-gateway` `chat_client`, `alice-agent-eval`), wenn sie den Stream nach dieser Änderung lesen, dann funktionieren sie unverändert: keine zusätzliche Ansage, keine Änderung an Messwerten, keine Fehler durch neue Felder oder Events.
- [ ] AK-35: Angenommen die bestehenden Tests von `alice-agent`, `alice-speech-gateway` und `alice-agent-eval` sowie der Frontend-Build, wenn die Änderung gebaut ist, dann sind alle grün.
- [ ] AK-36: Angenommen eine Anfrage, wenn sie mit und ohne diese Änderung verarbeitet wird (Fake-LLM, gleiche Tool-Aufrufe), dann sind Tool-Liste, an das LLM gesendete Nachrichten und Antworttext identisch.

### Live-Test nach Deploy
- [ ] AK-37 (Live-Test nach Deploy): Angenommen ein `haushalt`-Nutzer stellt in der WebApp eine Archivfrage mit mehreren Tool-Aufrufen (z. B. „Was hat die Stromrechnung 2025 insgesamt gekostet?“), wenn die Antwort fertig ist, dann erscheint die Sammelzeile, die Schritte zeigen Suchbegriffe, Zusammenfassungen und Dauer korrekt, und nach dem Neuladen der Seite ist alles gleich.
- [ ] AK-38 (Live-Test nach Deploy): Angenommen die Spracheinstellung eines Test-Nutzers ist Englisch, wenn er dieselbe Frage stellt, dann sind alle Schritt-Texte auf Englisch.
- [ ] AK-39 (Live-Test nach Deploy): Angenommen ein Licht wird per Voice PE über den Schnellweg geschaltet, wenn die Sitzung danach in der WebApp geöffnet wird, dann erscheint der Schnellweg-Schritt mit Gerät und Aktion.

## Edge Cases
- EC-1: Dasselbe Tool wird in einer Runde mehrmals parallel aufgerufen: Jeder Aufruf ist ein eigener Schritt mit eigenen Argumenten, eigener Dauer und eigenem Ergebnis; Start- und Ende-Ereignisse werden dem richtigen Schritt zugeordnet (nicht nur über den Tool-Namen).
- EC-2: Das LLM ruft ein unbekanntes Tool auf (PROJ-134 AK-4): Der Schritt erscheint mit dem genannten Namen, den Argumenten und als fehlgeschlagen.
- EC-3: Das LLM liefert ungültige Argumente (kein gültiges JSON): Der Schritt zeigt die Argumente als Rohtext, gekürzt nach AK-7 und bereinigt nach AK-8/AK-9, ohne Absturz.
- EC-4: Sehr viele Schritte in einer Anfrage (z. B. 4 Runden × mehrere Tools): Die Sammelzeile fasst alle zusammen; die WebApp bleibt bedienbar.
- EC-5: Die Verbindung zur WebApp reißt mitten in der Anfrage ab (Tab geschlossen): Die Schritte werden trotzdem so gespeichert, wie sie bis zum Ende der Anfrage gelaufen sind, und erscheinen beim nächsten Laden.
- EC-6: Ein Tool-Ergebnis wird nach PROJ-134 AK-13 gekürzt: Die Ergebnis-Zusammenfassung bleibt kurz; die Kürzung ist kein Fehler.
- EC-7: Ein MCP-Server meldet ein Argument mit einem Feldnamen, der zufällig einer Übersetzung eigener Tools entspricht: Er wird trotzdem unverändert gezeigt (AK-6).
- EC-8: Ein Argumentwert enthält Markdown, HTML oder Steuerzeichen: Er wird als reiner Text angezeigt, nichts wird interpretiert oder ausgeführt.
- EC-9: Die Spracheinstellung wird zwischen Anfrage und Neuladen geändert: Feste Texte folgen der neuen Einstellung (AK-31).
- EC-10: Eine Anfrage hat keinen Tool-Schritt: Keine Sammelzeile, kein Cloud-Hinweis, Anzeige wie bisher.
- EC-11: Der HA-Schnellweg erkennt den Befehl nicht oder lehnt ihn ab (Bestätigungspflicht, keine Berechtigung): Der Schritt zeigt das entsprechende Ergebnis bzw. ist als fehlgeschlagen markiert, wie das bestehende Verhalten es meldet.

## Technische Anforderungen
- Kein neuer Container.
- Zugangsdaten erscheinen nie in Stream, Datenbank oder Log (AK-8, AK-9).
- Der HA-Schnellweg wird um höchstens 10 ms langsamer (AK-27); der LLM-Pfad ändert sich inhaltlich nicht (AK-36).
- Änderungen am Stream sind rückwärtskompatibel zu bestehenden Abnehmern (AK-34).

## Offene Fragen
- (keine)

## Product Decisions
- Kein Plan-Teil: PROJ-148 ist verworfen, weil die mehrschrittigen Fragen nach PROJ-154 schon bei 96,7 % Inhalt und 93,3 % Quelle liegen (2026-12-18).
- Bestehende Zeile wird aufklappbar statt neuer Ansicht: Die kompakte Zeile hat sich bewährt; Details nur auf Wunsch halten den Chat ruhig (2026-12-18).
- Argumente als lesbare Liste „Feld: Wert“, nicht als JSON; Feldnamen eigener Tools übersetzt, MCP-Feldnamen unverändert: Die WebApp kennt nur die eigenen Tools; für fremde Server gibt es keine Übersetzungen (2026-12-18).
- Werte nach 200 Zeichen gekürzt, Zugangsdaten nie gezeigt oder gespeichert: Lesbarkeit und Schutz, auch weil MCP-Server Argumente frei definieren (2026-12-18).
- Gleiche Details für `admin` und `haushalt`, nur eigene Anfragen: Jeder sieht, was in seinen eigenen Anfragen passiert ist. Die Admin-Sicht über alle Nutzer bleibt PROJ-149 (2026-12-18).
- Cloud-Markierung im Registry-Eintrag bzw. MCP-Konfigurationseintrag, Kennzeichnung schon jetzt mit Test-Tool gebaut: PROJ-136 muss dann nur sein Tool markieren (2026-12-18).
- Cloud-Hinweis unter der Antwort nur bei mindestens einem *erfolgreichen* Cloud-Schritt: Ein fehlgeschlagener Aufruf hat keine Ergebnisse geliefert; das Symbol am Schritt zeigt trotzdem, dass ein Versuch stattfand (2026-12-18).
- Keine Warnung vor dem Senden in die Cloud und keine gesprochene Kennzeichnung: Wann und wie gewarnt wird, entscheidet PROJ-136 bzw. PROJ-137 (2026-12-18).
- HA-Schnellweg als normaler Schritt, höchstens 10 ms langsamer: Auch Schnellweg-Befehle sollen nachvollziehbar sein, ohne den schnellen Pfad zu bremsen (2026-12-18).
- Alte Sitzungen werden nicht nachträglich ergänzt; Voice-Sitzungen zeigen ihre Schritte in der WebApp: Kein Migrationsaufwand für Altdaten, aber volle Nachvollziehbarkeit ab jetzt (2026-12-18).
- Sammelzeile ab zwei Schritten nach Abschluss, einzelne Schritte während der Anfrage: Während des Wartens ist der Fortschritt interessant, danach die Antwort (2026-12-18).
- Thinking-Blöcke bleiben unverändert (2026-12-18).
- Zusammenfassungen und Fehlertexte folgen der Sprache des Nutzers statt fest Deutsch: Projektregel für nutzerseitige Texte (2026-12-18).
