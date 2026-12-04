# QA-Bericht: PROJ-131 Wiki-Ansicht in der WebApp

**Stand:** 2026-12-03 · **Ergebnis:** bestanden, keine kritischen oder hohen Fehler

Getestet mit Pytest gegen die Schnittstelle (`alice-wiki-view/tests`, 18 Tests; Register, Datenbank und Such-Dienst als Attrappen mit einem Test-Wiki) und im Browser (Playwright, Chromium) gegen die statisch gebaute WebApp mit derselben Schnittstelle. Zusätzlich: `alice-source-registry` (148 grün, neuer Test für `scan=false`), `alice-search-tools` (neuer Test für `offset`), Container-Smoke-Test des neuen Dienstes.

| AK | Ergebnis | Nachweis |
|---|---|---|
| AK-1 | ✅ | Browser: UserCard-Eintrag nur für haushalt/admin (Code), `/wiki` lädt |
| AK-2 | ✅ | `test_access_roles` (401/403 für alle fünf Routen); Browser: guest wird von `/wiki/...` auf `/` weitergeleitet |
| AK-3 | ✅ | Login-Weiterleitung der bestehenden Route (`ProtectedRoute`) |
| AK-4 | ✅ | Browser: nur GET-Anfragen; Dienst hat keinen Schreibweg; `test_tree_without_scan_changes_nothing_in_the_repo` |
| AK-5 – 10 | ✅ | `test_tree`, Browser: Ordner mit Anzahl, Index-Seite, URL `/wiki/<id>`, Seitenlinks, Browser-Zurück |
| AK-11 – 15 | ✅ | `test_search`, `test_search_ranking_and_snippet`; Browser: Alias „华为“, vollständige IBAN mit Leerzeichen, Hervorhebung, Leerzustand, Leeren zeigt den Baum |
| AK-16 – 26 | ✅ | `test_page_states_and_no_comments`, `test_page_links_sources_backlinks`; Browser: Widerspruch hervorgehoben, Veraltet grau mit Verweis, Chips (gelöscht/unbekannt), kaputter Link als Klartext, kein Kommentar/Skript/`javascript:`-Link, Verlinkt von, Quellen dieser Seite |
| AK-27 – 32 | ✅ | `test_source_panel`, `test_source_deleted_unknown_and_down`; Browser: Zusammenfassung, Text „gekürzt“ + Weiterlesen, Mail ↔ Anhang, gelöschte Quelle, Pfad, kein Download |
| AK-33 – 36 | ✅ | `test_lint`, `test_merged_and_unknown_ids`; Browser: Prüfbericht mit Datum und 36-h-Hinweis, Weiterleitung der URL mit Hinweis, „Seite nicht gefunden“ |
| AK-37, 38, 39 | ✅ | `test_tree_duplicate_titles_and_empty`, `test_parse_robustness`, `test_registry_down_and_db_down` (503 bzw. Chips nur mit ID); Browser: fehlerhafte Seite mit Hinweis |
| AK-40 | ✅ | `test_freshness_and_incremental_read` (nur geänderte Datei wird nachgelesen, Daten nie älter als `max_age`) |
| AK-41 | ✅ | `test_path_manipulation_never_reads`, `test_merged_and_unknown_ids` (`..`, Leerzeichen, zu lange IDs → 404, kein Dateizugriff) |
| AK-42 | ✅ | siehe AK-41 (URL wird nie zu einem Pfad) |
| AK-43 | ✅ | Browser bei 375 px: kein horizontales Scrollen, Baum als Sheet, Quellenpanel als Vollbild-Sheet |
| AK-44 | ✅ | 5.000 Seiten + 1 Seite mit 300 Quellen im Speicher: Aufbau 0,26 s, Baum 4 ms, Suche 6–300 ms (erste Volltextsuche), Seite < 5 ms (ohne Netz zum Register) |
| AK-45, 46 | offen | Live-Tests nach dem Deploy (Mensch) |

## Sicherheit
- Rolle (`admin`/`haushalt`) wird bei jedem Aufruf aus `alice.users` gelesen, nicht aus dem Token; inaktive/unbekannte Nutzer → 403.
- Nur lesen: Register-Aufruf mit `scan=false`, keine Commit-Methode im Client; nur Pfade, die das Register unter `wiki/` listet.
- LLM-Inhalt wird ohne HTML gerendert; nur `src:`, `page:`, `http(s):` werden Links (externe mit `noopener noreferrer`), Bilder entfallen (keine Fremd-Requests).
- Keine Zugangsdaten im Code; `.env.example` nur mit Platzhaltern; keine Route zu Register oder Such-Dienst.

## Bekannte Grenzen
- Das Weiterlesen eines gekürzten Quelltexts nutzt den neuen `offset` im Such-Dienst; die Seitenmarken bleiben im Text als Überschriften erhalten.
- Gelöschte Quelle: der Such-Dienst liefert keinen Inhalt, das Panel zeigt nur Kopf und Hinweis.
- Das Datum der letzten Änderung einer Seite entfällt (nicht einfach ermittelbar).
- Nicht live geprüft: echtes Wiki, echtes Register/NAS, echte Vorschaubilder (Attrappen).

## Nachtest: Mehrwort-Suche mit Teiltreffern (Issue #53)

| AK | Ergebnis | Nachweis |
|----|----------|----------|
| AK-47 | ✅ | `test_multiword_any_order_and_partial_word` |
| AK-48 | ✅ | `test_multiword_ranking` |
| AK-49 | ✅ | `test_partial_hits`, `test_partial_only_without_full_hit` |
| AK-50 | ✅ | `test_iban_with_spaces_not_split` |

Service-Tests `alice-wiki-view` (54) und `alice-chat-stream` grün, `tsc --noEmit` grün. Bestehende AKs unverändert grün. Keine kritischen oder hohen Fehler.
