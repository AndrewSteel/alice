# PROJ-156: Lebenszeichen im Chat-Stream

**Erstellt:** 2026-12-18
**Phase:** 4.4

<!-- Der Status steht nur in features/INDEX.md. Diese Datei schreibt nur der Mensch (/write-spec, /refine). -->

`alice-agent` streamt Antworten per SSE (`POST /api/stream/chat`). Liest das LLM einen großen Prompt ein, kommen lange keine Stream-Daten. Im Voice-Test zu PROJ-154 AK-24 (2026-12-18) las die dritte LLM-Runde 20.740 Tokens (zwei `search_emails`-Ergebnisse) 14,5 s lang ein. Das Speech-Gateway bricht nach `AI_TIMEOUT_SECONDS` ohne Daten ab: Das ist ein Lese-Timeout je Pause, kein Gesamt-Timeout. Der Nutzer hörte „Alice antwortet gerade nicht“. Als Übergangslösung steht `AI_TIMEOUT_SECONDS` seit 2026-12-18 auf 60 s. Damit erkennt das Speech-Gateway aber einen wirklich hängenden Agenten erst nach einer Minute.

Dieses Feature trennt zwei Dinge:
1. **Lebenszeichen:** Der Agent meldet sich während einer laufenden Anfrage regelmäßig im Stream, auch wenn gerade nichts Sichtbares entsteht. Ein kurzes Timeout im Speech-Gateway erkennt dann nur noch einen toten Agenten oder eine abgerissene Verbindung.
2. **Obergrenze im Agenten:** Die Lebenszeichen kommen auch dann weiter, wenn der LLM-Aufruf dahinter hängt. Deshalb bricht der Agent selbst ab, wenn eine LLM-Runde zu lange keinen Fortschritt bringt.

Dazu kommt ein Hinweis an den Nutzer, wenn seine Anfrage hinter der laufenden Anfrage eines anderen Chat-Nutzers warten muss (Reservierung aus PROJ-154).

## Abhängigkeiten
- Benötigt: PROJ-134 (Agent-Kern): Tool-Schleife und SSE-Stream in `alice-agent`
- Benötigt: PROJ-154 (Chat-Vorrang im LLM-Gateway): Reservierung, Eingangsreihenfolge mehrerer Chat-Anfragen (AK-5), Freigabe nach Fehler (AK-3), Selbstablauf nach 5 Minuten (AK-4)
- Betrifft: Speech-Gateway (PROJ-40, `alice-speech-gateway`): Timeout und Ansagen
- Betrifft: WebApp-Chat (`frontend/`): Anzeige des Warte-Hinweises und der Fehlermeldung
- Betrifft: `alice-agent-eval`: liest denselben Stream

## User Stories
- Als Haushaltsmitglied möchte ich per Sprache (Voice PE) auch bei langen Archivfragen eine Antwort bekommen statt „Alice antwortet gerade nicht“, solange Alice tatsächlich noch arbeitet.
- Als Haushaltsmitglied möchte ich nach spätestens rund 15 s Stille eine Fehlermeldung hören, wenn Alice wirklich nicht mehr reagiert, statt eine Minute zu warten.
- Als Haushaltsmitglied möchte ich erfahren, dass meine Frage gerade zurückgehalten wird, weil Alice eine andere Anfrage beantwortet, damit ich nicht denke, Alice hänge.
- Als Admin möchte ich im Log und in Prometheus sehen, wie oft der Agent wegen einer hängenden LLM-Runde abgebrochen hat.

## Außerhalb des Umfangs
- Ein Gesamt-Timeout für die ganze Anfrage im Speech-Gateway oder im Agenten. Lange Antworten mit Fortschritt bleiben erlaubt.
- Zeitgrenzen für Tool-Aufrufe (Suchen, Kalender, HA). Sie behalten ihre eigenen Timeouts, und die Tool-Laufzeit zählt nicht zur Obergrenze einer LLM-Runde.
- Kürzere Antwortzeiten, kleinere Prompts, Kürzen von Tool-Ergebnissen.
- Fortschrittsanzeige mit Position in der Warteschlange oder geschätzter Wartezeit.
- Angaben darüber, wer die andere Anfrage stellt oder worum es geht.
- Warte-Hinweis bei Wartezeit hinter Hintergrundanfragen (die werden nach PROJ-154 sofort abgebrochen) oder hinter OpenWebUI bzw. dem externen Zugang.
- Änderungen am Verhalten der Reservierung aus PROJ-154.
- Neue Ansage für den Abbruch im Speech-Gateway. Die bestehende Timeout-Ansage wird verwendet.

