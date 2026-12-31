# Product Requirements Document — Phase 4

> Phase 1 (PROJ-1–PROJ-39), Phase 2 (PROJ-40–PROJ-77) und Phase 3 (PROJ-78–PROJ-114) sind abgeschlossen.
> Phase-1-Roadmap → `docs/PRD.Phase1.md`
> Phase-2-Roadmap → `docs/PRD.Phase2.md`
> Phase-3-Roadmap → `docs/PRD.Phase3.md`
> Briefing dieser Phase → `docs/briefing.Phase4.md`
>
> **Status Phase 4:** Geplant am 2026-11-20 — Umbau: Quelle der Wahrheit, Microservices, Agent-Framework.

## Vision

Phase 4 ersetzt das gewachsene Fundament von Alice durch ein belastbares: Jedes Dokument, jede Mail und jedes Bild wird in eine **Markdown-Datei als Quelle der Wahrheit** überführt (Git-versioniert, für Menschen lesbar, von Hand korrigierbar). Alles Weitere — strukturierte Daten in PostgreSQL, der Weaviate-RAG-Index und ein vom lokalen LLM gepflegtes, verlinktes **LLM-Wiki** — wird daraus abgeleitet und ist jederzeit neu erzeugbar. Alle n8n-Workflows werden durch **Docker-Microservices** ersetzt, n8n entfällt. Ein neues **Agent-Framework** beantwortet DMS-Fragen mehrschrittig und zuverlässig und nutzt für tiefe, internetgestützte Recherchen ein **Cloud-Modell** — local-first, nicht local-only.

Ein vollständiger Neuaufbau aller Daten aus den Originalen ist ausdrücklich akzeptiert; das alte System läuft weiter, bis der Neuaufbau steht.

## Target Users

**Haushalt (Rolle `haushalt`, zwei Haushaltsmitglieder)**
- Beide haben identische Rechte: alle DMS-Dokumente, alle Postfächer, das gesamte Wiki — keine Unterscheidung untereinander
- Nutzen Chat und Sprache für Fragen an DMS, Mails, Wiki und für Recherchen

**Admin (Rolle `admin`)**
- Ein Haushaltsmitglied mit zusätzlichen Verwaltungsrechten (Nutzer, Ordner, Postfächer, Logs, ETL-Status, Neuaufbau)

**Gäste (Rolle `guest`)**
- Stark eingeschränkt wie bisher: kein Zugriff auf DMS, Mail und Wiki; nur freigegebene HA-Funktionen

**Schmerz Phase 4:** Der ETL erfüllt die Anforderungen nicht — die Wahrheit ist über Redis, Weaviate und NAS verstreut und driftet, Inhalte sind nicht lesbar oder korrigierbar. n8n-Workflows fallen immer wieder aus (Speicher, Timeouts, Loop-in-Loop-Aufteilungen, Fan-out). Mails sind ein Sonderweg, Anhänge kommen erst nach bis zu einem Tag im DMS an. Der Chat-Agent ist eine reaktive Tool-Schleife ohne Planung und beantwortet viele DMS-Fragen nicht sauber; Web-Recherche fehlt.

## Core Features (Roadmap Phase 4)

