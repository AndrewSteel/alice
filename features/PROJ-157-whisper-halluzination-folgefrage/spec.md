# PROJ-157: Erfundene Whisper-Texte in der Folgefrage verwerfen

**Erstellt:** 2026-12-20
**Phase:** 4.4

<!-- Der Status steht nur in features/INDEX.md. Diese Datei schreibt nur der Mensch (/write-spec, /refine). -->

Nach einer Antwort hört das Speech-Gateway auf dem Wyoming-Weg (Voice PE) weiter zu, damit der Nutzer ohne neues Wake-Word nachfragen kann (Folgefrage). Jedes Audio ab `MIN_AUDIO_SECONDS` (0,5 s) geht an Whisper, und der erkannte Text geht an den Agenten, unabhängig davon, ob ein Sprecher erkannt wurde.

Im Voice-Test zu PROJ-154 AK-24 (2026-12-18) machte Whisper aus 1,6 s Geräusch „Bis zum nächsten Mal.“. Das ist eine bekannte Halluzination aus Untertitel-Trainingsdaten, wie „Vielen Dank fürs Zuschauen“. Die Sprecher-Ähnlichkeit lag bei 0,04 (Schwelle 0,75), der Text ging trotzdem an den Agenten. Dort löste er über den Schnellweg eine Timer-Antwort aus (PROJ-158). Am 2026-12-20 löste „Vielen Dank.“ als Folgefrage die Endlos-Runde aus PROJ-165 aus.

Dieses Feature verwirft solche Turns in der Folgefrage und beendet die Sitzung still.

## Abhängigkeiten
- Benötigt: PROJ-40 (Speech-Gateway, Wyoming-Weg mit Folgefrage)
- Benötigt: PROJ-43 (Sprecher-Erkennung): Sprecher-Ähnlichkeit und `SPEAKER_THRESHOLD`
- Verwandt: PROJ-165 (abgeschnittene LLM-Runde): Ein erkannter Sprecher, der „Vielen Dank.“ sagt, bekommt weiter eine Antwort
- Verwandt: PROJ-164 (Schnellweg-Prüfung, enthält PROJ-158): verhindert die Timer-Antwort auf der Agent-Seite

## User Stories
- Als Haushaltsmitglied möchte ich, dass Alice nach ihrer Antwort nicht auf Fernsehton oder Geräusche reagiert, die Whisper als „Bis zum nächsten Mal.“ oder „Vielen Dank fürs Zuschauen“ erkennt.
- Als Haushaltsmitglied möchte ich, dass ich mit erkannter Stimme weiter „Danke“ sagen kann und eine Antwort bekomme.
- Als Haushaltsmitglied mit unsicher erkannter Stimme möchte ich, dass meine echten Folgefragen nicht ignoriert werden, nur weil die Sprecher-Erkennung mich nicht erkennt.
- Als Admin möchte ich im Log sehen, welche Turns verworfen wurden, damit ich die Phrasenliste pflegen kann.

## Außerhalb des Umfangs
- Der WebApp-Sprachmodus (`ws_voice`). Dort ist der Nutzer per Login bekannt, und es gibt keine Sprecher-Ähnlichkeit.
- Der erste Turn nach dem Wake-Word. Der Nutzer hat Alice bewusst angesprochen.
- Auswertung von Whisper-Werten (`no_speech_prob`, `avg_logprob` o. Ä.) und Änderungen an der Transkription selbst.
- Verwerfen sehr kurzer Audios oder unbekannter Texte nur wegen fehlender Sprecher-Erkennung.
- Teiltreffer: Eine Phrase innerhalb eines längeren Satzes führt nicht zum Verwerfen.
- Prometheus-Metriken im Speech-Gateway (es hat heute keine).
- Verbesserung der Sprecher-Erkennung (PROJ-103) und Änderungen an `SPEAKER_THRESHOLD` oder `MIN_AUDIO_SECONDS`.
- Änderungen am Agenten (`alice-agent`) oder am Schnellweg.

## Akzeptanzkriterien