## Akzeptanzkriterien

### Lebenszeichen
- [ ] AK-1: Angenommen eine Anfrage an `POST /stream/chat` läuft und es entstehen keine anderen Stream-Daten (z. B. das LLM liest einen großen Prompt ein, ein Tool läuft, die Anfrage wartet im LLM-Gateway), wenn 5 s seit der letzten gesendeten Stream-Zeile vergangen sind, dann sendet `alice-agent` ein Lebenszeichen. Test mit Fake-LLM, das 20 s bis zum ersten Token braucht: Zwischen zwei Stream-Zeilen liegen nie mehr als 6 s.
- [ ] AK-2: Angenommen ein Lebenszeichen wird gesendet, wenn die bestehenden Abnehmer den Stream lesen (WebApp-Parser, `alice-speech-gateway` `chat_client`, `alice-agent-eval`), dann ignorieren sie es: keine Anzeige, keine Ansage, kein Einfluss auf den gemessenen Antworttext. Zum Beispiel eignet sich ein SSE-Kommentar, der nicht als `data:`-Zeile gelesen wird.
- [ ] AK-3: Angenommen die Anfrage ist beendet (`[DONE]` gesendet, Fehler, Abbruch durch den Client), wenn danach Zeit vergeht, dann sendet `alice-agent` keine Lebenszeichen mehr und hält keine Hintergrundaufgabe für diese Anfrage offen.
- [ ] AK-4: Angenommen eine Anfrage wird ohne LLM beantwortet (HA-Schnellweg `HA_FAST`, Antwort aus Vorlage), wenn sie in weniger als 5 s fertig ist, dann ist der Stream unverändert gegenüber heute (kein Lebenszeichen).
- [ ] AK-5: Der Abstand der Lebenszeichen (Standard 5 s) ist ohne Codeänderung einstellbar.

### Obergrenze je LLM-Runde
- [ ] AK-6: Angenommen das LLM-Gateway hat einen LLM-Aufruf von `alice-agent` an das LLM gegeben, wenn 90 s lang kein Fortschritt kommt (kein Antwort-Token, kein Thinking-Token, kein Tool-Aufruf), dann bricht `alice-agent` den Aufruf ab. Test mit Fake-LLM, das nie antwortet, und herabgesetzter Grenze.
- [ ] AK-7: Angenommen die Anfrage wartet im LLM-Gateway (z. B. hinter der Reservierung eines anderen Chat-Nutzers nach PROJ-154 AK-5), wenn die Wartezeit länger als 90 s dauert, dann bricht `alice-agent` nicht ab. Die 90 s beginnen erst, wenn das Gateway die Anfrage an das LLM gibt. Lebenszeichen kommen während der Wartezeit weiter.
- [ ] AK-8: Angenommen eine LLM-Runde liefert regelmäßig Tokens (auch nur Thinking), wenn die ganze Runde länger als 90 s dauert, dann bricht `alice-agent` nicht ab. Die Grenze gilt für die Zeit ohne Fortschritt, nicht für die Dauer der Runde.
- [ ] AK-9: Angenommen die Obergrenze greift, wenn `alice-agent` abbricht, dann wird auch der laufende Aufruf im LLM-Gateway abgebrochen und die Reservierung freigegeben (wie bei Fehlern nach PROJ-154 AK-3). Die nächste wartende Anfrage, auch eine Hintergrundanfrage, kommt danach ohne Verzögerung an das LLM.
- [ ] AK-10: Angenommen die Obergrenze greift, wenn `alice-agent` das dem Client meldet, dann sendet es ein `error`-Event mit einer eigenen Kennung, die sich vom allgemeinen internen Fehler unterscheidet, und danach `[DONE]`.
- [ ] AK-11: Angenommen die Obergrenze greift, wenn `alice-agent` das protokolliert, dann stehen im Log-Eintrag die Runde, die Länge des Prompts (Tokens oder Zeichen) und die Dauer bis zum Abbruch. Prometheus zählt diese Abbrüche.
- [ ] AK-12: Die Obergrenze (Standard 90 s) ist ohne Codeänderung einstellbar.

