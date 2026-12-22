# PROJ-103: Design

## Ansatz
Änderungen im `alice-speech-gateway` (Python) und in den Profileinstellungen der WebApp. Kein neuer Container, **keine SQL-Migration**, kein nginx-Umbau (`/api/speech/enroll*` deckt die neuen Routen ab).

### Stimmproben pro Quelle (AK-1 bis AK-3, AK-21 bis AK-24)
- Die Spalte `alice.users.speaker_embeddings` (JSONB-Array) bleibt. Jeder Eintrag ist entweder ein blanker Vektor (Altbestand, gilt als Quelle `webapp`) oder `{"e": [...], "source": "webapp" | "device:<id>", "at": "<ISO-Zeit>"}`. Dadurch ist beim Deploy nichts zu migrieren, und alte und neue Gateway-Version lesen dieselbe Zeile (`jsonb_array_length` zählt weiter richtig).
- `app/samples.py` (reine Funktionen): Lesen, Ersetzen **nur einer Quelle**, Entfernen einer Quelle, Zusammenfassung pro Quelle (Name, Anzahl, jüngstes Datum). Eine Quelle `device:<id>` ohne Gerät in der Konfiguration erscheint als „Unbekanntes Gerät“, bleibt löschbar und zählt beim Vergleich an anderen Geräten zu „alle Proben“ (AK-24).
- `speaker_db.save_embeddings(user, embeddings, source)` ersetzt in einer Transaktion (`FOR UPDATE`) nur die Proben der Quelle; das WebApp-Enrollment (PROJ-43) ruft mit `webapp` auf (AK-3). Löschen einer Quelle setzt `speaker_enrollment_complete` auf `false`, wenn nichts übrig bleibt (AK-22). Das Löschen im Admin-Bereich löscht weiter das ganze Profil (AK-23), die Admin-Liste zeigt zusätzlich die Quellen mit Anzahl.
- Das bestehende Geräte-Enrollment für neue Nutzer (PROJ-43) legt die Proben unter dem Gerät an, an dem sie entstanden sind (AK-6).
- **Gerätekennung:** optionales Feld `id` in `device-mapping.yaml`, sonst die IP. Wer die IP-Adressen ändern will, setzt vorher eine `id`, damit die Proben dem Gerät zugeordnet bleiben.

### Entscheidungsregel (AK-12 bis AK-19)
- `speaker_id.decide()` arbeitet auf Embeddings (ohne GPU testbar): pro Nutzer werden die Proben **des aktuellen Geräts allein** verglichen, wenn es welche gibt, sonst alle. Wert = Mittel der besten 3 Ähnlichkeiten (bei weniger Proben aller). Bester Nutzer erkannt, wenn Wert ≥ Schwelle **und** Abstand zum Zweitbesten ≥ Mindestabstand (entfällt bei nur einem eingelernten Nutzer). Sonst Gast, ohne Rückfrage.
- Schwelle und Mindestabstand: global `SPEAKER_THRESHOLD` (0,75) und neu `SPEAKER_MIN_MARGIN` (0,05), pro Gerät überschreibbar über `speaker_threshold` / `speaker_min_margin` in `device-mapping.yaml`. Ungültige Werte (Text, bool, außerhalb 0–1) werden mit Warnung ignoriert, dann gilt der globale Wert; Geräte ohne Felder laufen unverändert (AK-18).
- PROJ-157 nutzt unverändert „`spk_user_id is None`“, das jetzt aus der neuen Entscheidung kommt (AK-17).
- Die Profile werden pro Sitzung neu aus der Datenbank geladen (wie bisher), damit gelten neue Proben ab der nächsten Sitzung ohne Neustart (AK-19).
- **Log (AK-20):** pro Turn eine Info-Zeile `Speaker decision: session=… device=… best=… best_score=… second=… second_score=… margin=… threshold=… min_margin=… samples=device|all decision=recognized|guest`. Nutzer erscheinen als ID, keine Stimmdaten.

### Nachlernen am Gerät (AK-4 bis AK-11)
- `app/device_enroll.py`: Speicher im Prozess (pro Gerät eine Sitzung), Zustände `waiting → recording → testing → saving → done|aborted` mit Grund (`expired_waiting`, `expired_running`, `cancelled`, `disconnected`, `too_many_failures`, `save_failed`, `error`). Ein Gateway-Neustart verwirft alles, gespeichert wird nur am Ende (AK-8). Abgeschlossene Abläufe bleiben 10 Minuten lesbar (EC-5).
- REST (`enroll_router`, alle mit JWT; `allow_voice_enrollment` oder Admin wie beim WebApp-Enrollment, sonst 403):
  - `GET /enroll/devices` — Geräte aus der Konfiguration mit Namen (AK-4)
  - `POST /enroll/device-session {device_id}` — öffnet das 2-Minuten-Fenster; 409 wenn das Gerät belegt ist (AK-10), 503 wenn Erkennung/Modell nicht verfügbar (EC-6)
  - `GET /enroll/device-session` — Fortschritt (Schritt n/5, aktueller Satz, Ergebnis, Abbruchgrund), von der WebApp alle 1,5 s abgefragt
  - `POST /enroll/device-session/cancel` — Abbrechen
  - `GET /enroll/me/samples`, `DELETE /enroll/me/samples?source=…` — Übersicht und Löschen pro Quelle
