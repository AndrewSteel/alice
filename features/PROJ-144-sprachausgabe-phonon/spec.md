# PROJ-144: Sprachausgabe auf Phonon 40m Multilingual

**Erstellt:** 2026-11-29
**Phase:** 4.5

<!-- Der Status steht nur in features/INDEX.md. Diese Datei schreibt nur der Mensch (/write-spec, /refine). -->

## Hintergrund

Die Sprachausgabe (TTS) von Alice läuft heute über Piper (`wyoming-piper`, Stimme `de_DE-thorsten-high`). Piper spricht nur Deutsch. Nutzer können aber seit PROJ-63/PROJ-64 auch Englisch als Sprache einstellen; Alice antwortet dann auf Englisch, die Antwort wird jedoch mit der deutschen Stimme vorgelesen.

Phonon 40m Multilingual (Gradium, Oktober 2026) ist ein kleines TTS-Modell (40 M Parameter), das mit einem Modell Englisch, Französisch, Deutsch, Spanisch und Portugiesisch spricht, über 100 eingebaute Stimmen mitbringt, beim Erzeugen streamt und auf der CPU läuft. Lizenz CC BY-NC 4.0 (nicht-kommerziell; für Alice als privates System zulässig). Die Modelle bzw. deutschen Stimmen werden von Hugging Face geladen und benötigen dafür einen Hugging-Face-Token.

Piper wird vollständig durch Phonon ersetzt.

## Abhängigkeiten
- Baut auf: PROJ-40 (Speech Gateway), PROJ-41 (WebApp-Voice), PROJ-42 (HA Voice PE), PROJ-48 (Wartebotschaft), PROJ-43 (Sprecher-Erkennung), PROJ-63/PROJ-64 (Sprache je Nutzer) — alle deployed
- Keine Abhängigkeit von anderen Phase-4-Features

## User Stories
- Als Nutzer mit eingestellter Sprache Englisch möchte ich Alices Antworten mit einer englischen Stimme hören, damit sie verständlich und natürlich klingen.
- Als Nutzer mit eingestellter Sprache Deutsch möchte ich Alices Antworten weiterhin mit einer deutschen Stimme hören — in der WebApp und am Voice PE.
- Als Admin möchte ich die Stimme je Sprache in der Konfiguration festlegen und ohne Codeänderung tauschen können, damit ich nach dem Deploy die passende Stimme auswählen kann.
- Als Admin möchte ich, dass Piper komplett aus dem System verschwindet, damit kein ungenutzter Dienst weiterläuft.

## Außerhalb des Umfangs
- Mehrsprachige Spracherkennung (STT bleibt fest auf Deutsch) — eigenes Feature
- Übersetzung der festen Systemtexte (Wartebotschaft, gesprochene Fehlermeldungen, Dialog zur Stimm-Registrierung) in die Nutzersprache — eigenes Feature
- Stimmenwahl pro Nutzer (z. B. in den Einstellungen) — eigenes Feature, falls gewünscht
- Fallback auf Piper oder einen anderen TTS-Dienst
- Unterschiedliche Stimmen für WebApp und Voice PE
- Löschen der alten Piper-Stimmendateien auf dem Server (macht der Mensch nach dem Deploy)
- Auswahl der konkreten Stimmen (macht der Mensch nach dem Deploy, siehe AK-14)

## Akzeptanzkriterien

### Sprache und Stimme
- [ ] AK-1: Angenommen ein angemeldeter WebApp-Nutzer hat die Sprache `en`, wenn er eine Voice-Anfrage stellt, dann wird die LLM-Antwort mit der für Englisch konfigurierten Phonon-Stimme in englischer Sprache synthetisiert.
- [ ] AK-2: Angenommen ein angemeldeter WebApp-Nutzer hat die Sprache `de` oder keine Sprache eingestellt, wenn er eine Voice-Anfrage stellt, dann wird die LLM-Antwort mit der für Deutsch konfigurierten Phonon-Stimme synthetisiert.
- [ ] AK-3: Angenommen am Voice PE wird ein Sprecher mit der Sprache `en` erkannt, wenn er eine Anfrage stellt, dann wird die LLM-Antwort mit der englischen Stimme synthetisiert.
- [ ] AK-4: Angenommen am Voice PE wird kein Sprecher erkannt, wenn eine Anfrage gestellt wird, dann wird die Antwort mit der deutschen Stimme synthetisiert.
- [ ] AK-5: Angenommen die Sprache eines Nutzers ist eine, die Phonon nicht unterstützt oder für die keine Stimme konfiguriert ist, wenn eine Antwort synthetisiert wird, dann wird die deutsche Stimme verwendet und der Fallback geloggt.
- [ ] AK-6: Angenommen eine Englisch sprechende Sitzung, wenn das Gateway einen festen deutschen Systemtext spricht (Wartebotschaft aus PROJ-48, gesprochene Fehlermeldung, Dialog zur Stimm-Registrierung aus PROJ-64), dann wird dieser Text mit der deutschen Stimme synthetisiert.
- [ ] AK-7: Angenommen die Stimme je Sprache ist in der Konfiguration des Dienstes festgelegt, wenn der Admin die Stimme ändert und den Dienst neu startet, dann wird die neue Stimme verwendet — ohne Code- oder Image-Änderung.

