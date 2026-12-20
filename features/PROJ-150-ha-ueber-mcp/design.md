# PROJ-150: Design — Home Assistant über MCP

## Überblick
Der Chat (`alice-agent`) bindet den HA-MCP-Server `ha-mcp` über die MCP-Registry aus PROJ-134 an. Neu ist keine zweite Tool-Schleife, sondern eine Erweiterung der vorhandenen: eine **Freigabeliste**, **Rollen je Tool-Gruppe**, die **Sprachbeschränkung auf Lesen** und eine **vom System erzwungene Bestätigung** für Schreibaktionen. Der HA-Schnellpfad und das Tool `home_assistant` bleiben unverändert; Geräte schalten ist über MCP nicht freigegeben.

## Bausteine
| Baustein | Was | Wo |
|---|---|---|
| Dienst `ha-mcp` | Offizielles Image `ghcr.io/homeassistant-ai/ha-mcp` im HTTP-Modus, Netz `automation`, eigenes HA-Token nur in `.env` | `docker/compose/automations/ha-mcp/` |
| Server-Eintrag | Adresse, Token-Variable, Lese-Tools, Schreib-Tools, Rollen, Prompt-Regeln stehen in `MCP_SERVERS` (JSON, Platzhalter in `.env.example`) | `alice-agent/.env.example` |
| Freigabe und Rollen | Lese-Tools für `roles` (`admin`, `haushalt`), Schreib-Tools nur für `write_roles` (`admin`) und nie bei Sprachanfragen. Nicht freigegebene Tools sind nicht in der Liste und beim Aufruf ohne Serverkontakt abgelehnt; Gäste/unbekannte Sprecher sehen nichts | `app/mcp_client.py` |
| Bestätigung | Vorschlagsspeicher je (Nutzer, Sitzung), 10 Minuten gültig; Vorschau wird vom System gebaut; Ausführung nur mit „scharfem“ Vorschlag | `app/mcp_guard.py` |
| Prompt-Regeln | Werte nur aus Tool-Ergebnissen, Statistik von HA statt Eigenrechnung, Rückfrage bei Mehrdeutigkeit, Schreibregel (zusätzlich), kurze Sprachantworten; nur für Nutzer mit Zugriff, in der Sprache des Nutzers | `app/mcp_guard.py`, angehängt in `streaming.py` |

## Ablauf der erzwungenen Bestätigung
1. Beim Start jeder Anfrage prüft `STORE.begin`: Ein Vorschlag aus einer früheren Nachricht bleibt nur erhalten, wenn die neue Nachricht eine **kurze, ausdrückliche Zustimmung** ist („ja“, „ok, mach das“, „yes please“). Alles andere (Nein, anderes Thema, „ja, aber …“, lange Texte) verwirft ihn. Ein Vorschlag gilt nur für diese eine nachfolgende Nachricht.
2. Erster Aufruf eines Schreib-Tools: nichts geht an HA. Das Ergebnis enthält die lesbare Vorschau und die Anweisung an das LLM, sie zu zeigen. Der Vorschlag (Tool, Argumente, alter Stand als Hash) wird gemerkt, ein älterer ersetzt (EC-2).
3. Wiederholt das LLM den Aufruf: Er läuft nur, wenn der Vorschlag scharf, nicht abgelaufen, in derselben Sitzung und vom selben Nutzer ist, die Argumente **identisch** sind und der aktuelle Stand der Automation in HA noch dem der Vorschau entspricht (EC-1). Sonst entsteht eine neue Vorschau. Ein Aufruf im selben Zug wie die Vorschau kann nie ausführen, weil der Vorschlag erst durch die nächste Nutzernachricht scharf wird.
4. Ändern, Löschen, Umschalten lesen vorher den alten Stand über das Lese-Tool; fehlt die Automation, wird nichts gesendet (AK-23). Bei Ändern zeigt die Vorschau alt und neu, bei Löschen den vollständigen alten Stand, beim Umschalten Name und neuen Zustand. Verweist die Konfiguration auf `lock.` oder `alarm_control_panel.`, steht ein Warnhinweis in der Vorschau (EC-5).
5. Nach der Ausführung steht ein Log-Eintrag mit Nutzer, Art der Aktion und Automationsname (kein Token, kein Inhalt). Ein Fehler von HA kommt als Fehlerergebnis zurück und der Vorschlag ist verbraucht.