- Ablauf im Wyoming-Handler (`_run_device_enrollment`): Beim Start einer Verbindung (Wake-Word) übernimmt der Handler ein offenes Fenster seines Geräts. Das gilt nur zu Beginn, eine bereits laufende Sitzung wird nicht unterbrochen (EC-3). Es gibt weder Sprecher-Erkennung noch einen Aufruf an `alice-agent` (AK-9). Das Audio des Wake-Word-Turns ist keine Probe. Alice sagt die Einleitung und nacheinander 5 Sätze an; jede Aufnahme wird per STT auf Sprache und per Mindestlänge (`ENROLL_MIN_AUDIO_SECONDS`, **1,5 s**) geprüft, sonst „bitte wiederholen“, nach 3 Fehlversuchen am selben Satz Abbruch (AK-11). Danach ein freier Probesatz: Der Wert des Nutzers (nur gegen die neuen Geräteproben), der Wert des zweitbesten Nutzers, die Schwelle und „würde erkannt“ gehen an die WebApp; der Probesatz wird nicht gespeichert (AK-7). Gespeichert wird zuletzt, auch wenn „nicht erkannt“ (EC-8).
- Abbruch durch Ablauf des Fensters, „Abbrechen“, Verbindungsende (`disconnect()` weckt die Aufnahmeschleife) oder Neustart: nichts wird gespeichert.
- Sprache: Spracheinstellung des Nutzers (`user_profiles.preferences.sprache`), Standard Deutsch; Texte und Sätze in `config.ENROLL_DEVICE_TEXTS` (de, en, andere Sprachen fallen auf Deutsch zurück) werden in dieser Sprache gesprochen (TTS-Sprache gesetzt) und in der WebApp angezeigt (AK-25).

### WebApp
- Profileinstellungen, Bereich „Stimmregistrierung“: neuer Knopf „Am Gerät einlernen“ (`DeviceEnrollmentDialog`: Gerät wählen, Aufforderung zum Wake-Word mit Restzeit, Fortschritt n/5 mit Satz, Ergebnis des Probesatzes, Abbruchgrund) und die Liste „Meine Stimmproben“ (`VoiceSamplesCard`: Quelle, Anzahl, Datum, Löschen mit Rückfrage). Der Knopf erscheint nur mit `allow_voice_enrollment` bzw. als Admin (AK-5).
- Admin-Liste der Stimmprofile (`VoiceProfilesSection`): zeigt pro Nutzer zusätzlich die Quellen mit Anzahl.
- Alle neuen Texte in `de.ts` und `en.ts` (`settings.voiceSamples`, `settings.deviceEnroll`).

## Annahmen
- Mindestaufnahmelänge 1,5 s, Speicherformat siehe oben (JSONB-Einträge mit Quelle), Fenster 2 Minuten für den **gesamten** Ablauf ab dem Öffnen (nicht neu gestartet nach dem Wake-Word): Wer das Wake-Word erst spät sagt, hat weniger Zeit für die fünf Sätze. Bei Bedarf `ENROLL_WINDOW_SECONDS` erhöhen.
- Die Admin-Berechtigung ersetzt `allow_voice_enrollment` wie beim bestehenden WebApp-Enrollment.
- Die Sätze zum Nachsprechen sind fest (5 je Sprache), keine Datei zur Konfiguration.

## Abweichungen von der Spec
Keine.

## Deploy-Hinweise
- Gateway neu bauen/starten. Keine SQL-Migration.
- In `device-mapping.yaml` pro Gerät optional `id`, `speaker_threshold`, `speaker_min_margin` setzen (siehe Beispieldatei), `scripts/sync-compose.sh`.
- Danach Live-Tests AK-26 bis AK-28 (siehe `qa-report.md`).

## Messwert AK-28
Gemessen 2026-12-22 am Küchen-Gerät, **mit Abweichung von AK-28**: Die Küche hat inzwischen 5 eigene Proben (`device:kueche`, Nachlernen am Gerät). Sie lief erst mit Schwelle 0,75, dann wie im Büro mit 0,58 (Änderung in `device-mapping.yaml` 15:41 UTC, Gateway neu erstellt 15:42 UTC). Die Turns mit 0,75 sind nicht mehr im Log und nicht ausgewertet. Den Fall „ohne eigene Proben“ kann man an der Küche nicht mehr messen.

**Ergebnis: 8 von 10 ganzen Sätzen erkannt (Schwelle 0,58, Ziel ≥ 7 erreicht).** Mit der alten Schwelle 0,75 wären es 4 von 10 gewesen.

