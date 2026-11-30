# Architektur: PROJ-144 Sprachausgabe auf Phonon 40m Multilingual (#22)

**Spec:** [spec.md](spec.md) · **Stand:** 2026-11-29

## A) Betroffene Bausteine
```
alice-tts (Container, NEU, nur CPU)            docker/compose/automations/alice-tts/
+-- Phonon-Laufzeit (Python-Paket ptts, Rust, ohne PyTorch)
+-- Modell Phonon 40m Multilingual, je Sprache eine geladene Instanz
+-- Wyoming-Server (Port 10200, nur im Docker-Netz "automation", kein veröffentlichter Port)
+-- Stimme je Sprache aus der .env des Dienstes (TTS_VOICE_DE, TTS_VOICE_EN, …)
+-- Modell-Cache im Volume (/data), Download einmalig mit HF-Token

alice-speech-gateway (Container, geändert)
+-- tts.py: spricht mit alice-tts statt wyoming-piper, gibt die Sprache je Satz mit
+-- pipeline.py: Sprache je Anfrage (Nutzerprofil), Systemtexte immer Deutsch
+-- speaker_db.py: liest die Sprache des Nutzers aus alice.user_profiles
+-- config.py / .env.example: TTS_URI statt PIPER_URI

Frontend: hooks/useVoiceMode2.ts – Standard-Abtastrate 24 kHz, Kommentare
Entfernt: docker/compose/ai/piper/ (Container wyoming-piper), Makefile-Eintrag ai/piper
Doku: README.md, Architektur-Diagramme in docs/html, Kommentare in der Voice-PE-Firmware
PostgreSQL: keine Änderung (gelesen wird nur preferences->sprache in alice.user_profiles)
```

## B) Datenmodell
- Keine neuen Tabellen. Die Sprache eines Nutzers steht seit PROJ-63/64 in `alice.user_profiles.preferences.sprache` (`de`, `en`, ältere Einträge auch `deutsch`/`englisch`). Das Gateway liest sie bei jeder Anfrage frisch (EC-2: eine geänderte Sprache gilt ab der nächsten Anfrage).
- Modell und Stimmen liegen als Dateien im Volume des TTS-Dienstes (`/srv/hot/phonon` → `/data`). Der HF-Token steht nur in der `.env` des Dienstes auf dem Server.
- Die Stimmenwahl ist Konfiguration (Umgebungsvariablen), keine Datenbank.

## C) Abläufe
1. **Antwort sprechen (WebApp und Voice PE):** Das Gateway bestimmt am Anfang jeder Anfrage die Sprache:
   - WebApp: angemeldeter Nutzer (aus dem JWT) → seine Profilsprache.
   - Voice PE: erkannter Sprecher → seine Profilsprache; kein Sprecher erkannt (Gast) → Deutsch.
   - Keine Datenbank, kein Profil, unbekannter Wert → Deutsch.
   Jeder fertige Satz der LLM-Antwort geht mit dieser Sprache an alice-tts (eine kurze Wyoming-Verbindung pro Satz, wie bisher bei Piper).
2. **alice-tts:** wählt für die Sprache die geladene Modellinstanz und die konfigurierte Stimme. Ist die Sprache nicht geladen (vom Modell nicht unterstützt oder keine Stimme konfiguriert), nimmt er die deutsche Instanz und Stimme und loggt den Fallback (AK-5). Er streamt die Audio-Stücke (24 kHz, 16 bit, mono), sobald Phonon sie erzeugt (ca. 80 ms je Stück), nicht erst nach dem ganzen Satz.
3. **Systemtexte** (Wartebotschaft PROJ-48 inkl. Begrüßungs-Wartebotschaft, gesprochene Fehlermeldungen, Dialog zur Stimm-Registrierung, Timer-Ansagen) schickt das Gateway immer mit der Sprache Deutsch (AK-6).
4. **Ausgabeformat:** WebApp bekommt die echte Rate des Modells (24 kHz) vor dem ersten Audio-Stück gemeldet (`audio_format`) und spielt damit ab (AK-8). Das gilt jetzt auch, wenn die erste Ausgabe einer Sitzung eine gesprochene Fehlermeldung ist. Voice PE: das Gateway rechnet wie bisher auf 48 kHz um (AK-9).
5. **Barge-In:** unverändert. Bricht das Gateway einen Satz ab, schließt es die Verbindung zu alice-tts; der Dienst beendet dann die Erzeugung dieses Satzes (AK-10).
6. **Fehler:** alice-tts nicht erreichbar, meldet einen Fehler oder bricht ab → das Gateway wirft wie bisher den TTS-Fehler: loggen, Sprachverbindung schließen, WebApp zeigt den Fehler (AK-11). alice-tts nimmt Verbindungen sofort an und lädt die Stimmen im Hintergrund. Kann er das Modell nicht laden (Token fehlt/ungültig, Hugging Face nicht erreichbar und nichts im Cache, unbekannte deutsche Stimme), schreibt er einen klaren Fehler ins Log und versucht es jede Minute erneut; bis dahin beantwortet er jede Anfrage mit einem Wyoming-Fehler, und das Gateway verhält sich wie bei AK-11 (EC-1). Sobald das Laden klappt, arbeitet er ohne Neustart.