| Priority | Feature | Sub-Phase | Status |
| -------- | ------- | --------- | ------ |
| P0 | Rollenmodell Haushalt — `admin`/`haushalt`/`guest`, Rechte je Dokumenttyp und Postfach entfallen, `child` gestrichen (PROJ-121) | 4.1 | Deployed |
| P0 | Quelle-der-Wahrheit-Repo + Quellen-Register — Git-versionierter NAS-Ordner, Markdown-/Frontmatter-Format, Register aller Quellen mit Verarbeitungszustand (PROJ-115) | 4.1 | Deployed |
| P0 | Datei-Erkennung — Scan, Hash/Dedup, Verschieben/Umbenennen/Löschen; ersetzt Scanner, Path-Worker, Lifecycle, Reconcile (PROJ-116) | 4.1 | Deployed |
| P0 | Text-Extraktion → Quell-Markdown — Text mit Seitenmarken ohne Kürzung, OCR je Seite, alle Office-Formate (PROJ-117) | 4.1 | Deployed |
| P0 | Klassifizierung + Feldextraktion ins Frontmatter, deutsche Zusammenfassung (PROJ-118) | 4.1 | Deployed |
| P0 | Strukturierte Dokumentdaten in PostgreSQL, abgeleitet aus der Quell-Markdown (PROJ-119) | 4.1 | Deployed |
| P0 | Neuaufbau + Vollständigkeitsabgleich (PROJ-120) | 4.1 | Deployed |
| P1 | ETL-Status-Ansicht (Admin, WebApp) (PROJ-122) | 4.1 | Deployed |
| P1 | Mail-Import in den ETL — `.eml` ohne Anhänge + Links, Mail-Markdown, Kategorie (PROJ-123) | 4.2 | Planned (Erweiterung Löschen) |
| P1 | Mail-Anhänge als Quelldokumente (PROJ-124) | 4.2 | Planned (Erweiterung Löschen) |
| P1 | Bilder in der Quelle der Wahrheit — Neubeschreibung aller Bilder, Ort aus Altbestand (PROJ-125) | 4.2 | Deployed |
| P1 | Vorschaubilder aus dem neuen ETL (PROJ-126) | 4.2 | Deployed |
| P1 | RAG-Index aus der Quell-Markdown (PROJ-127) | 4.3 | Deployed |
| P1 | Such-Tools als Service — Dokumente, Mails, Bilder (PROJ-128) | 4.3 | Deployed |
| P1 | Wiki-Ingest — LLM-Pflege je neuer Quell-Markdown (PROJ-129) | 4.3 | Planned (Bugfix Kontextüberlauf) |
| P1 | Wiki-Lint nächtlich (PROJ-130) | 4.3 | Deployed |
| P1 | Wiki-Ansicht in der WebApp (PROJ-131) | 4.3 | Deployed |
| P1 | Wiki-Tool für den Agenten (PROJ-132) | 4.3 | Deployed |
| P1 | Spike Agent-Framework — Pydantic AI gegen die Chat-Version, Aufwand beider Wege, DMS-Testkatalog (PROJ-133) | 4.4 | Deployed |
| P1 | Agent-Kern ausbauen — Tool-Registry mit MCP-Anbindung, robuste Tool-Schleife, Antwortregeln, HA-Tool ohne n8n (PROJ-134) | 4.4 | Deployed |
| P1 | Antwortqualität des Chats — Suchpflicht, Quellen vom System, bessere Mail-Treffer (PROJ-151) | 4.4 | Deployed |
| P1 | Antwortzeit des Chats — Thinking nur in der ersten und der Antwortrunde, weniger Runden, Messung unter Alltagsbedingungen (PROJ-152) | 4.4 | Verworfen (ersetzt durch PROJ-154) |
| P1 | Vorrang für den Chat im LLM-Gateway — Hintergrundanfragen abbrechen, LLM für die Agenten-Anfrage reservieren (PROJ-154) | 4.4 | Deployed |
| P2 | Berechtigungsprüfung im HA-Schnellweg, erst nach besserer Sprechererkennung; Fehlerkennung aufgegangen in PROJ-164 (PROJ-153) | 4.4 | Roadmap |
| P1 | Lebenszeichen im Chat-Stream bei langer Prompt-Verarbeitung (PROJ-156) | 4.4 | Deployed |
| P1 | Erfundene Whisper-Texte in der Folgefrage verwerfen (PROJ-157) | 4.4 | Deployed |
| P2 | Timer-Schnellweg nur mit Timer-Bezug (PROJ-158) | 4.4 | Verworfen (aufgegangen in PROJ-164) |
| P2 | Sprachausgabe sauber vorlesen — Satztrennung an Daten und Abkürzungen, kein Markdown, keine Emojis (PROJ-159) | 4.4 | Deployed |
| P1 | Sprecher-Erkennung verbessern — hochgestuft nach Live-Test PROJ-157/165, aus Phase 3.3 übernommen (PROJ-103) | 4.4 | Deployed |
| P1 | Empfängerliste in `search_emails` nur bei Empfängersuche — keine gekürzten Antworten bei Rundmails (PROJ-160) | 4.4 | Deployed |
| P1 | Planung und Sub-Agents (PROJ-148) | 4.4 | Verworfen |
| P2 | Ausführungsprotokoll mit Admin-Ansicht (PROJ-149) | 4.7 | Roadmap |
| P2 | Home Assistant über MCP — Sensoren, Verlauf, Automationen (PROJ-150) | 4.4 | Deployed |
| P2 | Historische Sensordaten aus InfluxDB — Vorrang vor dem HA-Verlauf, HA als Fallback (PROJ-161) | 4.7 | Roadmap |
| P1 | Schnellweg führt keine Fragen aus — Statusfragen gehen an das LLM statt einen Befehl auszulösen (PROJ-162) | 4.4 | Deployed |
| P1 | Agent-Schritte im Chat sichtbar (PROJ-135) | 4.4 | Deployed |
| P1 | Schrittanzeige meldet „Ausgeführt“ nur bei echter Ausführung (PROJ-163) | 4.4 | Deployed |
| P1 | Schnellweg führt nur aus, was zum Satz passt — Richtung, Timer-Bezug, Domäne/Raum (PROJ-164) | 4.4 | Deployed |
| P1 | Abgeschnittene LLM-Runde nicht wiederholen (PROJ-165) | 4.4 | Deployed |
| P2 | Beträge natürlich vorlesen — „183 Euro 20“ statt „183 Komma 20 Euro“ (PROJ-166) | 4.4 | Deployed |
| P2 | Sprech- und Wiederholaufträge: wörtlich und fest wiederholt, ohne Suchpflicht (PROJ-167) | 4.4 | Deployed |
| P1 | Cloud-Recherche — Recherche-Sub-Agent, austauschbarer Provider, Start mit `claude -p` (PROJ-136) | 4.7 | Roadmap |
| P2 | Cloud-Provider per API mit Budget-Stopp, Freigabe für `haushalt` (PROJ-137) | 4.7 | Roadmap |
| P2 | Session-API + Session-Cleanup als Service (PROJ-138) | 4.5 | Deployed |
| P2 | DMS-Ordner-API als Service (PROJ-139) | 4.5 | Deployed |
| P2 | Postfach-API als Service (PROJ-140) | 4.5 | Deployed |
| P2 | Modell-Warmup im LLM-Gateway (PROJ-141) | 4.5 | Verworfen |
| P2 | Finanzdaten im ETL — Wertpapierabrechnungen zu Depot-, Instrument- und Transaktionsdaten (PROJ-173) | 4.5 | Deployed |
| P2 | Kurs-Service — aktuelle Kurse und Schlusskurse, Anbieter austauschbar (PROJ-178) | 4.5 | Deployed |
| P2 | Finanz-API als Service mit Anmeldung (PROJ-174) | 4.5 | Deployed |
| P2 | Finanz-Seite in der WebApp (PROJ-175) | 4.5 | Deployed |
| P2 | Prüfbedarf in der ETL-Status-Ansicht — inhaltliche Merker wie `balance_mismatch`, `amount_mismatch` (PROJ-176) | 4.5 | Deployed |
| P2 | n8n-Abschaltung (PROJ-142) | 4.5 | Deployed |
| P2 | Altdaten löschen — alte Collections, Redis-Keys, Spalten, Datenbanken (PROJ-182) | 4.5 | Deployed |
| P2 | Mail-Übersicht in der WebApp — Kategorie je Mail im Überblick (PROJ-145) | 4.6 | Roadmap |
| P2 | Proaktive Mail-Benachrichtigungen bei „Wichtig“ (PROJ-143) | 4.6 | Roadmap |
| P2 | Wiki-Nachlauf mit Bestand — Zuordnung gegen das gefüllte Wiki prüfen (PROJ-146) | 4.6 | Roadmap |
| P3 | Fehlertexte der WebApp über i18n (PROJ-177) | 4.6 | Roadmap |
| P2 | Zugänge im Depot nachtragen (PROJ-179) | 4.6 | Roadmap |
| P2 | Notenblätter erkennen — Titel und Komponist über das Vision-Modell statt OCR (PROJ-181) | 4.6 | Deployed |
| P2 | Falscher Hinweis „Antwort unvollständig“ bei Fragen zu Dokumenten und Wiki (PROJ-183) | 4.6 | Deployed |
| P2 | Trefferkacheln erst zum Ergebnis — nur passende Treffer, bei Dokumenten und Mails nur auf Wunsch (PROJ-184) | 4.6 | Roadmap |
| P2 | Akzente bei allen Archiv-Suchen gleichsetzen — „Mogan“ findet „Mogán“ (PROJ-185) | 4.6 | Deployed |
| P2 | Insel und Region bei Bildern speichern und suchen (PROJ-186) | 4.6 | Roadmap |
| P2 | Doppelte Buchungen aus Exporten ohne IBAN — Summen zählen jede Buchung einmal (PROJ-187) | 4.6 | Roadmap |
| P2 | Verb „Liste“ und Wörter wie „Preisliste“ nicht mehr als Aufgaben- oder Einkaufsliste verstehen (PROJ-188) | 4.6 | Roadmap |
| P2 | Fußnotenziffern nicht als Teil von Buchungsbeträgen lesen, Bestand korrigieren (PROJ-189) | 4.6 | Roadmap |
| P2 | Bildanfragen gehen direkt an die Bildsuche (PROJ-190) | 4.6 | Roadmap |
| P2 | Skills für Alice — Steuerung der Werkzeuge je Aufgabengebiet an einer Stelle (PROJ-191) | 4.7 | Roadmap |
| P2 | Depot und Kurse im Chat — Kurs, Bestand und Depotwert als Agent-Tools (PROJ-180) | 4.7 | Roadmap |
| P2 | PDF-Passwörter — Passwortliste in den Einstellungen, geschützte PDFs werden entschlüsselt (PROJ-155) | 4.6 | Deployed |