### Verwerfen
- [ ] AK-1: Angenommen eine Wyoming-Sitzung nach mindestens einer Antwort (Folgefrage), wenn der Whisper-Text einer Phrase der Liste entspricht und die Sprecher-Ähnlichkeit unter `SPEAKER_THRESHOLD` liegt, dann wird der Turn verworfen: kein Aufruf an `alice-agent`, keine Sprachausgabe, kein Fehlerton.
- [ ] AK-2: Angenommen ein Turn wurde nach AK-1 verworfen, wenn das Verwerfen abgeschlossen ist, dann beendet das Gateway die Sitzung wie nach dem Stille-Timeout, ohne weiter zuzuhören. Ein neues Anliegen braucht ein neues Wake-Word.
- [ ] AK-3: Angenommen eine Folgefrage mit einem Text aus der Liste, wenn die Sprecher-Ähnlichkeit mindestens `SPEAKER_THRESHOLD` erreicht (Sprecher erkannt), dann wird der Turn wie heute an `alice-agent` weitergegeben.
- [ ] AK-4: Angenommen der erste Turn nach dem Wake-Word, wenn sein Text einer Phrase der Liste entspricht, auch ohne erkannten Sprecher, dann wird er wie heute an `alice-agent` weitergegeben.
- [ ] AK-5: Angenommen eine Folgefrage ohne erkannten Sprecher, wenn ihr Text keiner Phrase der Liste entspricht (z. B. „Licht aus“), dann wird er wie heute an `alice-agent` weitergegeben.
- [ ] AK-6: Angenommen eine Folgefrage ohne erkannten Sprecher, wenn ihr Text eine Phrase nur enthält (z. B. „Tschüss, mach noch das Licht aus“), dann wird er wie heute an `alice-agent` weitergegeben.

### Vergleich
- [ ] AK-7: Angenommen die Phrase „Bis zum nächsten Mal“ in der Liste, wenn Whisper „Bis zum nächsten Mal.“, „bis zum nächsten mal!“, „Bis zum naechsten Mal“ oder „ Bis zum nächsten Mal … “ liefert, dann gilt das jeweils als Treffer. Groß- und Kleinschreibung, Satzzeichen, mehrfache und führende/folgende Leerzeichen sowie die Schreibweisen ä/ae, ö/oe, ü/ue und ß/ss spielen keine Rolle.
- [ ] AK-8: Angenommen die Liste enthält Phrasen für Deutsch und Englisch, wenn ein Text geprüft wird, dann wird er gegen die Phrasen aller Sprachen der Liste verglichen.

### Phrasenliste
- [ ] AK-9: Angenommen das Speech-Gateway startet, wenn die Phrasendatei im Config-Volume vorhanden und gültig ist, dann gelten ihre Phrasen. Die Datei ist nach Sprache gegliedert. Im Repo liegt eine Beispieldatei mit der Startliste unten, nach dem Vorbild der Barge-in-Phrasen (`interrupt-phrases.example.yaml`).
- [ ] AK-10: Angenommen die Phrasendatei fehlt, ist leer oder ungültig, wenn das Gateway startet, dann gilt eine eingebaute Rückfallliste mit derselben Startliste, und eine Warnung steht im Log. Das Gateway startet trotzdem.
- [ ] AK-11: Angenommen die Phrasendatei wurde geändert, wenn der Container neu startet, dann gelten die neuen Phrasen. Ein Neubau des Images ist nicht nötig.
- [ ] AK-12: Startliste Deutsch: „Bis zum nächsten Mal“, „Vielen Dank fürs Zuschauen“, „Danke fürs Zuschauen“, „Untertitel im Auftrag des ZDF“, „Untertitel der Amara.org-Community“, „Bis zum nächsten Video“, „Abonniert den Kanal“, „Tschüss“, „Vielen Dank“, „Danke“, „Bis dann“. Startliste Englisch: „Thank you for watching“, „Thanks for watching“, „See you next time“, „Bye“, „Thank you“, „Subtitles by the Amara.org community“.

### Nachvollziehbarkeit
- [ ] AK-13: Angenommen ein Turn wird verworfen, wenn das passiert, dann steht eine Logzeile auf Info-Ebene im Log mit Sitzung, Gerät, Turn-Nummer, Audiolänge in Sekunden, Sprecher-Ähnlichkeit und dem verworfenen Text.