## Entscheidungen
- **Speicher im Prozess, keine Migration:** Der Vorschlag lebt nur 10 Minuten und ist an Sitzung und Nutzer gebunden; `alice-agent` läuft mit einem Prozess. Ein Neustart verwirft offene Vorschläge, das ist gewollt (nichts wird dann ausgeführt).
- **Zustimmung per Regel, nicht per LLM:** Die Erkennung ist bewusst streng; im Zweifel muss der Admin „ja“ kurz wiederholen. Das ist sicherer als eine großzügige Auslegung.
- **Konfiguration statt Code für Tool-Namen:** Welche Tools des Servers freigegeben sind, steht in `MCP_SERVERS`. Ändert sich ein Tool-Name in `ha-mcp`, wird nur die `.env` angepasst.
- **Kein Auslösen, keine Gerätesteuerung, keine Dashboards/Dateien:** Nicht in der Freigabeliste, daher weder sichtbar noch aufrufbar (AK-1 bis AK-3, EC-4).
- **Vorschau vom System:** Das LLM kann sie nicht verändern oder weglassen; es soll sie wiedergeben.

## Annahmen und offene Punkte (beim Deploy prüfen)
- Die Tool-Namen von `ha-mcp` (`ha_get_state`, `ha_search_entities`, `ha_get_history`, `ha_get_statistics`, `ha_config_get_automation`, `ha_config_set_automation`, `ha_config_remove_automation`) sind aus Spike PROJ-82 und der Projektdoku abgeleitet, das Tool zum Ein-/Ausschalten (`ha_toggle_automation`) ist ein **Platzhalter**: ha-mcp bietet dafür womöglich nur den Dienstaufruf (`ha_call_service`), den wir bewusst nicht freigeben. Der Mensch gleicht die Namen mit der echten Tool-Liste ab (`tools/list`) und passt `MCP_SERVERS` an. Geht Umschalten nicht ohne `ha_call_service`, bleibt es beim Ändern der Automation (`enabled` in der Konfiguration), das über die Vorschau läuft.
- Betriebsart: Docker/HTTP (laut PROJ-82 vollständig); Startbefehl und Pfad des Endpunkts (`/mcp`, ggf. mit Geheimpfad) stehen in `compose.yml`/`.env.example` als Annahme.
- Die automatisierten Tests laufen nur gegen Fake-MCP-Server und Fake-LLM. Verhalten des echten LLMs (Rückfrage bei Mehrdeutigkeit, keine Eigenrechnung, Wiedergabe der Vorschau) und die echten Antwortzeiten (AK-32) sind Live-Tests des Menschen.

## Deploy-Schritte (für den Menschen)
1. Eigenes HA-Token anlegen, `docker/compose/automations/ha-mcp/.env` aus `.env.example` erstellen.
2. Compose syncen, `ha-mcp` starten, Tool-Liste prüfen und Namen abgleichen.
3. In `alice-agent/.env` `MCP_SERVERS` und `MCP_HA_TOKEN` setzen, `alice-agent` neu bauen (`docker compose up -d --build`).
4. Live-Tests AK-30 bis AK-33; Zeit bis zur Antwort per Sprache in diesen Abschnitt eintragen.

## Deployment
Deploy am 2026-12-19/20, PR #76. Nach dem Merge waren mehrere Korrekturen nötig, alle als `fix(PROJ-150)` auf `dev`.