### Hinweis bei Wartezeit hinter einer anderen Chat-Anfrage
- [ ] AK-13: Angenommen die Anfrage eines Nutzers wartet im LLM-Gateway, weil die Anfrage eines anderen Chat-Nutzers das LLM reserviert hat, wenn die Wartezeit 3 s übersteigt, dann sendet `alice-agent` einmal ein eigenes Stream-Event „wartet auf andere Anfrage“. Wartet dieselbe Anfrage später noch einmal (zwischen ihren LLM-Runden), wird das Event kein zweites Mal gesendet.
- [ ] AK-14: Angenommen die Wartezeit liegt unter 3 s oder die Anfrage wartet nur hinter Hintergrundanfragen, OpenWebUI oder dem externen Zugang, wenn sie danach verarbeitet wird, dann wird kein Warte-Event gesendet.
- [ ] AK-15: Angenommen die WebApp bekommt das Warte-Event, wenn sie es anzeigt, dann erscheint eine Statuszeile in der Sprache des Nutzers (über die i18n-Schicht, z. B. „Alice beantwortet gerade eine andere Anfrage, deine ist als nächste dran.“). Die Zeile verschwindet, sobald das nächste Event der Antwort kommt (Thinking, Tool, Token, Fehler).
- [ ] AK-16: Angenommen das Speech-Gateway bekommt das Warte-Event, wenn es reagiert, dann sagt Alice einmal einen kurzen Satz in der Sprache des Nutzers und mit der passenden Anrede (du/Sie), z. B. „Ich beantworte gerade eine andere Anfrage, einen Moment bitte.“ Die übliche Warteansage („Einen Moment“ bei `thinking_start`) entfällt für diese Anfrage.
- [ ] AK-17: Angenommen das Warte-Event wird gesendet, wenn sein Inhalt geprüft wird, dann enthält es weder den Nutzer noch den Inhalt der anderen Anfrage.

### Speech-Gateway und WebApp bei Abbruch
- [ ] AK-18: Angenommen das Speech-Gateway bekommt das `error`-Event der Obergrenze (AK-10), wenn es reagiert, dann spielt es die bestehende Timeout-Ansage („Alice antwortet gerade nicht, …“) in der Sprache des Nutzers.
- [ ] AK-19: Angenommen die WebApp bekommt das `error`-Event der Obergrenze, wenn sie es anzeigt, dann erscheint eine Fehlermeldung in der Sprache des Nutzers (über i18n, z. B. „Alice hat zu lange nicht geantwortet. Bitte versuch es noch einmal.“). Schon gestreamter Text bleibt stehen.
- [ ] AK-20: Angenommen der Agent sendet Lebenszeichen und `AI_TIMEOUT_SECONDS` steht auf 15, wenn das Fake-LLM 40 s bis zum ersten Token braucht, dann bricht das Speech-Gateway nicht ab und spricht die Antwort.
- [ ] AK-21: Angenommen `alice-agent` sendet gar nichts mehr (Prozess hängt oder ist weg), wenn `AI_TIMEOUT_SECONDS` (15 s) ohne Stream-Daten vergehen, dann bricht das Speech-Gateway wie heute mit der Timeout-Ansage ab.
- [ ] AK-22: Der Standardwert von `AI_TIMEOUT_SECONDS` bleibt 15 s (`.env.example`, `config.py`). Die Deploy-Schritte im PR enthalten das Zurücksetzen der Übergangslösung (60 s) in der `.env` des Speech-Gateways auf 15 s.

### Bestehendes Verhalten
- [ ] AK-23: Angenommen die bestehenden Tests von `alice-agent`, `alice-speech-gateway`, `alice-agent-eval` und `alice-llm-gateway` sowie der Frontend-Build, wenn die Änderung gebaut ist, dann sind alle grün. Der Stream ist abgesehen von Lebenszeichen, Warte-Event und neuer Fehlerkennung unverändert.

### Live-Tests nach Deploy
- [ ] AK-24 (Live-Test nach Deploy): Angenommen `AI_TIMEOUT_SECONDS=15` im Speech-Gateway, wenn ein Haushaltsmitglied über Voice PE eine Archivfrage stellt, die mehrere Mail- oder Dokumentsuchen auslöst (wie im Befund aus PROJ-154 AK-24), dann kommt die richtige Antwort und nicht „Alice antwortet gerade nicht“. Dauer und Prompt-Länge der längsten Runde kommen in `design.md`.
- [ ] AK-25 (Live-Test nach Deploy): Angenommen zwei Nutzer stellen kurz nacheinander je eine Frage, die das LLM braucht (WebApp und Voice PE, oder zweimal WebApp), wenn die zweite Anfrage mehr als 3 s wartet, dann bekommt der zweite Nutzer den Warte-Hinweis (AK-15 bzw. AK-16) und danach seine Antwort.