| Satz | Wert | Ergebnis |
|---|---|---|
| Welchen Termin habe ich morgen? | 0,579 | Gast (knapp) |
| Schalte den Fernseher ein. | 0,649 | erkannt |
| Welche Termine habe ich morgen? | 0,700 | erkannt |
| Setze einen Timer auf 2 Minuten. | 0,751 | erkannt |
| Setze einen Eiertimer auf 3 Minuten. | 0,781 | erkannt |
| Welche Timer habe ich aktuell? | 0,681 | erkannt |
| Stelle das Heizungsthermometer im Esszimmer auf 22 Grad. | 0,770 | erkannt |
| Stelle das Thermostat im Esszimmer auf 22 Grad. | 0,762 | erkannt |
| Welchen Wochentag haben wir heute? | 0,681 | erkannt |
| Wiederhole das bitte. (Folgefrage) | 0,563 | Gast |

Nicht mitgezählt: kurze Befehle („Licht aus.“ 0,32, „ausschalten“ 0,50/0,37, „Stopp!“ 0,28, wie in AK-26), ein abgeschnittener Satz („Stelle“ 0,30), Timer-Quittungen („Was liegt an?“ 0,66) und „Danke.“ (0,16, richtig als Halluzination verworfen, PROJ-157).

**Ergänzung zu AK-27 (Fernsehton, 2026-12-22):** Der Nutzer hat in der Küche mit dem Wake-Word Sitzungen gestartet und nur den Fernseher (Football-Übertragung) laufen lassen. Alle 5 Turns blieben Gast, Werte 0,10–0,14 bei Schwelle 0,58.

**Befunde aus der Messung:** Spracheingaben werden nach 6 s abgeschnitten (Sicherheitsnetz aus PROJ-57 nutzt `listen_timeout_ms`) → PROJ-169. Stoppwörter beenden die Sprachsitzung nicht → PROJ-170.

## Deployment

**Datum:** 2026-12-21 (PR #92). `sync-compose`, `alice-speech-gateway` neu gebaut, Frontend deployt, nginx neu geladen. Keine SQL-Migration (nur Kommentar in `sql/init-schema.sql`), keine n8n-Workflows. Gateway healthy, Speaker-Modell und DB geladen, Logs ohne Fehler. In `device-mapping.yaml` haben beide Geräte eine `id` (`kueche`, `buero`); Schwelle Büro nach Messung auf 0,58 gesenkt (Gateway neu gestartet), Küche weiter 0,75, `speaker_min_margin` überall 0,05.

**Fehler beim Nachlernen am Gerät (Hinweistext korrigiert 2026-12-22, Gateway unverändert):** Wer nach dem Wake-Word nur wartet, bekommt keine Sätze; nach 6 s bricht der Ablauf mit „Verbindung zum Gerät abgebrochen“ ab (Log: `reason=disconnected`). Ursache: Die Voice-PE-Firmware trennt nach `listen_timeout_ms` (6 s) ohne Sprache die Verbindung, ohne `audio-stop` zu senden (`devices/ha-voice-pe/components/wyoming_satellite/wyoming_satellite.cpp`); das Gateway wartet aber zuerst auf das Ende dieser ersten Aufnahme, bevor es die Einleitung spricht. Umgehung: direkt nach dem Wake-Word etwas sagen („Hey Jarvis, Stimme einlernen“). Korrektur (`fix(PROJ-103)`, 2026-12-22): Die Hinweistexte `settings.deviceEnroll.sayWakeWord` und `desc` in `de.ts`/`en.ts` sagen jetzt, dass gleich nach dem Wake-Word ein kurzer Satz folgen soll (z. B. „Stimme einlernen“), und `sayWakeWord` nennt den Abbruch bei Stille. Das Verhalten von Gateway und Firmware bleibt unverändert; das Frontend muss noch deployt werden.

**Messwerte Büro (Live):**
- Vor dem Nachlernen (nur WebApp-Proben): 0,17 und 0,58.
- Nachlernen am Büro-Gerät: 5 Proben gespeichert, Probesatz 0,711 (bei Schwelle 0,75 „nicht erkannt“).
- 10 Anfragen mit Schwelle 0,75: Werte 0,55–0,79, Median 0,66, 1 von 10 erkannt → Schwelle Büro auf 0,58.

**Live-Tests:**
- AK-26: ✅ mit Einschränkung (vom Nutzer akzeptiert). Anfragen ab etwa 2,5 s Sprache: 11 von 11 erkannt (Werte 0,60–0,76). Kurze Einzelanweisungen unter 2 s („Licht“, „Licht an“, „Licht aus“, VAD 1,2–1,6 s) werden nicht zuverlässig erkannt (0,14–0,50); Grenze des Verfahrens, keine Frage der Schwelle. Schwelle bleibt 0,58.
- AK-27: ✅ 5 Tests mit fremder Stimme/Radio/TV, 0 erkannt, höchster Wert 0,305 (Abstand zur Schwelle 0,58 rund 0,28).
- AK-28: ✅ mit Einschränkung (2026-12-22): Küche mit eigenen Proben statt ohne, Schwelle 0,58, 8 von 10 erkannt (bei 0,75: 4 von 10), siehe „Messwert AK-28“.

**Nebenbefund:** Bei unerkanntem Sprecher sagt das Gateway im ersten Turn „Hallo Gast, was kann ich für dich tun?“, obwohl die Anfrage schon bearbeitet wird (Verhalten aus PROJ-43) → PROJ-168 (Roadmap).