### Abweichungen von diesem Entwurf
- **Startbefehl und Schutz:** `ha-mcp` läuft mit `ha-mcp-web`; das Image hat kein `fastmcp`. Der HTTP-Modus kennt kein Bearer-Token. Geschützt ist er durch das interne Netz `automation` und einen zufälligen Geheimpfad (`MCP_SECRET_PATH`). `MCP_HA_TOKEN` entfällt. Die Einstellungs-Oberfläche ist aus (`HA_MCP_DISABLE_SETTINGS_UI=true`).
- **Best-Practice-Funktionen von ha-mcp sind aus:** `ENABLE_STRICT_MANDATORY_BPS=false` schaltet die Schreibsperre ab, die einen Schlüssel aus den Leitfäden verlangt. `ENABLE_MANDATORY_BPS=false` verhindert, dass die vollständigen Leitfäden an jedes Schreibergebnis gehängt werden. Diese Anhänge lagen über `TOOL_RESULT_MAX_CHARS` und wurden gekürzt.
- **Echte Tool-Namen:** `ha_get_state`, `ha_search` (findet auch Automationen) und `ha_get_history` (Statistik mit `source="statistics"`) zum Lesen; `ha_config_get_automation`, `ha_config_set_automation` und `ha_config_remove_automation` für Automationen. Das Kennungsargument heißt `entity_id`. Ein-/Ausschalten läuft über `ha_config_set_automation` mit `entity_id` und `enabled`; ein eigenes Umschalt-Tool gibt es nicht.
- **Ändern braucht den `config_hash`:** ha-mcp ersetzt eine bestehende Automation nur mit ihrem aktuellen `config_hash`. Der Guard nimmt den Hash aus seinem eigenen Lesevorgang vor der Vorschau und schickt ihn mit. Ein Hash vom LLM wird ersetzt.
- **Was bei „derselbe Aufruf“ zählt:** Verglichen wird nur der Inhalt, den die Vorschau zeigt (Kennung, Konfiguration, Zustand). Steuerargumente wie `wait` und leere Felder zählen nicht.
- **Pflichtaufruf nach „ja“:** Macht die Bestätigung einen Vorschlag scharf, bietet die erste LLM-Runde nur dieses Schreib-Tool an (`tool_choice=required`). Der Prompt nennt die Argumente der Vorschau wörtlich. Ohne das wiederholte das LLM den Aufruf mit abweichenden Argumenten oder meldete einen Erfolg ohne Aufruf.
- **Weniger Parameter für Schreib-Tools:** Das LLM sieht nur die Argumente, die der Guard annimmt. `python_transform`, `BestPracticeKey`, `MandatoryBPS` und `force_replace` sind ausgeblendet.
- **Schnellweg:** Eine reine Bestätigung („ja“) und jede Nachricht mit „Automation“ oder „Automatisierung“ umgehen den Schnellweg. Gefundene Fehler: „ja“ wurde als `switch.turn_off` erkannt; „Leg eine Automation an: um 23 Uhr Bürolicht aus“ schaltete das Bürolicht ein.
- **Suchpflicht (PROJ-151):** Eine reine Bestätigung löst keine Archivsuche aus. Fragen nach Smart-Home-Zuständen (Temperatur, Luftfeuchtigkeit, Sensor, Automation, Stromverbrauch, Fenster/Tür offen) zählen nicht als Fragen nach eigenen Daten. Vorher erzwangen sie eine Archivsuche mit unpassenden Quellen.
- **Prompt:** Neue Regeln: Sensoren nach Raum und Messgröße suchen; Schreibaktionen direkt über das Tool, keine eigene Vorschau. Neues Feld `hints` in `MCP_SERVERS` für Hinweise zum Haushalt (z. B. TS = Raumsensor, HT = Heizkörperthermostat).
- **Logs (AK-4):** `httpx` schrieb die volle MCP-URL mit Geheimpfad ins Log. Der JSON-Formatter ersetzt jetzt jede konfigurierte MCP-URL durch `<mcp:Name>`, auch in Fehlertexten. Der Geheimpfad wurde danach neu erzeugt.
- **Merge-Fehler:** Ein Merge auf `dev` hatte `app/mcp_client.py` zerbrochen (Syntaxfehler). Repariert.

### Live-Tests
- **AK-30:** bestanden in der WebApp. Esszimmer: 20,6 °C vom Raumsensor TS (zuerst wurde fälschlich das HT-Thermostat gewählt; behoben durch Suchregel und `hints`). Badezimmer: 22,12 °C in 26 s, ohne Archivquellen. Per Sprache wurde der Sprecher als Gast erkannt (PROJ-103); die MCP-Tools waren dabei korrekt ausgeblendet (AK-7). Zeit bis zur Antwort per Sprache: 46,5 s.
- **AK-31:** bestanden. Büro, Woche 7.–13.12.: `ha_get_history` mit `source="statistics"`, Ergebnis Mittel 19,26 / Min 17,22 / Max 22,04 °C, unverändert aus HA übernommen. Ein eigener CSV-Export aus dem HA-Verlauf ergab 19,04 / 17,92 / 21,93: Messpunkte gleich gewichtet statt nach Zeit. **Offen:** Die Zeiten gehen ohne Zeitzone an ha-mcp, das Zeitfenster kann um eine Stunde verschoben sein. Bei „gestern“ würde das spürbar.
- **AK-32:** bestanden nach den Korrekturen oben. Anlegen, Ausschalten, Ändern (23:00 → 23:30) und Löschen von „Test Alice“, jeweils mit Systemvorschau und einer Bestätigung. Antwortzeiten nach dem „ja“: 9–38 s.
- **AK-33:** bestanden. Ein Nutzer mit Rolle `haushalt` wird beim Anlegen einer Automation abgelehnt, ohne Vorschau und ohne Aufruf von HA.

### Neue Roadmap-Einträge
PROJ-163 (Schrittanzeige meldet „Ausgeführt“ ohne Ausführung) und PROJ-164 (Schnellweg verwechselt die Schaltrichtung).
