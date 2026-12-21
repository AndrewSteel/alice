# PROJ-103: Sprecher-Erkennung verbessern

**Erstellt:** 2026-12-21
**Phase:** 4.4

<!-- Der Status steht nur in features/INDEX.md. Diese Datei schreibt nur der Mensch (/write-spec, /refine). -->

Die Sprecher-Erkennung im Speech-Gateway (PROJ-43) vergleicht pro Turn das Audio mit allen gespeicherten Stimmproben eines Nutzers. Sie bildet den Mittelwert der Ähnlichkeiten und prüft ihn gegen eine feste Schwelle (`SPEAKER_THRESHOLD`, 0,75). Die Stimmproben stammen heute alle aus der WebApp (Browser-Mikrofon, 5 Proben).

Im Live-Test zu PROJ-157/165 (2026-12-20) erreichte kein Turn am Voice PE im Büro die Schwelle; die Werte lagen zwischen 0,32 und 0,53. Jede Sitzung lief als Gast (kein Archiv, keine Sensoren), und PROJ-157 verwirft dadurch fast jedes „Danke“ in der Folgefrage. Ursache ist vermutlich der Unterschied zwischen Browser-Mikrofon und Voice-PE-Mikrofon (Raumhall, Abstand, Kanal).

Dieses Feature ergänzt drei Dinge. Nutzer lernen ihre Stimme direkt an einem Voice PE nach, gestartet aus der WebApp. Stimmproben werden pro Gerät geführt. Die Entscheidung, ob ein Sprecher erkannt ist, wird robuster und lässt sich pro Gerät einstellen.

## Abhängigkeiten
- Benötigt: PROJ-43 (Sprecher-Erkennung): Stimmprofile, WebApp-Enrollment, `allow_voice_enrollment`, Admin-Übersicht der Stimmprofile
- Benötigt: PROJ-40 / PROJ-42 (Speech-Gateway, Voice PE über Wyoming, Gerätekonfiguration `device-mapping.yaml`)
- Verwandt: PROJ-157 (Whisper-Halluzination in der Folgefrage): nutzt „Sprecher erkannt“ als Bedingung
- Nachfolger: PROJ-153 (Berechtigungsprüfung im Schnellweg) wartet auf dieses Feature

## User Stories
- Als Haushaltsmitglied möchte ich meine Stimme direkt an einem Voice PE einlernen, damit Alice mich dort zuverlässig erkennt und ich nicht als Gast behandelt werde.
- Als Haushaltsmitglied möchte ich das Einlernen aus der WebApp starten, damit ich dafür nicht schon von der Sprecher-Erkennung erkannt sein muss.
- Als Haushaltsmitglied möchte ich am Ende des Einlernens sehen, welchen Wert ich erreiche und ob ich erkannt würde, damit ich weiß, ob es geklappt hat.
- Als Haushaltsmitglied möchte ich sehen, für welche Geräte ich Stimmproben habe, und sie einzeln löschen können.
- Als Admin möchte ich Schwelle und Mindestabstand pro Gerät einstellen, damit ich Räume mit schlechter Akustik getrennt abstimmen kann.
- Als Admin möchte ich pro Turn im Log sehen, welche Werte die Erkennung ergab und wie sie entschieden hat, damit ich die Einstellungen begründet wählen kann.
- Als Haushaltsmitglied möchte ich, dass eine fremde Stimme (Besuch, Radio, Fernseher) nicht als ich erkannt wird, auch wenn die Schwelle niedriger liegt.

