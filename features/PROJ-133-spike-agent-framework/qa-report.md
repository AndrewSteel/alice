# PROJ-133: Spike Agent-Framework — QA-Bericht (zweite Runde)

**Stand:** 2026-12-07 · **Getestet gegen:** Fakes (OpenAI-kompatibler Fake-LLM mit optionalem Kontextfehler, Tool-Mocks, Fake-`claude`); keine Produktivsysteme. Der Bericht der ersten Runde (Stand 2026-12-04) ist durch diesen ersetzt; seine Aussage zu AK-9 („Tools unverändert“) war falsch, weil nur eine gekürzte Kopie der Chat-Tools getestet wurde. Jetzt erzwingt ein Test die Gleichheit.

**Ergebnis:** alle von der Factory prüfbaren Kriterien bestanden; AK-16 bis AK-19 (Live-Tests, Entscheidung) liegen beim Menschen.

## Akzeptanzkriterien

| AK | Ergebnis | Beleg |
|---|---|---|
| AK-1 Matrix mit Spalte `alice-chat-stream` (Ist) | ✅ | `design.md` Abschnitt 2: Chat-Zeile bei den K.-o.-Kriterien, Chat-Spalte in der Matrix, jede Zelle mit Fundstelle im Code (`tools.py:41`, `streaming.py:62`, `memory.py:74` …) |
| AK-2 DeepSeek Harness entfernt, Checks grün | ✅ | `alice-agent-dsh/` gelöscht (Container, Tests); Makefile- und README-Zeile entfernt; `test_deployment.py::test_dsh_prototype_is_gone`; `scripts/test-node-services.sh`: „No Node service, nothing to test“; Begründung in `design.md` Abschnitt 3 |
| AK-3 Abbruch bei ungültigem Katalog | ✅ | `test_catalog.py` (ohne Kernaussage, ohne Quelle, unbekannte Kategorie; Meldung nennt die Frage), `test_measure.py::test_main_aborts_on_invalid_catalog` |
| AK-4 Inhalt und Quelle je Frage, Quoten, Median/Maximum | ✅ | `test_run_with_perfect_prototype`, `test_rates_are_separate_per_category` |
| AK-5 Quelle zählt nur im Antworttext | ✅ | `test_catalog.py::test_source_lists_tool_results_and_cards_never_count`, `test_measure.py::test_source_only_in_side_channels_does_not_count`, `test_chat_stream_thinking_and_side_channels_do_not_count_as_answer` (gleiche Regel für Prototyp und Chat-Stream) |
| AK-6 Katalog außerhalb des Repos, Ablageorte ignoriert | ✅ | `test_main_uses_catalog_from_given_path_outside_repo`, `test_catalog_and_result_locations_are_gitignored` (`catalogs/`, `catalog.local.json`, `results/`) |
| AK-7 `alice-chat-stream` (SSE) | ✅ | `test_chat_stream_sse_target_reads_full_answer`; Denktext zählt nicht |
| AK-8 Fehler → falsch, Lauf geht weiter | ✅ | `test_error_and_timeout_count_as_wrong_and_run_continues` (Timeout, HTTP 500, kein JSON), `test_chat_stream_error_event_is_wrong` |
| AK-9 Tools gleich wie im Chat, per Test erzwungen | ✅ | `alice-agent-pai/tests/test_tools_parity.py`: lädt `tools.py` und `calendar_tools.py` des Chats, vergleicht Namen, Beschreibungen, Parameter an der Registry und an der LLM-Anfrage (13 Tools); schlägt bei jeder Abweichung und bei jedem neuen Archiv-/Wiki-Tool im Chat fehl. Gegenprobe: eine geänderte Beschreibung in `tools.json` macht den Test rot |
| AK-10 Tool-Aufrufe mit Name, Argumenten, Ergebnis | ✅ | `test_document_question_answer_sources_and_tool_calls`, `test_http_endpoint_and_health` |
| AK-11 Kalender mit gültigem Zeitraum-Wert | ✅ | `test_calendar_tool_with_a_valid_range_value` (morgen, übermorgen, nächste Woche, diese Woche; der Mock-Kalender weist ungültige Werte ab), `test_invalid_range_never_reaches_the_calendar` |
| AK-25 Datum, Wochentag, Zeitzone im Kontext | ✅ | `test_llm_context_has_date_weekday_and_time_zone` (feste Testuhr: Montag 2026-12-07 09:30, Europe/Berlin), `test_date_context_follows_answer_language_and_time_zone` |
| AK-12 Depot-Szenario | ✅ | `test_depot_with_a_security_without_price` (drei Wertpapiere, eines ohne Kurs: je Wertpapier Stückzahl, Kurs, Wert, Summe 2500,00; ISIN ohne Kurs ohne Schätzung genannt; Hinweis „aus den Abrechnungen berechnet … abweichen“; jeder Cloud-Aufruf enthält genau eine ISIN und nichts Privates), `test_hybrid_scenario_cloud_gets_only_the_isin`, `test_cloud_tool_drops_everything_but_the_isin`, `test_no_price_means_no_invented_value` |
| AK-26 Zu große Tool-Ergebnisse | ✅ | `test_huge_tool_result_is_cut_and_the_answer_says_it_is_incomplete` (Fake-LLM mit Kontextgrenze, Ergebnis ca. 600 kB), `test_context_error_of_the_llm_ends_with_an_answer_not_an_error` (Kürzung abgeschaltet: Antwort „unvollständig“ statt Fehler), `test_other_llm_errors_are_not_swallowed` |
| AK-13 Container gesund, keine nginx-Route, nur mit Profil | ✅ | `test_deployment.py` (Profil `agent-spike`, Healthcheck, keine `ports`, `restart: "no"`, keine nginx-Erwähnung); Container-Test `alice-agent-pai` im `factory-verify` |
| AK-14 Konfiguration aus Umgebungsvariablen | ✅ | `config.py`, `.env.example` mit Platzhaltern und den neuen Variablen (`test_env_example_has_placeholders_for_all_settings`) |
| AK-27 `.env.example` gegen Nachbardienste | ✅ | `test_env_example_matches_neighbours_and_chat_template`: Dienstname und Port gegen die `--port` der Dockerfiles von `alice-llm-gateway` (8011), `alice-search-tools` (8023), `alice-wiki-view` (8025), `alice-calendar` (8009); Modell und Adressen gegen `alice-chat-stream/.env.example` |
| AK-15 Bericht in `design.md` | ✅ | Matrix (Abschnitt 2), Mock-Ergebnisse (6), Messanleitung mit drei Läufen, Mittel, Start/Stopp (7), Deploy-Schritte inkl. Aufräumen von Container, Image, Gateway-Client und lokaler Konfiguration (10); Runde 1 als nicht verwertbar gekennzeichnet (11) |
| AK-20 Aufwand Weg A | ✅ | `design.md` Abschnitt 4: A1–A5 mit Fehlendem, zu Bauendem, Stufe, Dateien, Umfang, Risiko |
| AK-21 Aufwand Weg B | ✅ | Abschnitt 4: B1–B13, Einordnung übernehmbar / neu anzubinden / neu zu bauen |
| AK-22 Gegenüberstellung und Empfehlung | ✅ | Abschnitt 4: Summen je Stufe, größte Risiken, was fehlt, Empfehlung Weg A (ausdrücklich keine Messaussage) |
| AK-23 Ergebnisdatei mit Antwort, Tool-Aufrufen, Fehler | ✅ | `test_result_file_has_answer_tool_calls_and_error` |
| AK-24 Mittel über Läufe | ✅ | `test_summarize_means_over_several_runs` (Inhalt 91,7 %, Quelle 91,7 %, wiki 66,7 %) |
| AK-16 bis AK-19 | ⏳ offen | Live-Tests und Entscheidung durch den Menschen nach dem Deploy |