### Live-Tests nach Deploy
- [ ] AK-14 (Live-Test nach Deploy): Angenommen eine Sprachsitzung mit Voice PE, wenn nach der Antwort im Raum der Fernseher läuft und Whisper daraus eine Phrase der Liste erkennt, dann reagiert Alice nicht. Im Log steht die Zeile aus AK-13, und die Sitzung ist beendet.
- [ ] AK-15 (Live-Test nach Deploy): Angenommen eine Sprachsitzung mit Voice PE und einem Sprecher, den die Erkennung sicher erkennt, wenn er nach der Antwort „Vielen Dank.“ sagt, dann antwortet Alice kurz (nach PROJ-165).

## Edge Cases
- EC-1: Die Sprecher-Erkennung ist abgeschaltet (keine Datenbank), noch nicht bereit, es gibt keine angelernten Stimmen, oder das Ergebnis kommt nicht rechtzeitig. Dann gilt der Sprecher als nicht erkannt, und AK-1 greift bei einem Listentreffer.
- EC-2: Whisper liefert einen leeren Text. Wie heute (Sitzung endet, „no speech“), unabhängig von diesem Feature.
- EC-3: In derselben Folgefrage läuft eine Timer-Ansage (PROJ-85: Melodie stoppen und Ablauf ansagen). Diese Behandlung kommt wie heute zuerst. Das Verwerfen betrifft nur Turns, die sonst an den Agenten gingen.
- EC-4: Eine laufende Anmeldung einer Stimme (Enrollment-Dialog). Die Turns des Anmeldedialogs werden nie verworfen.
- EC-5: Der Text ist eine Phrase aus der Barge-in-Liste (z. B. „Stopp“) und kommt während der Sprachausgabe. Barge-in bleibt unverändert. Dieses Feature betrifft nur die Folgefrage nach Ende der Antwort.
- EC-6: Mehrere Voice-PE-Geräte führen gleichzeitig Sitzungen. Jede Sitzung entscheidet für sich, und das Verwerfen beendet nur die eigene Sitzung.

## Technische Anforderungen
- Kein neuer Container. Änderung nur im Speech-Gateway.
- Testbar ohne GPU und Audio-Hardware mit der bestehenden Fake-STT-Engine (`stt.set_engine`) und gemockter Sprecher-Erkennung, wie in `tests/test_wyoming_transport.py`.
- Die neue Umgebungsvariable für den Pfad der Phrasendatei (falls nötig) kommt mit Standardwert in `.env.example`, wie `INTERRUPT_PHRASES_PATH`.

## Offene Fragen
- Keine.

## Product Decisions
- Verwerfen nur bei Listentreffer **und** nicht erkanntem Sprecher: Die Sprecher-Erkennung ist nur eingeschränkt zuverlässig (PROJ-103). Fehlende Erkennung allein würde echte Folgefragen ignorieren. Ein erkannter Sprecher bekommt auf „Danke“ weiter eine Antwort (PROJ-165) (2026-12-20).
- Nur Folgefragen, nicht der erste Turn: Nach dem Wake-Word hat der Nutzer Alice bewusst angesprochen (2026-12-20).
- Ganzer Text statt Teiltreffer: Ein Befehl mit Abschiedswort („Tschüss, mach noch das Licht aus“) muss ausgeführt werden (2026-12-20).
- „Vielen Dank“ und „Danke“ stehen auf der Liste: Sie sind häufige Halluzinationen, und für einen echten, aber unerkannten Sprecher ist das Ende der Sitzung nach einem Dank fast folgenlos (2026-12-20).
- Phrasenliste als Datei im Config-Volume wie die Barge-in-Phrasen: Ohne Neubau pflegbar, wenn neue Halluzinationen auftauchen (2026-12-20).
- Sitzung still beenden statt weiter zuhören: Laufender Fernsehton könnte weitere Halluzinationen erzeugen (2026-12-20).
- Nur Wyoming-Weg: Im WebApp-Sprachmodus gibt es keine Sprecher-Ähnlichkeit, und der angemeldete Nutzer soll auf „Danke“ weiter eine Antwort bekommen (2026-12-20).
- Verworfener Text im Log: Er stammt aus einer festen Phrasenliste und enthält keine privaten Inhalte (2026-12-20).