## Außerhalb des Umfangs
- Automatisches Nachlernen aus erkannten Turns (Risiko, dass eine Fehlzuordnung das Profil verdirbt). Mögliches späteres Feature.
- Nachlernen per Sprachbefehl am Gerät („Alice, lerne meine Stimme“) ohne Start aus der WebApp.
- Einstellseite in der WebApp für Schwellen und Mindestabstand, automatische Kalibrierung der Schwellen. Die Werte stehen in der Gerätekonfiguration und werden von Hand gesetzt.
- Rückfrage bei unsicherer Erkennung („Bist du …?“). Die Entscheidung bleibt binär: erkannt oder Gast.
- Kontext-Priors (Raum, Tageszeit, Gerät als Standard-Nutzer).
- Ein anderes Modell für die Sprecher-Erkennung als das heutige.
- Änderungen am bestehenden Voice-Enrollment am Gerät für **neue** Nutzer (PROJ-43, von einem erkannten Admin gestartet), außer dass dessen Proben dem Gerät zugeordnet werden (AK-6).
- Der WebApp-Sprachmodus: Dort ist der Nutzer per Login bekannt.
- Einlernen der Stimme eines anderen Nutzers. Jeder lernt nur seine eigene Stimme ein.
- Berechtigungsprüfung im Schnellweg (PROJ-153).

## Akzeptanzkriterien

### Stimmproben pro Gerät
- [ ] AK-1: Angenommen ein Nutzer hat Stimmproben aus der WebApp, wenn das Feature deployt wird, dann gelten alle vorhandenen Proben als WebApp-Proben. Kein Nutzer muss neu aufnehmen, und die Erkennung arbeitet für Geräte ohne eigene Proben wie in AK-12 beschrieben.
- [ ] AK-2: Angenommen ein Nutzer lernt an Gerät X nach, wenn die Proben gespeichert werden, dann ersetzen sie nur seine bisherigen Proben von Gerät X. Seine WebApp-Proben und die Proben anderer Geräte bleiben unverändert.
- [ ] AK-3: Angenommen ein Nutzer erneuert seine Proben in der WebApp (bestehender Ablauf aus PROJ-43), wenn er speichert, dann ersetzt das nur seine WebApp-Proben. Seine Geräteproben bleiben erhalten.

### Nachlernen am Gerät
- [ ] AK-4: Angenommen ein angemeldeter Nutzer mit `allow_voice_enrollment`, wenn er in den Profileinstellungen unter „Stimmregistrierung“ ein Gerät aus der Liste der registrierten Voice PEs wählt und „Am Gerät einlernen“ startet, dann öffnet sich für dieses Gerät ein Zeitfenster von 2 Minuten. Die WebApp zeigt die Aufforderung, am Gerät das Wake-Word zu sagen. Die Liste enthält alle Geräte aus der Gerätekonfiguration mit ihrem Namen.
- [ ] AK-5: Angenommen ein Nutzer ohne `allow_voice_enrollment`, wenn er die Profileinstellungen öffnet oder das Nachlernen über die API startet, dann sieht er die Funktion nicht, und die API lehnt den Start ab (403).
- [ ] AK-6: Angenommen ein offenes Zeitfenster für Gerät X, wenn an Gerät X das Wake-Word gesagt wird, dann beginnt das Gateway das Nachlernen ohne Sprecher-Erkennung. Alice sagt am Gerät eine Einleitung und dann nacheinander 5 Sätze zum Nachsprechen an. Jeder Satz erscheint gleichzeitig in der WebApp mit Fortschritt (z. B. „2/5“). Jede Aufnahme wird dem Nutzer zugeordnet, der das Fenster geöffnet hat. Proben aus dem bestehenden Geräte-Enrollment für neue Nutzer (PROJ-43) werden ebenfalls dem Gerät zugeordnet, an dem sie entstanden sind.
- [ ] AK-7: Angenommen die 5 Sätze sind aufgenommen, wenn Alice um einen freien Probesatz bittet und der Nutzer ihn spricht, dann zeigt die WebApp: den erreichten Wert für den Nutzer, den Wert des zweitbesten Nutzers (falls vorhanden), die Schwelle des Geräts und ob der Nutzer mit den neuen Proben erkannt würde. Erst danach werden die Proben gespeichert. Der Probesatz selbst wird nicht als Probe gespeichert.
- [ ] AK-8: Angenommen ein laufendes Nachlernen, wenn das Zeitfenster abläuft, der Nutzer in der WebApp „Abbrechen“ drückt, die Verbindung zum Gerät abbricht oder das Gateway neu startet, dann wird nichts gespeichert, die bisherigen Proben bleiben unverändert, und die WebApp zeigt, warum der Ablauf endete.
- [ ] AK-9: Angenommen ein offenes Zeitfenster für Gerät X, wenn an Gerät X während des Fensters gesprochen wird, dann geht keine Anfrage an `alice-agent`. Andere Geräte arbeiten normal weiter.
- [ ] AK-10: Angenommen für Gerät X ist schon ein Zeitfenster offen, wenn ein zweiter Nutzer für Gerät X das Nachlernen startet, dann lehnt die API ab, und die WebApp zeigt, dass das Gerät gerade belegt ist.
- [ ] AK-11: Angenommen eine Aufnahme ist zu kurz oder enthält keine Sprache (Mindestlänge legt die Factory fest), wenn das erkannt wird, dann bittet Alice, den Satz zu wiederholen. Nach dreimaligem Fehlschlag desselben Satzes bricht der Ablauf wie in AK-8 ab.