## D) Technische Entscheidungen
- **Eigener CPU-Dienst `alice-tts` statt Einbau ins Gateway**, weil das Gateway ein CUDA-Image mit GPU-Reservierung ist, Phonon aber ausdrücklich auf der CPU laufen soll; getrennt lässt sich der Dienst nach einem Stimmenwechsel allein neu starten (AK-7), ohne laufende Whisper-/Speaker-ID-Modelle neu zu laden. Er ersetzt `wyoming-piper` 1:1 als „TTS-Dienst“.
- **Python-Paket `ptts` (offizielle Phonon-Laufzeit, Rust, ohne PyTorch)** statt Ollama, weil das Ollama-Paket Apple Silicon voraussetzt. `ptts` bringt fertige Linux-Wheels mit (x86-64-v3, AVX2), lädt Modelle und Katalog-Stimmen selbst von Hugging Face und läuft nur auf der CPU (Gewichte q8_0) → kein VRAM (AK-17).
- **Wyoming-Protokoll zwischen Gateway und alice-tts**, weil das Gateway schon einen Wyoming-TTS-Client hat (Streaming in Stücken, eine Verbindung pro Satz); das Protokoll kennt eine Sprache je Anfrage. Der fertige Server `ptts-openai-server` kann nur eine Sprache je Prozess, das hätte zwei Container mit demselben Modell bedeutet.
- **Eine Modellinstanz je Sprache im selben Prozess**, weil Phonon die Text-Normalisierung (Zahlen, Abkürzungen) je Instanz festlegt. Das Modell ist klein (40 M Parameter, q8 ≈ 50 MB pro Instanz).
- **Modell auf einen Commit festgelegt** (`hf://gradium/phonon-40m-multilingual@<commit>`), weil `ptts` nur dann ohne Hugging Face aus dem Cache startet (EC-1) und weil sich Klang/Stimmen sonst unbemerkt ändern könnten. Der Mensch kann den Wert per `.env` ändern.
- **Stimme je Sprache in der `.env` von alice-tts** (`TTS_VOICE_DE`, `TTS_VOICE_EN`, weitere Sprachen nach demselben Muster). Leer bei Deutsch → Standardstimme des Modells; leer bei einer anderen Sprache → Fallback auf die deutsche Stimme (AK-5). Eine nicht existierende Stimme bei Deutsch verhindert das Laden (klarer Logeintrag, kein Sprechen bis zur Korrektur); bei anderen Sprachen wird sie geloggt und wie „nicht konfiguriert“ behandelt. Beim Start spricht der Dienst je Sprache einen kurzen Probesatz, damit Katalog-Stimmen schon geladen sind und die erste echte Antwort nicht wartet.
- **Sprache liest das Gateway selbst aus der Datenbank** (eigene Verbindung für Speaker-ID besteht schon), statt alice-chat-stream zu ändern: kein zweiter Dienst betroffen, frisch je Anfrage.
- **Bei Voice PE folgt die Sprache dem Nutzer, unter dem das Gateway die Anfrage an alice-chat-stream stellt** (erkannter Sprecher; wird in einer laufenden Sitzung kein neuer erkannt, bleibt wie bisher der zuletzt erkannte). So spricht die Stimme immer die Sprache, in der das LLM antwortet.
- **Die Begrüßung „Hallo <Name>,“, die bei Antworten ohne Denkphase vor den ersten Satz gestellt wird, gehört zum Satz** und wird mit der Stimme der Nutzersprache gesprochen (EC-3: kein Stimmwechsel im Satz). Als eigenständige Wartebotschaft wird sie deutsch gesprochen (AK-6).