## Edge Cases
- EC-1: Der Client trennt die Verbindung (Barge-in im Speech-Gateway, Tab geschlossen), während Lebenszeichen laufen: Es werden keine weiteren Lebenszeichen gesendet und kein Fehler wird protokolliert (AK-3). Die Freigabe der Reservierung läuft wie bisher.
- EC-2: Die Obergrenze greift genau, während das LLM das erste Token liefert: Ein Token zählt als Fortschritt. Kommt es vor dem Ablauf an, wird nicht abgebrochen. Ein doppeltes `error`-Event oder Text nach dem `error`-Event darf es nicht geben.
- EC-3: Die Obergrenze greift in einer späteren Runde, nachdem schon Text gestreamt wurde: Der Text bleibt in der WebApp stehen (AK-19). Das Speech-Gateway hat den Text gegebenenfalls schon gesprochen und spielt danach die Timeout-Ansage.
- EC-4: Die Reservierung des anderen Nutzers endet nach PROJ-154 AK-4 erst nach 5 Minuten (Selbstablauf): Der wartende Nutzer bekommt den Warte-Hinweis einmal und Lebenszeichen bis dahin. Es gibt keinen Abbruch durch die Obergrenze (AK-7).
- EC-5: Der Warte-Hinweis wurde gesprochen, und der andere Nutzer ist kurz danach fertig: Die Antwort folgt ohne zusätzliche Warteansage (AK-16).
- EC-6: Das LLM-Gateway ist nicht erreichbar oder liefert einen Fehler: Das Verhalten bleibt wie heute (bestehender Fehlerweg). Die Obergrenze betrifft nur Aufrufe, die das Gateway an das LLM gegeben hat.
- EC-7: Ein Proxy zwischen Agent und Client puffert: Die Route `/api/stream/` hat Buffering schon ausgeschaltet. Lebenszeichen müssen beim Client ankommen, sobald sie gesendet sind (kein Sammeln im Agenten).
- EC-8: `alice-agent` wird während einer Anfrage neu gestartet: Die Verbindung bricht ab, und das Speech-Gateway meldet den Fehler wie heute. Die Reservierung endet nach PROJ-154 AK-4.

## Technische Anforderungen (optional)
- Lebenszeichen ändern nichts an den Daten, die bestehende Abnehmer auswerten (AK-2). Die Form (z. B. SSE-Kommentar) wählt die Factory.
- Alle neuen Texte für Nutzer (WebApp, Ansage) richten sich nach der Sprach-Einstellung des Nutzers. In der WebApp laufen sie über die i18n-Schicht.
- Abstand der Lebenszeichen, Obergrenze und die 3-s-Schwelle des Warte-Hinweises sind per Umgebungsvariable einstellbar.

## Offene Fragen
- Keine

## Product Decisions
- Obergrenze im Agenten statt Gesamt-Timeout im Speech-Gateway: Lebenszeichen per Timer kämen auch bei einem hängenden LLM-Aufruf weiter. Der Agent weiß als einziger, ob eine Runde Fortschritt macht. Das Speech-Gateway erkennt mit 15 s Lese-Timeout nur noch einen toten Agenten oder eine abgerissene Verbindung (2026-12-18)
- Lebenszeichen alle 5 s, Obergrenze 90 s ohne Fortschritt je LLM-Runde: 90 s liegt deutlich über dem gemessenen Einlesen von 20.740 Tokens (14,5 s) und erkennt trotzdem einen hängenden Aufruf weit vor dem Selbstablauf der Reservierung (5 Minuten) (2026-12-18)
- Wartezeit im LLM-Gateway zählt nicht zur Obergrenze: Sie ist durch die Reservierung aus PROJ-154 begrenzt. Ein Abbruch nach 90 s würde den zweiten Nutzer bestrafen, obwohl nichts hängt (2026-12-18)
- Warte-Hinweis an den zweiten Nutzer, einmal pro Anfrage ab 3 s Wartezeit hinter einem anderen Chat-Nutzer: Ohne Hinweis wirkt die lange Stille wie ein Hänger, besonders per Sprache. Kurze Wartezeiten bleiben unbemerkt, und mehrfache Ansagen würden stören (2026-12-18)
- Kein Hinweis auf Wer oder Was der anderen Anfrage: Privatsphäre im Haushalt (2026-12-18)
- Beim Abbruch durch die Obergrenze bestehende Timeout-Ansage im Speech-Gateway statt neuer Ansage. In der WebApp eine eigene Fehlermeldung, schon gestreamter Text bleibt stehen (2026-12-18)
- `AI_TIMEOUT_SECONDS` geht nach dem Deploy von der Übergangslösung 60 s zurück auf 15 s (2026-12-18)
