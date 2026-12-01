# QA-Bericht: PROJ-129 Wiki-Ingest

**Stand:** 2026-12-02 · **Ergebnis:** bestanden (keine kritischen/hohen Fehler); Live-Tests AK-50–52 nach Deploy durch den Menschen.

Geprüft mit Wegwerf-Postgres/Redis, echtem Register (in-process), temporärem Git-Repo und Gateway-Mock (kein echtes LLM, kein NAS).
`scripts/test-services.sh`: alice-wiki-ingest 51 Tests, alice-source-registry 144, alice-etl-rebuild, alice-rag-index grün. `scripts/test-containers.sh`: alice-wiki-ingest, alice-source-registry, alice-etl-rebuild grün (Rauchtest inkl. Ingest/Ersetzen/Entfernen im Image).

| AK | Ergebnis | Nachweis |
|---|---|---|
| AK-1, 8, 10 | ✅ | `test_ingest_writes_pages_in_one_commit`: ein Commit `wiki: <id> <title>` (Alice ETL), nur `wiki/`, Ereignis nennt angelegte/geänderte Seiten |
| AK-2–7 | ✅ | `test_classify_not_settled…`, `…failed_permanent…`, `test_only_important_mails`, `test_images_skipped…`, `test_attachment_gets_important_parent_mail`, `test_database_stage_not_needed` |
| AK-9 | ✅ | `test_no_statements_no_commit` |
| AK-11–13 | ✅ | Struktur beim Start, Frontmatter, Quellenlinks, Typ-Index |
| AK-14, 15 | ✅ (Format) | Links über `src:<id>`/`page:<id>`; Seiten-ID bleibt bei Umbenennung (Dateiname folgt dem Titel, `test_pages`). Auflösung über das Register ist Sache von PROJ-131/132 |
| AK-16–21 | ✅ | Alias/Titel-Zusammenführung, ungültige Antworten (4 Varianten), Seitenlinks, Erhalt fremder Aussagen, 300 Quellen, Veraltet mit Datum |
| AK-22–24 | ✅ | `test_securities_and_depots` (ISIN-Alias, Chronik, Depot-Verlinkung) |
| AK-25–27 | ✅ | Sprache aus Konfiguration im Prompt, Alias in Originalschrift findet Seite als Kandidat |
| AK-28–31 | ✅ | Änderung, Löschung ohne LLM, EC-6, Kategoriewechsel in beide Richtungen |
| AK-32–39 | ✅ | Schlüssel/Thinking aus, Neu vor Bestand, Sperre, Fenster, Chronologie (inkl. `captured`), Einzel-Anstoß, Sammel-Commit, Abschnitte ohne Auslassung |
| AK-40–46 | ✅ | Gateway weg, kein JSON, Zeitgrenze (5 → `failed_permanent`), Absturz beim Schreiben mit Journal-Rückbau, gesperrte Markdown, kaputte Seite, Parallelität 2, Hand-Änderungen |
| AK-47, 48 | ✅ | Reset behält `SCHEMA.md`/`README.md`; Hook im Neuaufbau nur bei „ab wiki“ |
| AK-49 | ✅ | keine nginx-Route angelegt |
| AK-53–56, 58–61 | ✅ | `test_schema_hand_change_and_pause`, `test_all_seven_states_and_contradiction`, `test_cannot_delete_foreign_statement` |
| AK-57 | ✅ (durch Lesen) | `app/templates/SCHEMA.md`: Seitentypen, sieben Zustände, Widerspruch, Belege, Entwicklung, Konfliktprioritäten, Sprache; keine `raw/`/`sources/`/`log.md`/Query/Web/Obsidian-Abschnitte |
| AK-50–52 | ⏳ nicht live geprüft | nur mit echtem LLM/Daten nach Deploy |

## Sicherheit
- Keine Route in nginx, keine Zugangsdaten im Repo (`.env.example` nur Platzhalter); Wiki-Pfade im Register werden gegen `wiki/…​.md` ohne `..` geprüft (Test `test_only_paths_below_wiki`).
- LLM nur über das Gateway mit Hintergrund-Schlüssel; Antworten werden nie als Seitendatei übernommen, nur als geprüfte Operationen.

## Bekannte Grenzen
- Kandidatenauswahl über Namen/Aliase: Entitäten, die im Quelltext anders geschrieben sind als in Titel/Alias, findet erst PROJ-130 (Dubletten).
- Ändert ein Mensch eine Seite zwischen Phase 1 und 2 eines Ingests, verweisen Operationen auf verschwundene Aussagen ins Leere und werden übersprungen (kein Fehler).
- Neue Eltern-Mail setzt `wiki` eines Anhangs nicht zurück (PROJ-124-Verhalten bleibt).
