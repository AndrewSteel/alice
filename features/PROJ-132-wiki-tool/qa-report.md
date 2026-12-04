# QA-Bericht: PROJ-132 Wiki-Tool für den Agenten (#51)

**Stand:** 2026-12-03 · **Ergebnis:** bestanden (keine kritischen/hohen Fehler)

## Automatische Tests
- `alice-wiki-view/tests/test_wiki_tools.py` (Tools gegen Test-Wiki mit Attrappen für Register, Datenbank): Rechte (AK-2/3), Suche über Alias/Originalschrift/ISIN/IBAN-Hash (AK-5–7), gleiche Treffer wie die Ansicht (AK-9), Typ-Liste mit Gesamtzahl (AK-10), Parameterfehler (AK-11), keine Treffer (AK-12), Seitenkopf/Zustände/Quell-IDs (AK-13–15), Links inkl. zusammengeführt/kaputt (AK-16), „Verlinkt von“ (AK-17), `merged_ids` (AK-18), Kürzung und Nachladen (AK-19/20/23), 50er-Grenze (AK-21), Index-/Startseite, `SCHEMA/README/LINT` nicht lesbar (AK-22), Rückstand/leer/unavailable/Register-Ausfall (AK-24–27), manipulierte IDs (AK-28), fehlerhaftes Frontmatter (AK-29), nichts geschrieben (AK-4), neuer Commit nach Cache-Ablauf sichtbar (AK-37), 5.000 Seiten < 1 s (AK-36).
- `alice-chat-stream/tests/test_wiki_tools.py`: Angebot nur für admin/haushalt (AK-1/2), Tool-Schleife search → read → get_source_details mit kompakter Historie (AK-31), Beschreibungsregeln (AK-30), gelieferte Seiten (AK-32, Serverteil), Link-Entfernung bei Sprache auch über Chunk-Grenzen (AK-33), übrige Tools unverändert (AK-35).
- Bestehende Suiten: alice-wiki-view 49, alice-chat-stream 438 Tests grün.
- Frontend: `tsc --noEmit` grün.

## Nicht automatisch geprüft
- AK-32 (Klartext statt Link im Browser) und AK-34 (Spracheinstellung im Systemprompt, unverändert aus der bestehenden Logik): nur Logik/Typen geprüft, nicht im Browser.
- AK-38–40: Live-Tests nach dem Deploy (Mensch).

## Hinweise
- Gelieferte Seiten-IDs liegen in `sessionStorage`: auf einem anderen Gerät erscheinen ältere Wiki-Links im Verlauf als Klartext.

## Nachtest: Mehrwort-Suche, Teiltreffer, Suchregeln (Issue #53)

| AK | Ergebnis | Nachweis |
|----|----------|----------|
| AK-41 | ✅ | `test_multiword_any_order_and_partial_word` (alice-wiki-view) |
| AK-42 | ✅ | `test_partial_hits` inkl. Vergleich mit der Ansicht (AK-9) |
| AK-43 | ✅ | `test_wiki_search_description_rules` (alice-chat-stream) |
| AK-44 | offen | Live-Test nach Deploy (Mensch) |

Bestehende AKs unverändert grün.