## Edge Cases

EC-4 (Tool-Dienst nicht erreichbar → `tool_unavailable`, Frage zählt falsch): `test_tool_service_down_returns_error_result`. EC-6 (kein Kurs → kein Wert): `test_no_price_means_no_invented_value`, `test_missing_claude_binary_is_a_failed_price`. EC-7 (je ISIN ein Kurs, Summe lokal): Depot-Tests. EC-8 (Schritt- oder Zeitlimit → Teilantwort, nie leer): `test_step_limit_gives_a_partial_answer_never_an_empty_one`, `test_time_limit_gives_a_partial_answer` (der `claude`-Prozess wird beim Abbruch beendet). EC-9 (Chat ändert Tools): Paritätstest. EC-1, EC-3, EC-5: Entscheidung und Messzeitpunkt, Sache des Menschen.

## Sicherheitsprüfung

- **Cloud-Datenfluss:** Das Cloud-Tool hat einen Parameter und prüft das ISIN-Format; der Prompt wird im Code gebaut. `DE000TEST001; Menge 10 …` wird abgelehnt. Die Tests prüfen den vollständigen Prompt auf Namen, Mengen, Beträge und Dokumenttitel. Zusätzlich fließen keine Tool-Ergebnisse in `claude`.
- **Keine Zugangsdaten im Repo:** nur Platzhalter in `.env.example`; `.env` ist gitignoriert; Ergebnisdateien (private Daten) liegen im gitignorierten `results/`.
- **Prototyp nur im Docker-Netz:** keine veröffentlichten Ports, keine nginx-Route, nur mit Profil. Der Tool-Nutzer hat die Rolle `haushalt`/`admin`.
- **Prozesse:** der Cloud-Prozess wird bei Zeitüberschreitung und bei Abbruch der Anfrage beendet und abgewartet.
- Hinweis: Der Container läuft als root (wie die übrigen Dienste); das `claude`-Login-Volume ist schreibbar eingebunden.

## Gefundene und behobene Probleme (Runde 2)

- Das Schema des Prototyps nannte in Runde 1 den ungültigen Kalenderwert `week`; der Fake-LLM der ersten Runde hat ihn ebenfalls verwendet und das Problem verdeckt. Jetzt kommen Schema und Mock-Kalender aus den echten Werten.
- Nach einem Abbruch durch das Zeitlimit blieb der `claude`-Prozess laufen (Testwarnung „Event loop is closed“). Behoben, Test mit `-W error`.