Unterphasen: **4.1** ETL-Kern · **4.2** Mail und Bilder · **4.3** RAG und Wiki · **4.4** Agent-Framework · **4.5** n8n-Ablösung · **4.6** Mail-Überblick und Wiki-Nachbesserung · **4.7** Agent-Erweiterungen (Cloud-Recherche, Ausführungsprotokoll, InfluxDB). Bau-Reihenfolge und Abhängigkeiten: `features/INDEX.md`.

### Produktentscheidungen

- **Quelle der Wahrheit:** eine Markdown-Datei je Quelldokument, Mail und Bild in einem eigenen, Git-versionierten NAS-Ordner; Originale bleiben unverändert an ihrem Ort. Der Mensch darf Quell-Markdowns von Hand korrigieren; die Pipeline übernimmt die Korrektur in DB, RAG und Wiki und überschreibt sie bei einem Neuaufbau nicht.
- **Mails:** gespeichert als `*.eml` ohne Anhänge, stattdessen mit Links auf die separat gespeicherten Anhangsdateien; Mailtext als Markdown; Anhänge sind eigene Quelldokumente mit Verweis auf die Mail.
- **Bilder:** Bild-Markdown mit Beschreibung, EXIF, Ort und Link aufs Original. Alle Bilder (auch der Bestand) werden mit dem aktuellen Vision-Modell neu beschrieben, das Modell steht im Frontmatter; aus dem Altbestand wird nur der Ort übernommen (PROJ-125, ersetzt PROJ-114; Entscheidung 2026-11-26).
- **LLM-Wiki:** Seitentypen Personen, Organisationen, Verträge, Konten/Depots, Orte, Themen plus Index-Seiten. Jede neue Quell-Markdown löst einen Ingest im Hintergrund aus; ein nächtlicher Lint prüft Widersprüche, verwaiste Seiten und Links. Jede Aussage verlinkt auf ihre Quelle. Das Wiki ist reines LLM-Erzeugnis, in der WebApp nur lesbar; ein gemeinsames Wiki ohne gefilterte Sichten (Rollenmodell).
- **Agent-Framework:** Die bestehende Chat-Version (`alice-agent`) wird ausgebaut, kein neues Framework (Entscheidung aus dem Spike PROJ-133, 2026-12-07). DeepSeek Harness ist ausgeschieden. Ausgeschlossen: Lösungen auf Basis von n8n. Kriterien: mehrschrittige Planung, Sub-Agents, Tools über MCP oder Python, SSE-Streaming zur WebApp, Sessions/Gedächtnis, Modellwahl je Aufgabe, lokaler llama.cpp über OpenAI-kompatible API hinter `alice-llm-gateway`, i18n der Ausgaben.
- **Multi-Model:** lokales LLM für alle ETL-Schritte und DMS-Analysen; Cloud-Modell nur für tiefergehende, internetgestützte Recherche. Cloud-Zugang austauschbar: Start mit dem unveränderten Claude Code CLI (`claude -p`) und dem Abo des Admins — nur für Anfragen des Admins; für weitere Haushaltsnutzer oder bei erreichten Limits per API mit Budget-Stopp (PROJ-137).
- **Sprache (Voice):** unverändert; lange Recherchen liefern per Sprache eine Kurzantwort mit Hinweis auf die WebApp.
- **WebApp:** neue bzw. geänderte Oberflächen — Wiki-Ansicht, ETL-Status (Admin), Agent-Schritte im Chat. Regeln: `docs/planning/frontend-design.md`, Abschnitt 9.

