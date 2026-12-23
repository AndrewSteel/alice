# PROJ-172: Stoppwort und Wake-Word während Denken und Ausgabe am Voice PE

**Erstellt:** 2026-12-23
**Phase:** 4.4

<!-- Der Status steht nur in features/INDEX.md. Diese Datei schreibt nur der Mensch (/write-spec, /refine). -->

## Ausgangslage

Die Firmware (`devices/ha-voice-pe/`) schaltet das Mikrofon am Ende der Aufnahme ab und erst am Sitzungsende wieder ein. Solange Alice denkt (Ring dreht gegen den Uhrzeigersinn) und spricht, hört das Gerät deshalb nichts: weder ein Stoppwort noch das Wake-Word. Wer Alice mitten in einer langen Antwort stoppen will, kann nur warten oder das Gerät per Taste bedienen. Der Ausschluss kam mit PROJ-42 bewusst, weil man annahm, Alices eigene Stimme ließe sich nicht herausfiltern.

Das Voice PE hat jedoch einen Audio-Chip mit Echo-Unterdrückung, und das Standard-Paket der Firmware lässt das Mikrofon beim Abspielen laufen. Es enthält ein Wake-Word-Modell „stop“, das bei Timer-Klingeln und längerer Ausgabe aktiv ist und komplett auf dem Gerät läuft. Diese Spec nutzt das: Das Mikrofon bleibt während Denken und Ausgabe an, die Erkennung läuft auf dem Gerät.

Stoppwörter in den Turns, in denen das Mikrofon ohnehin an ist (erster Turn, Folgefrage), regelt PROJ-170 im Gateway.

## Abhängigkeiten
- Benötigt: PROJ-42 (HA-Voice-Integration, eigene Firmware `wyoming_satellite`)
- Verwandt: PROJ-170 (Stoppwörter im ersten Turn und in der Folgefrage, Gateway; Erkennung dort per Whisper)
- Verwandt: PROJ-169, PROJ-171 (gleiche Firmware-Komponente, gleiche Bauweise)
- Verwandt: PROJ-85 (Timer-Klingeln hat Vorrang, siehe EC-3)

## User Stories
- Als Haushaltsmitglied möchte ich Alice mitten in einer langen Antwort mit „Stopp“ unterbrechen, damit sie sofort still ist und ich nicht warten muss.
- Als Haushaltsmitglied möchte ich Alice beim Denken oder Sprechen mit „Hey Jarvis“ unterbrechen und direkt eine neue Frage stellen.
- Als Haushaltsmitglied möchte ich, dass Alices eigene Stimme sich nicht selbst unterbricht.

## Außerhalb des Umfangs
- Deutsche Stoppwörter über das Modell „stop“ hinaus („halt“, „ruhe“, „hör auf“ …) während Denken und Ausgabe; das bräuchte Spracherkennung im Gateway oder ein eigenes Modell (spätere Stufe, 2026-12-23).
- Stoppwörter im ersten Turn und in der Folgefrage (PROJ-170).
- Mikrofon-Streaming ans Gateway während der Ausgabe.
- Änderungen an Gateway, Agent und WebApp (Dazwischenreden dort bleibt wie heute).
- Änderungen an Stille-Erkennung, Höchstdauer (PROJ-169) und Wake-Melodie-Sperre (PROJ-171) im ersten Turn.
- Ansage oder Ton nach dem Abbruch.
- Training eigener Wake-Word-Modelle.

