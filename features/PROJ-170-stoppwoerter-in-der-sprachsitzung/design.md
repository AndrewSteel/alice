# PROJ-170: Design – Stoppwörter in der Sprachsitzung

## Ansatz
Nur `alice-speech-gateway`. Eine eigene Stoppwort-Liste (`config/stop-phrases.yaml`, Beispiel `stop-phrases.example.yaml`) wird nach dem Muster des Halluzinationsfilters (PROJ-157) geladen: Der **ganze** Text wird normalisiert (Groß-/Kleinschreibung, Satzzeichen, Umlaute) und mit den normalisierten Einträgen verglichen. Teiltreffer zählen nie.

## Ablauf in der Wyoming-Sitzung
Reihenfolge je Turn: Einlernen (läuft → unverändert) → Timer-Bestätigung (PROJ-85, Vorrang) → Einlern-Auslöser → **Stoppwort** → Halluzinationsfilter → Agent.
Treffer: eine Log-Zeile (Sitzung, Gerät, Turn, Text), Sitzung endet still, kein Agent-Aufruf, keine Ansage. Gilt in jedem Turn und für jeden Sprecher (auch Gast).

## Konfiguration
- Pfad per `STOP_PHRASES_PATH` (Standard `/config/stop-phrases.yaml`), einmal pro Prozess geladen (Änderung = Neustart).
- Fehlt die Datei oder ist sie leer/ungültig: Start mit Warnung, nichts gilt als Stoppwort (kein Fallback).
- „ausschalten" ist bewusst nicht in der Liste.

## Geänderte Dateien
`app/config.py` (`load_stop_phrases`), `app/hallucination.py` (`get_stop_filter`, nutzt denselben Matcher), `app/wyoming_transport.py`, `config/stop-phrases*.yaml`, `tests/test_stop_phrases.py`.

## Abweichungen von der Spec
Keine. WebApp, Agent, `interrupt-phrases.yaml` und Firmware unverändert.