## Success Metrics

| Metrik | Zielwert |
| ------ | -------- |
| Vollständigkeit des Neuaufbaus | 100 % der Quelldateien, Mails und Bilder haben eine Quell-Markdown oder einen sichtbaren Fehlerstatus; Abgleich NAS/IMAP ↔ Quelle der Wahrheit findet 0 stille Lücken |
| Aktualität | neue Datei/Mail inkl. Anhänge in Quelle der Wahrheit, DB und RAG ≤ 15 min; im Wiki ≤ 24 h |
| Stabilität | 14 Tage ETL-Betrieb ohne manuellen Eingriff und ohne verlorene Elemente |
| DMS-Antwortqualität | ≥ 80 % korrekt mit Quellenangabe auf dem DMS-Testkatalog (~30 Fragen, Ausgangswert in PROJ-133 gemessen) |
| Wiki-Qualität | jede Wiki-Seite hat Quellenlinks; nächtlicher Lint findet 0 kaputte Links |
| n8n abgelöst | 0 aktive Workflows, n8n-Container entfernt |
| Datenschutz Cloud | 0 Cloud-Anfragen mit DMS-, Mail- oder Wiki-Inhalt ohne Freigabe (Protokoll der Cloud-Aufrufe) |
| Keine Regression | HA-Schnellpfad, Kalender, Listen, Timer funktionieren unverändert mit gleicher Antwortzeit |