## Akzeptanzkriterien
- [ ] AK-1: Angenommen eine Sitzung in der Phase „Denken“ (Aufnahme beendet, Antwort steht aus), wenn das Mikrofon geprüft wird, dann läuft es und das Gerät wertet Wake-Word und Stop-Modell aus.
- [ ] AK-2: Angenommen Alice gibt eine Antwort aus, wenn das Mikrofon geprüft wird, dann läuft es weiter und das Gerät wertet Wake-Word und Stop-Modell aus.
- [ ] AK-3: Angenommen Alice gibt eine Antwort aus, wenn das Stop-Modell auslöst, dann stoppt die Ausgabe, die Verbindung zum Gateway wird beendet, der Ring geht aus, das Gerät ist wieder auf Wake-Word, und es wird nichts gesprochen.
- [ ] AK-4: Angenommen Alice denkt noch (noch keine Ausgabe), wenn das Stop-Modell auslöst, dann endet die Sitzung wie in AK-3; eine später eintreffende Antwort wird nicht mehr ausgegeben.
- [ ] AK-5: Angenommen Alice gibt eine Antwort aus oder denkt, wenn „Hey Jarvis“ erkannt wird, dann bricht die Ausgabe ab, die laufende Sitzung endet, und eine neue Sitzung beginnt (Wake-Melodie, Aufnahme wie nach dem Wake-Word im Ruhezustand, inkl. PROJ-171).
- [ ] AK-6: Angenommen der Nutzer stoppt Alice während der Ausgabe, wenn das Gerät wieder auf Wake-Word ist, dann ist das Mikrofon an, das Wake-Word löst eine neue Sitzung aus, und es folgt keine Folgefrage der abgebrochenen Sitzung.
- [ ] AK-7: Angenommen eine Sitzung nach einer abgeschlossenen Antwort, wenn die Folgefrage-Phase beginnt (Mikrofon-Aufnahme für Sprache), dann ist das Stop-Modell nicht aktiv (dort gilt PROJ-170) und löst nichts aus.
- [ ] AK-8: Angenommen das Stop-Modell war während Denken oder Ausgabe aktiv, wenn die Sitzung endet oder die Folgefrage beginnt, dann ist es wieder in dem Zustand, den das Standard-Paket im Ruhezustand vorgibt (kein Dauerzustand „aktiv“, das Klingeln-Verhalten für Timer bleibt wie heute).
- [ ] AK-9: Angenommen ein Timer klingelt am Gerät, wenn „Stopp“ gesagt wird, dann verhält sich das Gerät wie heute (Timer stoppt über das Paket); der Abbruch einer Alice-Sitzung löst den Timer nicht zusätzlich aus und umgekehrt.
- [ ] AK-10: Angenommen die Gerätekonfiguration, wenn das Verhalten ausgeschaltet wird (Einstellung pro Gerät, z. B. `mic_during_output: false`), dann bleibt das Mikrofon während Denken und Ausgabe aus wie heute (Rückfall ohne Neu-Entwicklung).
- [ ] AK-11: Angenommen die Beispielkonfiguration und die Geräte-README, wenn sie gelesen werden, dann beschreiben sie die Einstellung aus AK-10, die Vorgabe (an), die beiden Auslöser (Stop-Modell, Hey Jarvis) und dass die „Known limitations“ („No barge-in“) angepasst sind.
- [ ] AK-12: Angenommen die Firmware wird mit der Beispielkonfiguration und beiden Gerätedateien gebaut (`esphome config` und Kompilieren), wenn der Build läuft, dann endet er ohne Fehler.
- [ ] AK-13 (Live-Test nach Deploy): Angenommen beide Voice PE mit der neuen Firmware, wenn Alice eine lange Antwort (> 10 s) ausgibt und der Nutzer „Stop“ sagt, dann ist Alice binnen etwa 1 s still, der Ring geht aus, und das Gerät reagiert danach auf „Hey Jarvis“.
- [ ] AK-14 (Live-Test nach Deploy): Angenommen beide Voice PE, wenn Alice denkt (Anfrage mit längerer Wartezeit) und der Nutzer „Stop“ sagt, dann endet die Sitzung ohne Ausgabe.
- [ ] AK-15 (Live-Test nach Deploy): Angenommen beide Voice PE, wenn Alice spricht und der Nutzer „Hey Jarvis“ sagt, dann bricht sie ab und hört die neue Frage an; die neue Frage wird beantwortet.
- [ ] AK-16 (Live-Test nach Deploy, Abnahmeschwelle): Angenommen beide Voice PE mit der neuen Firmware, wenn jedes Gerät 10 normale Antworten (verschiedene Lautstärken, mindestens 3 davon länger als 10 s) ausgibt, ohne dass jemand „Stop“ oder „Hey Jarvis“ sagt, dann bricht höchstens 1 von 10 pro Gerät ungewollt ab. Wird die Schwelle verfehlt, wird das Verhalten über AK-10 abgeschaltet und das Feature zurückgestellt.
- [ ] AK-17 (Live-Test nach Deploy): Angenommen ein Timer klingelt am Gerät, wenn der Nutzer „Stop“ sagt, dann stoppt der Timer wie heute (AK-9).

