# PROJ-156: Testbericht

Getestet mit Fake-LLM und Wegwerf-Datenbanken (Factory, keine Produktivsysteme). Zeitgrenzen in den Tests herabgesetzt (Millisekunden statt Sekunden).

| AK | Ergebnis | Nachweis |
|---|---|---|
| AK-1 | ✅ | `test_liveness.py::test_heartbeat_between_slow_items_and_nothing_after_the_end` (Lebenszeichen zwischen langsamen Elementen, Intervall ab letzter Zeile) |
| AK-2 | ✅ | WebApp: Parser liest nur `data:`-Zeilen (Typprüfung/Build); Speech-Gateway: `test_keepalive_comments_are_ignored`; Eval: `test_chat_stream_keepalive_and_queue_wait_do_not_change_the_answer` |
| AK-3 | ✅ | `test_heartbeat_...nothing_after_the_end`, `test_closing_stops_the_source` (keine Aufgabe bleibt offen) |
| AK-4 | ✅ | Der Umhüller sitzt nur um `stream_chat`; `test_fast_source_gets_no_heartbeat`; HA-Schnellweg unverändert (bestehende Tests grün) |
| AK-5, AK-12 | ✅ | Umgebungsvariablen `STREAM_HEARTBEAT_SECONDS`, `LLM_STALL_SECONDS`, `QUEUE_NOTICE_SECONDS`; `test_interval_zero_passes_through` |
| AK-6 | ✅ | `test_round_without_progress_is_aborted_with_own_error_code`, `test_stall_after_first_tokens_...` |
| AK-7 | ✅ | `test_wait_in_gateway_does_not_count` (Wartezeit 0,9 s > Grenze 0,4 s, kein Abbruch) |
| AK-8 | ✅ | `test_long_round_with_progress_is_not_aborted` |
| AK-9 | ✅ (Fake) | Der offene Aufruf wird abgebrochen (`header-wait-cancelled`, `closed`); Gateway-Seite: bestehendes „Aufrufer weg gibt Platz frei"; Freigabe der Reservierung im `finally` des Endpunkts. Echtes llama.cpp live |
| AK-10 | ✅ | `error` mit `code = llm_stalled`, danach genau ein `[DONE]`, kein `done`, kein zweites `error` |
| AK-11 | ✅ | Log-Warnung (Runde, Prompt-Zeichen, Dauer), Zähler `chat_llm_stalled_total` (Test prüft den Zählaufruf) |
| AK-13 | ✅ | `test_wait_in_gateway_does_not_count` (genau ein `queue_wait`); Gateway: `test_waiting_behind_other_chat_then_running` |
| AK-14 | ✅ | `test_no_wait_notice_behind_other_callers`; Gateway: `test_waiting_behind_openwebui_is_not_behind_chat` |
| AK-15 | ⚠️ nur Typprüfung/Build | Statuszeile über i18n (`chat.queueWait`), Zustand `queueWaiting` wird bei jedem Folge-Event gelöscht; nicht im Browser angesehen (braucht laufenden Agenten mit Warte-Ereignis) |
| AK-16 | ✅ | Speech-Gateway: `test_queue_wait_spoken_once_instead_of_waiting_message`, `test_queue_wait_sie_variant` |
| AK-17 | ✅ | `test_notice_carries_nothing_about_the_other_request`; Gateway-Status ohne Angaben zur anderen Anfrage |
| AK-18 | ✅ | `test_stalled_error_is_a_timeout_other_errors_are_not` |
| AK-19 | ⚠️ nur Typprüfung/Build | `chat.errors.llmStalled` (de/en), gestreamter Text bleibt (Reducer `error` hängt eine Meldung an) |
| AK-20, AK-21 | ✅ (Logik) | Lebenszeichen setzen den httpx-Lese-Timeout zurück (Bytes kommen an); ohne Daten greift er wie heute. Kein Test mit echten 40 s |
| AK-22 | ✅ | `.env.example` und `config.py` stehen auf 15; Deploy-Schritt in `design.md` und im PR |
| AK-23 | ✅ | `alice-agent` 567, `alice-agent-eval` 33, `alice-llm-gateway` 49 Tests grün; `alice-speech-gateway`: 106 Tests grün (neue 5 inklusive), 9 bereits vorher rote Tests in der Factory-Umgebung (fehlende Abhängigkeiten, nicht durch diese Änderung); Frontend `tsc` und Build |
| AK-24, AK-25 | nicht live geprüft | Live-Tests nach Deploy |

Bekannte Grenzen:
- Ohne Statusantwort des Gateways zählt die 90-s-Grenze ab Aufrufbeginn (Rückfall).
- Zwei Anfragen derselben Reservierung gleichzeitig kommen nicht vor.

Sicherheit: Statusabfrage nur mit Schlüssel mit `reserve`-Recht, Kennung wird geprüft, Antwort ohne Angaben zu anderen Anfragen; keine Zugangsdaten im Repo.