## E) Abhängigkeiten
- Pakete (alice-tts): `ptts>=0.8,<0.9`, `numpy`, `wyoming>=1.5,<2.0`. Basis-Image `python:3.12-slim`. Keine neuen Pakete im Gateway.
- Neue Umgebungsvariablen (Platzhalter in `.env.example`):
  - alice-tts: `HF_TOKEN`, `TTS_MODEL`, `TTS_QUANT`, `TTS_VOICE_DE`, `TTS_VOICE_EN`, `TTS_PORT`, `LOG_LEVEL`
  - alice-speech-gateway: `TTS_URI` (ersetzt `PIPER_URI`)
- Voraussetzung beim Menschen: auf Hugging Face die Bedingungen von `gradium/phonon-40m-multilingual` akzeptieren, Lese-Token anlegen.

## F) Test- und Deploy-Plan
| AK | Nachweis | Art |
|---|---|---|
| AK-1, AK-2 | Gateway: Profilsprache `en` → Sätze gehen mit Sprache `en` an TTS; `de`/kein Profil/`deutsch` → `de` | Unit (Attrappe für DB und TTS) |
| AK-3, AK-4, EC-6 | Gateway: erkannter Sprecher mit `en` → `en`; Gast → `de`; Sprecherwechsel zwischen Anfragen | Unit |
| AK-5 | alice-tts: Sprache `fr`/nicht konfiguriert → deutsche Instanz + Logeintrag; Container-Rauchtest mit Sprache `fr` | Unit + Container |
| AK-6 | Gateway: Wartebotschaft, Fehlermeldung, Registrierungs-Dialog mit `de` in einer `en`-Sitzung | Unit |
| AK-7 | alice-tts: Stimme kommt aus der Umgebung; anderer Wert → andere Stimme ohne Codeänderung | Unit |
| AK-8 | Gateway-Client gegen Attrappen-TTS-Server: Stücke werden einzeln weitergereicht, Rate 24 kHz gemeldet (auch bei Fehlermeldung zuerst); alice-tts streamt mehrere Stücke je Satz; Frontend nutzt gemeldete Rate (Typecheck/Build) | Unit + Build |
| AK-9 | Gateway-Client: Umrechnung 24 kHz → 48 kHz | Unit |
| AK-10 | Bestehende Barge-In-Tests; alice-tts beendet den Stream bei Verbindungsabbruch | Unit |
| AK-11, EC-1 | Gateway: TTS nicht erreichbar / Fehler-Event → TTSError; alice-tts: Modell nicht ladbar → Exit mit klarer Meldung | Unit |
| AK-12, AK-13 | Repo-Suche nach `piper`/`PIPER_URI`; `.env.example` mit Platzhalter | Grep im QA |
| EC-4, EC-5, EC-7, EC-8 | leerer Satz ohne Synthese; langer Satz komplett; zwei gleichzeitige Anfragen verschiedener Sprachen; Mode 1 unverändert | Unit |
| AK-14–AK-17 | Live nach Deploy | Live |

Nicht ohne Produktivsysteme testbar: echtes Modell Phonon 40m Multilingual (gated, braucht HF-Token), Klang, Latenz auf dem Server, GPU-Freiheit → Attrappe: Unit-Tests mit nachgebildeter Phonon-Engine bzw. nachgebildetem Wyoming-TTS-Server. Echte Synthese prüft die Factory mit dem öffentlichen Modell Phonon 31m (ohne Token) im gebauten Image. Der Pflicht-Container-Test hat keinen Token und prüft deshalb EC-1 (klare Meldung, Fehler-Antwort statt Audio).