## Edge Cases
- EC-1: Das Stop-Modell ist ein englisches Wort-Modell. „Stopp“ auf Deutsch löst es nur zum Teil aus; das ist hingenommen. Die Abnahme (AK-13) prüft „Stop“, „Stopp“ wird beobachtet und im Deploy festgehalten.
- EC-2: Alices eigene Stimme löst das Stop-Modell oder das Wake-Word aus (Echo-Rest): ungewollter Abbruch. AK-16 begrenzt das; bei Überschreitung Rückfall (AK-10).
- EC-3: Ein Timer klingelt während einer Alice-Antwort. Das Paket behandelt „Stop“ (Timer stoppen) wie heute; was zusätzlich mit der Sitzung passiert, ist offen für die Umsetzung, solange nichts hängen bleibt (kein Ton, Ring aus oder Sitzung läuft sauber weiter).
- EC-4: „Hey Jarvis“ oder „Stop“ wird erkannt, während das Gateway gerade das letzte Audiostück schickt. Spätes Audio nach dem Abbruch wird verworfen und nicht ausgegeben.
- EC-5: Der Nutzer sagt „Stop“ in der Aufnahmephase (Mikrofon-Streaming läuft). Das Stop-Modell löst dort nicht aus (AK-7); die Behandlung liegt bei PROJ-170.
- EC-6: Stummschalter am Gerät (Mikrofon stumm): Das Mikrofon läuft nicht, also gibt es auch keinen Abbruch per Wort; wie heute.
- EC-7: Dauerlärm oder Fernsehton in der Nähe löst „Stop“ aus: Abbruch ohne Folgen, hingenommen.
- EC-8: Der Abbruch erfolgt, während das Gateway noch eine Anfrage am Agenten laufen hat. Der Agent darf die Anfrage zu Ende rechnen oder abbrechen; es darf nichts mehr am Gerät ausgegeben werden und kein Fehler im Gateway-Log entstehen, der nicht auch bei anderen Verbindungsabbrüchen auftritt.

## Technische Anforderungen
- Änderung nur an der Firmware-Komponente und den Gerätedateien unter `devices/ha-voice-pe/`; Gateway, Agent und WebApp bleiben unverändert.
- Die Erkennung läuft auf dem Gerät (Wake-Word und Stop-Modell), kein Mikrofon-Streaming ans Gateway während Denken und Ausgabe.
- Die Gerätedateien `espHome-*.yaml` sind gitignored; Werte darin werden lokal angepasst. Keine Zugangsdaten und keine Adressen im Repo.
- Ausgabe der Konfiguration (`esphome config`) wird nicht ausgegeben oder committet (enthält Zugangsdaten).

## Offene Fragen
- [ ] Ob das Stop-Modell mit dem Echo-Rest in der Praxis ausreichend genau ist und ob das Mikrofon während Ausgabe die Wake-Melodie/Ausgabe-Pipeline stört (I2S-Bus, siehe Kommentare in `espHome.example.yaml`), zeigt erst der Bau und Live-Test. Erwartet als Befund in `design.md`/Deploy-Notiz, nicht als Blocker für den Start.

## Product Decisions
- Erkennung auf dem Gerät mit Stop-Modell und Wake-Word statt Streaming ans Gateway: schnell, klein, nutzt die vorhandene Echo-Unterdrückung des Geräts; deutsche Stoppwörter während Denken und Ausgabe sind eine spätere Stufe (2026-12-23).
- „Hey Jarvis“ während Denken und Ausgabe startet eine neue Sitzung: verhält sich wie am Standardgerät und passt zum vorhandenen Handler (2026-12-23).
- Abnahme per Fehlauslösungs-Schwelle (höchstens 1 von 10 pro Gerät), sonst Rückfall auf Mikrofon aus über eine Einstellung pro Gerät: Die Echo-Unterdrückung ist unbewiesen; ein Rückweg ohne Neubau begrenzt das Risiko (2026-12-23).
- Das Stop-Modell gilt nicht in der Folgefrage-Aufnahme: Dort greift PROJ-170 mit der Liste aus dem Gateway (2026-12-23).
- Lokal gebaut statt über die Software Factory, wie PROJ-169 und PROJ-171: Die Factory kann die Firmware weder kompilieren noch am Gerät prüfen; Gerätedateien und Flashen liegen beim Menschen (2026-12-23).