### Entscheidungsregel
- [ ] AK-12: Angenommen ein Turn von Gerät X, wenn ein Nutzer Proben von Gerät X hat, dann wird für ihn nur mit diesen Proben verglichen. Hat er keine Proben von Gerät X, wird mit allen seinen Proben verglichen.
- [ ] AK-13: Angenommen ein Turn, wenn der Wert eines Nutzers berechnet wird, dann ist er der Mittelwert der besten 3 Ähnlichkeiten aus den verglichenen Proben (bei weniger als 3 Proben der Mittelwert aller). Ein einzelner schlechter Vergleich senkt den Wert also nicht.
- [ ] AK-14: Angenommen ein Gerät hat in der Gerätekonfiguration eine eigene Schwelle, wenn ein Turn von diesem Gerät kommt, dann gilt diese Schwelle. Ohne eigenen Wert gilt `SPEAKER_THRESHOLD`.
- [ ] AK-15: Angenommen der beste Nutzer erreicht die Schwelle, wenn sein Wert den des zweitbesten Nutzers um weniger als den Mindestabstand übertrifft, dann gilt der Sprecher als nicht erkannt (Gast). Der Mindestabstand ist global einstellbar (Vorgabe 0,05) und pro Gerät überschreibbar. Gibt es nur einen eingelernten Nutzer, entfällt die Abstandsprüfung.
- [ ] AK-16: Angenommen der beste Nutzer erreicht die Schwelle und den Mindestabstand, wenn der Turn verarbeitet wird, dann läuft er mit dessen Nutzer und Rolle wie heute (PROJ-43). In allen anderen Fällen läuft er als Gast wie heute, ohne Rückfrage.
- [ ] AK-17: Angenommen PROJ-157 (Halluzination in der Folgefrage) prüft, ob ein Sprecher erkannt ist, wenn das Feature aktiv ist, dann gilt dafür die neue Entscheidung aus AK-16 statt des bloßen Vergleichs mit `SPEAKER_THRESHOLD`.
- [ ] AK-18: Angenommen ein Gerät hat in der Gerätekonfiguration keine eigenen Werte, wenn das Gateway startet, dann läuft es ohne Fehler mit den globalen Werten. Ungültige Werte (keine Zahl, außerhalb 0–1) werden mit einer Warnung im Log ignoriert, und es gilt der globale Wert.
- [ ] AK-19: Angenommen ein Nutzer hat gerade am Gerät nachgelernt, wenn danach eine neue Sitzung (neues Wake-Word) an einem beliebigen Gerät beginnt, dann nutzt sie bereits die neuen Proben, ohne Neustart des Gateways.

### Log
- [ ] AK-20: Angenommen ein Wyoming-Turn mit Sprecher-Erkennung, wenn die Erkennung fertig ist, dann steht eine Logzeile auf Info-Ebene im Log mit: Sitzung, Gerät, bester Nutzer und Wert, zweitbester Nutzer und Wert (falls vorhanden), Abstand, angewandte Schwelle, angewandter Mindestabstand, verglichene Probenquelle (Gerät oder alle) und Entscheidung (erkannt/Gast). Stimmprobendaten selbst stehen nicht im Log.