## Constraints

- **Local-first, nicht local-only.** ETL, Wiki-Pflege und DMS-Analysen laufen ausschließlich lokal. Die Cloud sieht nur Recherche-Kontext (Frage, Web-Inhalte); DMS-, Mail- und Wiki-Inhalte gehen nur mit expliziter Freigabe pro Anfrage hinaus. Jeder Cloud-Aufruf wird protokolliert. Google-Agenten bleiben wie bisher (nur Live-Abfragen).
- **Cloud-Zugang:** `claude -p` (unverändertes Claude Code CLI) mit dem Abo des Admins nur für dessen eigene Anfragen — Anfragen anderer Nutzer laufen nicht über dieses Abo (Anthropic-Nutzungsbedingungen). Das Abo teilt sich sein Kontingent mit der Software Factory.
- **Hardware:** Ryzen 9 + RTX 3090 (`llama-3090`, ein Slot, teilt VRAM mit den Weaviate-Vektorisierern) + TITAN X (Speech). Chat und ETL konkurrieren um den Slot → `alice-llm-gateway` mit Prioritäten bleibt; Neuaufbau und Wiki-Pflege laufen als Hintergrundlast.
- **Neustart:** keine Migration der alten Weaviate-/Redis-Bestände nötig (Ausnahme: Übernahme der Ortsangaben von Bildern). Das alte System läuft parallel, bis der Neuaufbau steht; Abschaltung in PROJ-142.
- **Stack:** Python/FastAPI-Services, PostgreSQL, Redis, Weaviate, MQTT, Next.js (statischer Export), nginx bleiben. Neu: Git im Ordner der Quelle der Wahrheit; Claude Code CLI als Cloud-Zugang. n8n entfällt am Ende von 4.5. Keine neue Queue-/Event-Infrastruktur. Details: `docs/stack.md`.
- **Software Factory:** testet ohne GPU und ohne Produktivsysteme — lokales LLM, Cloud-LLM (`claude`-CLI und API) und Vision-Modell werden gemockt. Messungen gegen das produktive LLM (Ausgangswert und Vergleich im Spike PROJ-133, DMS-Testkatalog) führt der Mensch aus. Factory-Parallelität: höchstens zwei Läufe. PROJ-133 startet erst nach PROJ-128 und PROJ-132 (Prototypen mit den produktiven Tools, Entscheidung 2026-11-24).
- **Zugang:** nur über VPN.
- **Sprache:** primär Deutsch; LLM-Ausgaben in der Nutzersprache; Docs Deutsch, Code/Commits Englisch.
- **Team:** Solo-Projekt, Hobbyzeit (3–4 h/Tag).

## Non-Goals Phase 4

- Alle offenen Roadmap-Einträge aus Phase 3 bleiben zurückgestellt: PROJ-81, 89, 101, 102, 103, 104, 105, 107, 108, 109, 110. PROJ-114 (Neubeschreibung der Bilder) ist in PROJ-125 aufgegangen. PROJ-90 (Websearch-Agent) ist verworfen, ersetzt durch PROJ-136
- Keine Bearbeitung des Wikis in der WebApp; keine nach Rolle gefilterten Wiki-Sichten
- Keine Rechte je Dokumenttyp oder Postfach mehr; keine Rolle `child`
- Keine Migration der alten Weaviate-/Redis-Daten (außer Ortsangaben von Bildern)
- Keine neuen Funktionen für HA-Steuerung, Sprache, Kalender, Listen, Timer — nur Anbindung an den ausgebauten Agenten. Ausnahme: Home Assistant über MCP (PROJ-150: Sensorabfragen, Verlauf, Automationen; aufgenommen 2026-12-07); der HA-Schnellpfad bleibt unverändert
- Kein PROJ-45 Display Registry, kein PROJ-59 Finanzanalyse, kein PROJ-58 Sprache-vs-TV-Trennung

---

Use `/write-spec` to create detailed feature specifications for each item in the roadmap above.
