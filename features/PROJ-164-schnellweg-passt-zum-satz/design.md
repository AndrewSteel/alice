# PROJ-164: Design — Schnellweg führt nur aus, was zum Satz passt

## Ansatz
Neues Modul `app/fit_check.py` im `alice-agent`: reine Textregeln (Regex/Wortlisten), kein LLM, kein Dienstaufruf. `decide_path` ruft es nach der Ähnlichkeitssuche und nach der PROJ-162-Statusprüfung auf, aber nur, wenn alle Teile einen Treffer haben und kein Weaviate-Fehler vorliegt (also nur für Treffer, die sonst ausgeführt würden, AK-3).

- Reihenfolge je Teil (AK-29): Zeitbezug → Richtung → Timer-Bezug → Domäne. Pro abgelehntem Teil genau ein Log-Eintrag: `fast path skipped: <grund> (part=…, domain=…, service=…)`.
- Ist mindestens ein Teil abgelehnt: `LLM_ONLY`, nichts wird ausgeführt, die Tool-Liste bleibt unverändert (`status_only` bleibt falsch). `HARouteDecision.fit_reasons` nennt die Gründe.
- **Timer-Treffer** (Domäne `timer`) bekommen nur die Timer-Bezug-Prüfung: Timer-Wort, oder nur bei „neu setzen“ eine Dauerangabe. Zeit-, Richtungs- und Domänenprüfung gelten dort nicht (AK-11).
- **Richtung:** Richtung des Treffers aus dem Dienst (`turn_on`/`open` = ein, `turn_off`/`close` = aus). Ablehnen bei Gegenrichtung ohne Treffer-Richtung oder bei Wörtern beider Richtungen. Nur ganze Wörter; „auf“ vor Zahl zählt nicht. Kein Richtungswort → keine Prüfung.
- **Domäne:** Stichwörter je Domäne; Treffer passt, wenn seine Domäne zu mindestens einem Stichwort gehört. Nennt der Teil einen bekannten Gerätenamen, entfällt die Prüfung. Der Namensindex wird nur geladen, wenn ein Domänen-Stichwort im Teil steht, und wird für die Raumauflösung wiederverwendet (kein zusätzlicher Aufruf).
- **System-Prompt:** Bei abgelehntem Zeitbezug hängt `main.py` die Regel `memory.time_reference_rule` (DE/EN nach Spracheinstellung) an: zeitgesteuerte Gerätebefehle nie sofort ausführen, ehrlich sagen, dass das noch nicht geht (bis PROJ-105). Sonst bleibt der Prompt unverändert.
- Das LLM-Werkzeug `home_assistant` (`ha_tool.py`) ruft `decide_path(..., check_fit=False)` auf und ist unverändert: Die Prüfungen betreffen nur den Schnellweg.

## Wortlisten (vollständig, siehe `fit_check.py`)
- **Ein:** an, ein, auf, anmachen, anschalten, einschalten, anknipsen, einmachen, aktivieren, öffnen, öffne, aufmachen, hoch, on, open, enable, activate
- **Aus:** aus, ab, zu, ausmachen, ausschalten, abschalten, ausknipsen, abstellen, deaktivieren, schließen, schließe, schliessen, zumachen, runter, off, close, disable, deactivate
- **Zeitbezug:** „um N Uhr“, „um HH:MM“, „in N Minuten/Stunden/Sekunden/Tagen/Wochen“, morgen, übermorgen, heute Abend/Nacht/…, nachts, abends, morgens, jeden …, täglich, wöchentlich, später, danach, wenn, sobald, falls, solange, „bis N“; EN: at N (pm), in N minutes/hours, tomorrow, tonight, every …, daily, when, once, as soon as, later, if
- **Timer-Wort:** timer, stoppuhr, wecker, eieruhr, countdown, erinner…, weck/wecke mich, alarm, reminder, alarm clock, stopwatch. **Dauer:** Zahl + Einheit (Minuten, Stunden, Sekunden, min, std, sek, h, s, EN), „eine halbe Stunde“, Viertelstunde, Dreiviertelstunde
- **Domänen:** `light`: hell, dunkel, licht, lampe, leuchte, dimm (+ EN light, lamp, bright, dark, dim); `cover`: rollo, rolllad/rolläd, jalousie, markise (+ blind, shutter, curtain, awning); `climate`: heizung, thermostat, temperatur, warm, kalt, wärmer, kälter (+ heating, cold, warmer, colder); `fan`: ventilator, fan; `switch`: steckdose, schalter (+ socket, outlet)

## Bewusst in Kauf genommene Fehlalarme
Mehrdeutige Wörter („zu“, „ein“, „an der Decke“, „wenn“) lehnen eher ab als zu schalten (EC-2, EC-3): ein Umweg über das LLM ist besser als falsches Schalten.

## Tests
`tests/test_fit_check.py` (Regeln, Entscheidung, Log, Geschwindigkeit). Drei bestehende Test-Stubs (`test_status_question`, `test_ha_path_area`) lieferten einen Treffer, der nicht zum Satz passte (Licht → `switch`, „ausschalten“ → `turn_on`); sie wurden auf passende Treffer korrigiert.

## Deployment
Deployt am 2026-12-21 (PR #86): `alice-agent` neu gebaut, nginx neu geladen. Live-Tests per Voice PE, Sprecher jeweils nicht erkannt (anonymer Nutzer):
- **AK-32:** Mechanismus bestanden: Das Licht wurde nicht geschaltet, die Anfrage ging an das LLM (`LLM_ONLY`). Abweichung: Den Log-Eintrag schrieb die ältere Automations-Sperre aus PROJ-150 („fast path skipped: automation request“, `main.py`), die vor den Prüfungen dieses Features greift, also keinen Eintrag nach AK-28. Die Antwort des LLM war wegen des nicht erkannten Sprechers (Gast-Kontext) nicht brauchbar. Inhalt der Antwort nach PROJ-103 erneut prüfen.
- **AK-33:** Mechanismus bestanden: `fast path skipped: timer_reference (part='Bis zum nächsten Mal', domain=timer, service=timer.query)`, keine Timer-Antwort, `LLM_ONLY`. Die Antwort des LLM war wie bei AK-32 wegen des nicht erkannten Sprechers nicht brauchbar; nach PROJ-103 erneut prüfen.
- **AK-34:** bestanden: `fast path skipped: domain (part='Mach es mal heller', domain=switch, service=switch.turn_off)`, nichts geschaltet.
- **AK-35:** bestanden: drei Befehle über `HA_FAST` (56–140 ms), keine Ablehnungs-Einträge.
- **AK-14:** durch AK-32 nicht belegt (andere Sperre griff zuerst, Gast-Kontext). Nach PROJ-103 nicht nachgeholt: Kurze Sätze erkennt die Sprechererkennung grundsätzlich nicht (Grenze unter etwa 2 s, siehe PROJ-103), solche Sprachtests laufen weiter als Gast. Bleibt so, abgeschlossen (Nutzer, 2026-12-24).
