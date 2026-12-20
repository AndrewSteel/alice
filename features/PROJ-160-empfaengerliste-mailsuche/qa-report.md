# PROJ-160: QA-Report

Getestet mit `scripts/test-services.sh alice-search-tools alice-agent` (Fake-Weaviate, Wegwerf-Postgres).

| AK | Ergebnis | Beleg |
|----|----------|-------|
| AK-1–4 | ✅ | `test_mail_hit_fields`, `test_mail_recipients_count_preview_matched`, `test_mail_without_to_recipients` |
| AK-5–7 | ✅ | `test_mail_recipients_count_preview_matched` (1 Treffer, 10 von 150, CC mit `cc: true`) |
| AK-8 | ✅ | `test_mail_filters` unverändert grün |
| AK-9–10 | ✅ | 5 Rundmails × 150 Empfänger: Ergebnis < 12.000 Zeichen mit und ohne `recipient` |
| AK-11 | ✅ | `get_source_details` unverändert, `test_details.py` grün |
| AK-12 | ✅ | Tool-Beschreibung angepasst, Golden-Schema aktualisiert |
| AK-13 | ✅ | alice-search-tools 93 passed, alice-agent 754 passed |
| AK-14–16 | nicht live geprüft | Live-Tests nach Deploy durch den Menschen |

Bugs: keine kritischen oder hohen.