### Audio-Ausgabe
- [ ] AK-8: Angenommen eine Voice-Anfrage aus der WebApp, wenn die Antwort synthetisiert wird, dann streamt das Gateway Audio-Chunks satzweise, sobald sie erzeugt sind (nicht erst nach dem kompletten Satz), meldet die tatsächliche Abtastrate vor dem ersten Chunk, und die WebApp spielt das Audio mit dieser Rate korrekt ab (keine falsche Tonhöhe/Geschwindigkeit).
- [ ] AK-9: Angenommen eine Anfrage vom Voice PE, wenn die Antwort synthetisiert wird, dann kommt das Audio im vom Gerät erwarteten Format (48 kHz) an.
- [ ] AK-10: Angenommen eine laufende Sprachausgabe, wenn der Nutzer unterbricht (Barge-In), dann bricht die Wiedergabe ab wie bisher; es wird danach kein Audio der abgebrochenen Antwort mehr gesendet.
- [ ] AK-11: Angenommen der TTS-Dienst ist nicht erreichbar oder die Synthese schlägt fehl, wenn das Gateway eine Antwort sprechen will, dann verhält es sich wie heute bei einem Piper-Ausfall: Fehler loggen, Sprachverbindung schließen, die WebApp zeigt den Fehler an.

### Piper entfernen
- [ ] AK-12: Angenommen das Feature ist umgesetzt, wenn das Repo durchsucht wird, dann gibt es keinen `wyoming-piper`-Container, keinen Compose-Eintrag, keinen Makefile-Eintrag und keine Piper-Konfiguration (z. B. `PIPER_URI`) mehr; Frontend- und Gateway-Kommentare, die Piper als TTS nennen, sind angepasst; README/Doku nennen Phonon statt Piper.
- [ ] AK-13: Angenommen der Hugging-Face-Token wird benötigt, wenn das Repo durchsucht wird, dann steht der Token nur in der (gitignorierten) `.env`; die `.env.example` enthält einen Platzhalter mit Erklärung.

### Live-Tests nach Deploy
- [ ] AK-14 (Live-Test nach Deploy): Der Mensch hört verfügbare Phonon-Stimmen an, wählt je eine deutsche und eine englische Stimme (bevorzugt weiblich) und trägt sie in die Konfiguration ein.
- [ ] AK-15 (Live-Test nach Deploy): In der WebApp und am Voice PE klingt eine deutsche und eine englische Antwort korrekt (richtige Sprache, Tonhöhe, Geschwindigkeit, keine Aussetzer zwischen Sätzen).
- [ ] AK-16 (Live-Test nach Deploy): Der erste Audio-Chunk eines kurzen Satzes kommt am Gateway in ≤ 0,5 s nach der Synthese-Anfrage (Piper heute ca. 0,47 s, PROJ-48); das Gesamtbudget < 3 s vom Ende der Spracheingabe bis zum ersten Ton (PROJ-41) wird weiter eingehalten.
- [ ] AK-17 (Live-Test nach Deploy): Während einer Sprachausgabe belegt Phonon keinen GPU-Speicher (z. B. `nvidia-smi`).