### Übersicht und Löschen
- [ ] AK-21: Angenommen ein Nutzer mit Stimmproben, wenn er seine Profileinstellungen öffnet, dann sieht er eine Liste seiner Probenquellen mit Name (WebApp oder Gerätename), Anzahl der Proben und Datum der Aufnahme. Jede Zeile hat einen Löschknopf mit Rückfrage.
- [ ] AK-22: Angenommen ein Nutzer löscht die Proben einer Quelle, wenn er bestätigt, dann sind nur diese Proben weg. Hat er danach gar keine Proben mehr, gilt er als nicht eingelernt (wie heute nach dem Löschen des Profils).
- [ ] AK-23: Angenommen ein Admin öffnet die bestehende Übersicht der Stimmprofile, wenn sie lädt, dann zeigt sie pro Nutzer zusätzlich die Probenquellen mit Anzahl. Das Löschen dort löscht weiter das ganze Profil.
- [ ] AK-24: Angenommen ein Gerät wird aus der Gerätekonfiguration entfernt, wenn Proben von diesem Gerät existieren, dann bleiben sie erhalten, werden in der Liste als „unbekanntes Gerät“ angezeigt, sind löschbar und zählen beim Vergleich an anderen Geräten zu „alle Proben“.

### Sprache
- [ ] AK-25: Angenommen ein Nutzer mit Spracheinstellung Englisch, wenn er am Gerät nachlernt, dann sagt Alice Einleitung, Sätze und Hinweise auf Englisch an, und die WebApp zeigt sie auf Englisch. Ohne Spracheinstellung gilt Deutsch. Alle neuen Texte der WebApp laufen über die i18n-Schicht.

### Live-Tests nach Deploy
- [ ] AK-26 (Live-Test nach Deploy): Angenommen der Nutzer hat am Voice PE im Büro nachgelernt und die Schwelle des Geräts anhand von AK-7 und AK-20 gesetzt, wenn er dort 10 Turns spricht, dann werden mindestens 9 als er erkannt.
- [ ] AK-27 (Live-Test nach Deploy): Angenommen eine nicht eingelernte Stimme (eine zweite Person oder Radio/Fernseher), wenn sie am Voice PE im Büro 10 Turns spricht, dann wird sie in keinem Turn als Haushaltsmitglied erkannt.
- [ ] AK-28 (Live-Test nach Deploy, Messwert): Angenommen ein zweites Voice PE ohne eigene Proben, wenn der Nutzer dort 10 Turns spricht, dann wird die Anzahl erkannter Turns in `design.md` festgehalten. Ziel: mindestens 7. Ein Unterschreiten blockiert die Abnahme nicht, ist aber ein Hinweis, dort nachzulernen.

## Edge Cases
- EC-1: Das Wake-Word wird im Zeitfenster nicht gesagt. Dann läuft das Fenster nach 2 Minuten ab (AK-8), und das Gerät arbeitet wieder normal.
- EC-2: Während des Zeitfensters spricht jemand anderes am Gerät das Wake-Word. Die Aufnahmen werden trotzdem dem Nutzer zugeordnet, der das Fenster geöffnet hat. Der Probesatz (AK-7) zeigt dann einen schlechten Wert, und der Nutzer kann abbrechen oder neu einlernen. Eine Sprecherprüfung während des Einlernens gibt es nicht.
- EC-3: Am Gerät läuft schon eine Sitzung, wenn das Fenster geöffnet wird. Das Nachlernen beginnt erst mit dem nächsten Wake-Word. Die laufende Sitzung wird nicht abgebrochen.
- EC-4: Das Gerät ist nicht erreichbar oder spricht nicht mit dem Gateway. Das Fenster läuft ab (AK-8). Die WebApp zeigt, dass am Gerät nichts ankam.
- EC-5: Der Nutzer schließt den Browser während des Ablaufs. Der Ablauf am Gerät läuft bis zum Ende oder bis zum Ablauf des Fensters weiter. Das Ergebnis des Probesatzes ist danach nicht mehr sichtbar, die Proben werden aber gespeichert, wenn alle 5 Sätze und der Probesatz aufgenommen wurden.
- EC-6: Die Sprecher-Erkennung ist abgeschaltet oder das Modell nicht geladen. Dann kann das Nachlernen nicht gestartet werden: Die API lehnt ab, und die WebApp zeigt, dass die Sprecher-Erkennung nicht verfügbar ist.
- EC-7: Zwei Nutzer erreichen fast denselben Wert über der Schwelle. Dann greift der Mindestabstand (AK-15), und der Turn läuft als Gast.
- EC-8: Der Probesatz zeigt „würde nicht erkannt“. Die Proben werden trotzdem gespeichert (sie sind immer noch näher am Gerät als die WebApp-Proben). Die WebApp schlägt vor, die Schwelle des Geräts anzupassen oder neu einzulernen.