Deploy-Schritte für den Menschen:
1. Hugging Face: Bedingungen von `gradium/phonon-40m-multilingual` akzeptieren, Lese-Token anlegen.
2. Server: Ordner `/srv/hot/phonon` anlegen; `docker/compose/automations/alice-tts/.env` aus `.env.example` mit `HF_TOKEN` anlegen (Stimmen zunächst leer lassen).
3. `alice-speech-gateway/.env`: `PIPER_URI` entfernen, `TTS_URI=tcp://alice-tts:10200` eintragen.
4. `./scripts/sync-compose.sh`, `make rebuild s=automations/alice-tts`, warten bis im Log „alice-tts ready, voices: …“ steht (oder `docker exec alice-tts python -m app.healthcheck --ready` mit Exit 0), dann `make rebuild s=automations/alice-speech-gateway`.
5. Piper abschalten: `docker stop wyoming-piper && docker rm wyoming-piper` (falls in Home Assistant eine Wyoming-Integration auf Port 10200 eingerichtet war, dort entfernen); Ordner `/srv/hot/piper-voices` später löschen.
6. AK-14: Stimmen anhören (`docker exec alice-tts python -m ptts --list-voices`), `TTS_VOICE_DE`/`TTS_VOICE_EN` setzen, `make recreate s=automations/alice-tts` (ein reines `restart` liest die `.env` nicht neu).

## Decision Log
| Entscheidung | Alternative | Abwägung |
|---|---|---|
| Eigener CPU-Dienst alice-tts | Phonon direkt im Gateway | Gateway ist CUDA/GPU-Image und schwer (Whisper, SpeechBrain); getrennt: CPU-only, eigener Neustart für Stimmenwechsel, Container-Test möglich (Gateway wird in der Factory nicht container-getestet) |
| ptts (Python) | Ollama `phonon:40m-multilingual` | Ollama-Paket nur für Apple Silicon |
| Eigener kleiner Wyoming-Server | fertiges Image `ptts-openai-server` | fertiges Image: eine Sprache je Prozess → zwei Container mit demselben Modell; eigener Server: ein Container, Sprache je Anfrage, Fallback-Logik nach Spec |
| Wyoming zwischen Gateway und TTS | HTTP (OpenAI-API) | Gateway-Client existiert, Streaming-Stücke mit Format-Angabe, kein neues Paket im Gateway |
| Sprache aus der DB im Gateway | Sprache im SSE-Stream von alice-chat-stream | zweiter Dienst müsste geändert werden; DB-Verbindung im Gateway ist vorhanden |
| Modell auf Commit festgelegt | `main` | ptts startet mit `main` nicht ohne Hugging Face (im Test geprüft); festgelegter Klang |
| Unbekannte deutsche Stimme blockiert das Laden | Fallback auf Standardstimme | Deutsch ist die letzte Rückfallebene, ein Tippfehler soll sofort auffallen; andere Sprachen fallen nur auf Deutsch zurück |

## Umsetzung (2026-11-29)
- **alice-tts** (`docker/compose/automations/alice-tts/`): `app/voices.py` lädt je Sprache eine Phonon-Instanz (`ptts.TTS(model, device="cpu", quant=…, lang=…)`) und spricht beim Start einen Probesatz mit der konfigurierten Stimme; `app/server.py` ist der Wyoming-Server (Describe/Info, Synthesize → AudioStart/AudioChunk/AudioStop bzw. Error), Phonon-Stücke (float32) werden in 16-bit-PCM umgewandelt; `app/healthcheck.py` fragt den Server per Describe ab. `app/main.py` startet den Server sofort und lädt im Hintergrund mit Wiederholung (`load_until_ready`).
- **Gateway:** `tts.synthesize(..., language="de")` schickt die Sprache als `SynthesizeVoice(language=…)`; ein Error-Event oder ein Verbindungsende vor AudioStop ist jetzt ein `TTSError` (vorher wurde ein abgebrochener Satz still beendet). `VoicePipeline._resolve_language()` liest am Anfang jeder Anfrage `speaker_db.get_language()` (Spalte `user_id` ist VARCHAR, daher ohne UUID-Cast) und normalisiert mit `config.normalize_language()` (Altwerte `deutsch`/`englisch`).
- **Zusätzlich behoben:** Die Abtastrate wird jetzt auch gemeldet, wenn die erste Ausgabe einer Sitzung eine gesprochene Fehlermeldung ist (vorher nur bei LLM-Sätzen; die WebApp hätte sonst mit dem alten Standardwert abgespielt). Der Standardwert im Frontend ist jetzt 24 kHz.
- **Start ohne Modell / Healthcheck (Änderung gegenüber dem ersten Entwurf):** Ursprünglich sollte der Dienst erst nach dem Laden lauschen und sich bei einem Ladefehler beenden; der Container-Test hätte dann Testwerte (öffentliches Testmodell) in `tests/container.env` gebraucht. Diese Datei lehnt der Secret-Scan der Factory ab (`*.env`). Deshalb lauscht der Dienst jetzt sofort, der Healthcheck prüft, dass der Wyoming-Server antwortet, und ob die Stimmen geladen sind, steht im Log bzw. prüft `python -m app.healthcheck --ready`. Der Container-Rauchtest prüft EC-1 (Phonon-Laufzeit im Image, klare Fehlermeldung, Fehler-Event statt Audio); echte Synthese im Image wurde mit Phonon 31m manuell geprüft (siehe QA-Bericht).
- **Abweichungen:** keine von der Spec. Historische Doku (`features/old/`, archivierte PRD, Phasen-Zusammenfassungen, Planung) bleibt unverändert; in der Phasentabelle des README ist Piper als Historie mit Hinweis auf PROJ-144 stehen geblieben.

