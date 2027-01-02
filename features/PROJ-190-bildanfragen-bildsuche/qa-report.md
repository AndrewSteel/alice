# PROJ-190: QA-Bericht

**Stand:** 2027-01-02 · **Ergebnis:** bestanden (AK-1 bis AK-19 automatisch; AK-20 bis AK-22 Live-Test nach Deploy durch den Menschen)

| AK | Prüfung | Ergebnis |
|---|---|---|
| AK-1, AK-3 | `test_clear_image_requests`, `test_clear_request_offers_only_image_search…`, `test_leuchtturm_…` | ✅ |
| AK-2, AK-11 | `test_mixed_requests`, `test_mixed_offers_all_searches…` | ✅ |
| AK-4, AK-5 | `test_other_requests` (Bildschirm, Bilderrahmen, Fotovoltaik, Aufträge mit Bildwort) | ✅ |
| AK-6 | 21 klare, 11 gemischte, 22 andere Sätze (de/en), < 300 ms je Satz | ✅ |
| AK-7 bis AK-9 | `test_followups_chain`, `test_followup_rules…`, `test_topic_change…` | ✅ |
| AK-10, AK-12 | Treffer beenden die Pflicht, `total` erreicht das LLM | ✅ |
| AK-13, AK-14 | `test_location_without_hits_retries_once…` (ein Versuch, ohne Schritt/LLM-Runde) | ✅ |
| AK-15, AK-16 | leeres Ergebnis / Fehler: Hinweis an das LLM, nichts anderes erzwungen | ✅ |
| AK-17, AK-18 | Gast ohne Pflicht; gleicher Codepfad für Sprache | ✅ |
| AK-19 | gesamte alice-agent-Suite: 939 Tests grün, Tool-Schema (golden) unverändert | ✅ |

Angepasst: `test_archive_tools.py::test_every_archive_tool_goes_to_the_new_service` liefert der Bildsuche jetzt einen Treffer, weil ein leeres Ergebnis mit Ort (AK-13) den vorgesehenen zweiten Aufruf auslöst.

Nicht live geprüft: echtes LLM, echter Bildindex (AK-20 bis AK-22).
