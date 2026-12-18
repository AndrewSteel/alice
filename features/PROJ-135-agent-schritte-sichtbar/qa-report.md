# PROJ-135: QA-Bericht

**Ergebnis:** bestanden, keine kritischen oder hohen Fehler. Live-Tests AK-37 bis AK-39 erst nach dem Deploy.

## Wie getestet
- `alice-agent`: pytest (`tests/test_steps.py` neu, alle bisherigen Tests unverändert grün)
- Frontend: `npx tsc --noEmit`, `npm run build`; Browser-Test mit Playwright gegen den Dev-Server, API per `page.route` gemockt (Deutsch und Englisch, Live-Stream und Neuladen)
- SQL der Session-API gegen ein Wegwerf-Postgres 16: nur Einträge mit `v: 2` werden geliefert, `result_preview` entfällt, alte Zeilen liefern `steps: null`

## Akzeptanzkriterien
| AK | Ergebnis | Beleg |
|---|---|---|
| 1–3 | ✅ | Zeile per Klick/Enter/Leertaste (`<button aria-expanded>`) auf- und zuklappbar; Details Werkzeug, Argumente, Ergebnis, Dauer; laufender Schritt zeigt „Läuft noch…“, Ergebnis kommt ohne erneuten Klick |
| 4–6 | ✅ | „Feld: Wert“-Liste, Listen kommagetrennt, Objekte als Unterliste; Feldnamen eigener Tools übersetzt, MCP unverändert (Browser-Test, `origin`) |
| 7–9 | ✅ | `test_long_value_cut_at_200`, `test_credential_field_names_hidden`, `test_credential_looking_values_hidden`; Stream und gespeichertes Log tragen nur die bereinigte Fassung (`test_stream_events_and_log_carry_step_data`) |
| 10–11 | ✅ | Fehlerschritt: Warnsymbol, Fehlertext aus i18n; ohne Argumente „keine Angaben“ |
| 12–13 | ✅ | Alle Texte über `chat.step.*` (de/en); Browser-Test zeigt Englisch („2 steps · 4.3 s“, „Search term“, „This answer uses results from the cloud.“) |
| 14–19 | ✅ | Einzelschritte live, Sammelzeile nach Abschluss ab 2 Schritten, einzelner Schritt bleibt einzeln, Warnsymbol bei Fehler, Abbruch markiert laufende Schritte als Fehler |
| 20–25 | ✅ | Cloud über `ToolSpec.cloud/provider` und `MCP_SERVERS[].cloud/provider` (`test_registry_cloud_tool_marked`, `test_mcp_config_cloud_flag`); Symbol an Schritt und Sammelzeile, Hinweis nur bei erfolgreichem Cloud-Schritt, lokal nirgends |
| 26–27 | ✅ | Schnellweg-Schritt (Events + Speicherung); Erzeugung der Events < 2 ms (`test_ha_fast_events_are_cheap`), Messung mit gemocktem HA über 20 Aufrufe nicht im Job möglich — siehe Annahmen |
| 28–31 | ✅ | Neuladen im Browser-Test: Sammelzeile, Cloud-Hinweis, Schnellweg-Schritt; alte Zeile ohne Details bleibt wie bisher; Texte folgen der aktuellen Sprache (Schlüssel statt Sätze gespeichert) |
| 32–33 | ✅ | Besitzer-Prüfung des Workflows unverändert; gleiche Felder für alle Rollen |
| 34–36 | ✅ | Neue Felder nur additiv; `chat_client` und Eval ignorieren unbekannte Felder; LLM-Nachrichten und Tool-Liste unverändert (Argumente gehen unbereinigt an den Dienst, Test) |
| 37–39 | ⏳ | Live-Tests nach Deploy |

## Edge Cases
EC-1 (parallele Aufrufe mit eigener ID) ✅ `test_parallel_same_tool_steps_have_own_ids` · EC-2/EC-11 unbekanntes Tool/Ablehnung als Fehlerschritt ✅ · EC-3 ungültiges JSON als Rohtext, bereinigt ✅ · EC-5 Schritt-Log über Liste des Aufrufers ✅ · EC-8 Werte als reiner Text (React) ✅ · EC-9 Sprachwechsel ✅ · EC-10 ohne Schritt keine Sammelzeile ✅

## Sicherheit
- Zugangsdaten werden vor Stream und Datenbank ersetzt (Feldname, Bearer, JWT, Umgebungsvariablen-Werte).
- API liefert nur Schritte der eigenen Sitzung (bestehender Besitzer-Check); alte Einträge mit ungefilterten Argumenten werden nicht ausgeliefert.
- Keine neuen Abhängigkeiten, keine Zugangsdaten im Repo.

## Offene Punkte
- Keine kritischen/hohen Fehler. Hinweis: Ein erfolgreicher Schritt ohne Zusammenfassung zeigt in der Zeile den Statustext („Führe X aus…“).