## Technische Anforderungen
- Die Sprecher-Erkennung bleibt im bestehenden Zeitbudget pro Turn (heute 2 s). Der Vergleich mit Proben pro Gerät und den besten 3 Treffern darf die Antwortzeit nicht merklich erhöhen.
- Testbar ohne GPU und Audio-Hardware: Die Entscheidungsregel (AK-12 bis AK-17) arbeitet auf Embeddings und lässt sich mit festen Vektoren testen. Den Ablauf am Gerät (AK-6 bis AK-11) testet die Factory mit der bestehenden Fake-STT-Engine und gemockter Embedding-Berechnung, wie in `tests/test_wyoming_transport.py`.
- Schwelle und Mindestabstand pro Gerät stehen in der Gerätekonfiguration (`device-mapping.yaml`); die Beispieldatei dokumentiert die neuen Felder.
- Keine echten Gerätenamen, IPs oder Stimmdaten in Tests, Beispielen oder Doku (öffentliches Repo).

## Offene Fragen
- Keine

## Product Decisions
- Hauptursache ist der Unterschied zwischen Browser-Mikrofon und Voice-PE-Mikrofon: Alle heutigen Profile stammen aus der WebApp. Wichtigster Hebel sind deshalb Proben vom Gerät, nicht nur Schwellen-Tuning (2026-12-21).
- Nachlernen am Gerät startet aus der WebApp: Das löst das Henne-Ei-Problem, weil das bestehende Geräte-Enrollment einen erkannten Admin braucht. Automatisches Lernen aus erkannten Turns ist ausgeschlossen, weil eine Fehlzuordnung das Profil verderben würde (2026-12-21).
- Proben pro Gerät, bestehende Proben bleiben: Ein Mittelwert über Browser- und Geräteproben würde den Wert senken, ein Ersetzen würde Geräte ohne eigene Proben verschlechtern. Ohne eigene Proben vergleicht ein Gerät mit allen Proben. Durch „beste 3 Treffer“ gewinnen dabei meist die Proben eines anderen Voice PE (2026-12-21).
- Nachlernen an jedem Gerät ist nicht Pflicht: Die Hardware ist gleich, nur der Raum unterscheidet sich. Ein eingelerntes Gerät sollte den anderen helfen; bei Räumen mit starkem Hall wird gezielt nachgelernt (2026-12-21).
- Mittelwert der besten 3 Treffer, Schwelle pro Gerät, Mindestabstand zum Zweitbesten: robuster gegen einzelne schlechte Proben und gegen Verwechslung, wenn die Schwelle tiefer liegt. Die Entscheidung bleibt binär ohne Rückfrage (2026-12-21).
- Werte werden von Hand gesetzt, mit Logzeile pro Turn und Probesatz als Hilfe: keine Einstellseite und keine automatische Kalibrierung (2026-12-21).
- Ablauf: Zeitfenster 2 Minuten, 5 Sätze wie beim WebApp-Enrollment, Probesatz vor dem Speichern, Gerät während des Fensters exklusiv. Berechtigung wie beim WebApp-Enrollment über `allow_voice_enrollment`; jeder lernt nur die eigene Stimme ein (2026-12-21).
- Kein Verwechslungstest mit zwei eingelernten Personen im Live-Test: Zurzeit ist nur ein Haushaltsmitglied eingelernt (Entwicklungsphase). Den Mindestabstand prüft die Factory mit festen Vektoren; live zählt, dass fremde Stimmen Gast bleiben (2026-12-21).