## Deployment (2026-11-30)
- Deployt von `dev` (PR #24): `alice-tts` neu, `alice-speech-gateway` neu gebaut, `wyoming-piper` gestoppt und entfernt. Gateway-`.env` unverändert gelassen: `TTS_URI` hat den Standardwert `tcp://alice-tts:10200`; ein `PIPER_URI` war dort nie gesetzt. `/srv/hot/piper-voices` ist ein eigenes ZFS-Dataset (`zpool_hot/hot/piper-voices`), Entfernen per `zfs destroy` durch den Menschen.
- Hugging Face: Der erste Token war abgelaufen, danach fehlte die Freigabe des gated Repos. Mit gültigem Token und Freigabe lädt `alice-tts` Modell, Stimmenkatalog und nur die konfigurierten Stimmen in `/srv/hot/phonon` (73 MB). Neue Stimmen werden beim Start nachgeladen, dafür muss Hugging Face erreichbar und der Token gültig sein.
- **Nebenbefund beim Gateway-Rebuild (behoben, a5bb211):** Der Neubau zog `huggingface_hub` 2.5; `speechbrain` 1.0.x braucht `requests` und `hf_hub_download(use_auth_token=…)`, beides fehlt ab `huggingface_hub` 1.0, die Sprecher-Erkennung war still aus. Fix: `huggingface_hub<1.0` in `alice-speech-gateway/constraints.txt`.

### Live-Tests
- ✅ AK-14: Stimmen gewählt: `TTS_VOICE_DE=Jette`, `TTS_VOICE_EN=Everly`; Log `alice-tts ready, voices: {'de': 'Jette', 'en': 'Everly'}`.
- ✅ AK-15 (WebApp, Smartphone): Sprache `de` → deutsche Antwort von Jette; Sprache `en` → englische LLM-Antwort von Everly; Wartebotschaft laut Log mit `language=de`.
- ✅ AK-15 (Voice PE, Deutsch): deutsche Antwort von Jette. Englisch am Voice PE nicht live geprüft: der Sprecher wurde nicht erkannt (conf 0,32/0,37 → Gast → Deutsch, wie AK-4); Sprecher-Erkennung ist PROJ-103.
- ✅ AK-16: erster Audio-Chunk 52–82 ms (direkt Gateway → alice-tts, je 3 Sätze de/en, gesamter kurzer Satz 450–570 ms); Piper vorher ca. 470 ms.
- ✅ AK-17: der Prozess von `alice-tts` erscheint nicht in `nvidia-smi`.

### Beobachtet, nicht Teil von PROJ-144 (später gesondert)
- „Wie spät ist es?“ / „What time is it?“ landet im Schnellpfad als Timer-Abfrage („Es läuft gerade kein Timer.“). Diese feste deutsche Antwort wird bei Nutzersprache `en` mit Everly gesprochen.
- Feste Texte (Wartebotschaft, Schnellpfad-Antworten) sind deutsch; Übersetzung laut Spec außerhalb des Umfangs.
- STT ist fest Deutsch: englische Sprache wird teils ins Deutsche transkribiert („Erzähl mir ein kurzes Faktum über den Mond.“); das LLM antwortet bei deutscher Eingabe teils deutsch, das dann Everly spricht.