## Edge Cases
- EC-1: Hugging Face ist beim Start des TTS-Dienstes nicht erreichbar bzw. der Token fehlt oder ist ungültig, und die Modelle sind noch nicht lokal vorhanden → der Dienst meldet einen klaren Fehler im Log; das Gateway verhält sich wie in AK-11. Sind die Modelle schon lokal vorhanden, startet der Dienst ohne Hugging Face.
- EC-2: Die Sprache des Nutzers ändert sich während einer laufenden Voice-Sitzung (z. B. in den Einstellungen) → spätestens ab der nächsten Anfrage gilt die neue Sprache; eine bereits laufende Antwort wird nicht umgeschaltet.
- EC-3: Eine LLM-Antwort enthält einzelne fremdsprachige Wörter (z. B. englische Fachbegriffe in einer deutschen Antwort) → die ganze Antwort wird mit der Stimme der Nutzersprache gesprochen, kein Stimmwechsel innerhalb eines Satzes.
- EC-4: Leerer oder nur aus Leerzeichen bestehender Satz → keine Synthese, kein Fehler (wie heute).
- EC-5: Sehr langer Satz → wird vollständig synthetisiert und gestreamt, ohne Abbruch.
- EC-6: Am Voice PE wechselt der erkannte Sprecher zwischen zwei Anfragen (Nutzer `de`, dann Nutzer `en`) → jede Antwort bekommt die Stimme des jeweils erkannten Sprechers.
- EC-7: Mehrere gleichzeitige Voice-Sitzungen (WebApp und Voice PE, verschiedene Sprachen) → jede Sitzung bekommt ihre eigene Stimme, keine Vermischung.
- EC-8: Mode 1 der WebApp (Spracheingabe → Text, ohne Sprachausgabe) → unverändert, keine Synthese.

## Technische Anforderungen
- TTS-Modell: **Phonon 40m Multilingual** (nicht die Einzelsprach-Modelle).
- Phonon läuft auf der **CPU** und belegt keinen VRAM (die GPU teilt sich qwen3, Whisper und die DMS-Läufe).
- Lokal, ohne Cloud-Aufruf zur Laufzeit; Hugging Face nur zum Laden der Modelle/Stimmen.
- Hinweis: Das Ollama-Paket `phonon:40m-multilingual` setzt laut Ollama-Bibliothek Apple Silicon voraus; auf dem Linux-Server muss Phonon anders betrieben werden (Entscheidung der Factory im Design).
- Kein Fallback auf Piper; Piper wird vollständig entfernt.
- Testbarkeit: Die Factory testet mit einem gemockten TTS-Dienst bzw. einer Testinstanz ohne echten Hugging-Face-Download; Klangqualität, Latenz und GPU-Freiheit sind Live-Tests (AK-14 bis AK-17).

## Offene Fragen
- [ ] Falls die CPU das Latenzbudget aus AK-16 nicht schafft: GPU-Betrieb oder andere Maßnahme? Entscheidung des Menschen nach dem Live-Test (nicht blockierend).

## Product Decisions
- Phase 4.5, Priorität P2, ohne Abhängigkeit von anderen Phase-4-Features: betrifft nur die Sprachausgabe im Speech-Gateway (2026-11-29)
- Die Sprachausgabe folgt der Nutzersprache: englisch eingestellte Nutzer sollen nicht mit deutscher Stimme hören (2026-11-29)
- Nutzersprache: WebApp = angemeldeter Nutzer, Voice PE = erkannter Sprecher, sonst Deutsch (seit PROJ-43 gibt es keinen Standard-Nutzer je Gerät) (2026-11-29)
- Die Stimme richtet sich nach der Sprache des gesprochenen Textes: die festen Systemtexte bleiben deutsch und werden mit der deutschen Stimme gesprochen; ihre Übersetzung ist ein eigenes Feature (2026-11-29)
- Eine feste Stimme je Sprache, gleich für WebApp und Voice PE, per Konfiguration tauschbar; keine Stimmenwahl pro Nutzer. Die konkreten Stimmen wählt der Mensch nach dem Deploy (2026-11-29)
- Multilingual-Modell statt Einzelsprach-Modell: ein Modell für alle Sprachen, ausdrücklicher Wunsch des Menschen (2026-11-29)
- Piper vollständig entfernen, kein Fallback: einfacher, kein ungenutzter Dienst (2026-11-29)
- Phonon auf der CPU, Latenz nicht schlechter als Piper (≤ 0,5 s erster Chunk): die GPU bleibt für LLM, STT und DMS frei (2026-11-29)
