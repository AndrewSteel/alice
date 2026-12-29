# Architektur: PROJ-176 Prüfbedarf in der ETL-Status-Ansicht (#130)

**Spec:** [spec.md](spec.md) · **Stand:** 2026-12-29

## A) Betroffene Bausteine
```
alice-etl-status (bestehend, PROJ-122)        kein neuer Container
+-- neu: Merker lesen (Zahlen, Liste), Abhaken, Zurücknehmen — nur admin
+-- Quellen-Detail: neuer Abschnitt "review" mit den Werten hinter jedem Merker
+-- /etl/state: zusätzliche Zahl "review.open" für die Kachel
PostgreSQL
+-- neue Tabelle alice.etl_review_checks (Häkchen) + Teil-Indizes auf den Merker-Spalten
Frontend
+-- ETL-Seite: neuer Reiter "Prüfbedarf" (Anzahl in der Beschriftung), Direktsprung per #review
+-- Quellen-Detail: Abschnitt "Prüfbedarf" mit "Als geprüft markieren" und "Inhalt ansehen" (Quellenpanel PROJ-131)
+-- Kachel "ETL": neue Zeile "Prüfbedarf"
+-- i18n de/en
nginx: keine Änderung (/api/etl/ ist schon geroutet)
```

## B) Datenmodell
- **Merker sind abgeleitet, nie gespeichert.** Eine einzige Abfrage (CTE in `queries.py`) vereinigt die sieben Merker aus `doc_documents`, `doc_bank_statements`, `doc_invoices`, `doc_security_settlements`, `fin_transactions`; gelöschte Quellen und Quellen ohne Zeile scheiden aus. Jeder Merker liefert einen **Vergleichswert** (Text):
  - Saldo / Positionen / Beträge: Differenz (normalisiert, `50.0` = `50.00`); fehlt sie: leer
  - Abrechnung ohne Transaktion: sortierte Liste der fehlenden Pflichtfelder (Spiegel von `REQUIRED` in `alice-document-database`); nur bei Stufe `database` = `done` und ohne Zeile in `fin_transactions`
  - Storno ohne Original: stornierte Auftragsnummer
  - Klassifizierung unsicher: erkannter Typ (nicht die Sicherheit)
  - Sprache unsicher: MD5 der Zusammenfassung
- **Neu: `alice.etl_review_checks`** (`source_id`, `flag`, `compare_value`, `checked_by`, `checked_at`; Schlüssel `source_id + flag`). Ein Fall ist **geprüft**, wenn eine Zeile mit gleichem Vergleichswert existiert, sonst **offen**. Dadurch verfällt das Häkchen von selbst bei geändertem Wert (AK-20), überlebt den Neuaufbau (AK-19, die Tabelle liegt außerhalb der Stufen), wirkt wieder, wenn Merker oder Quelle zurückkehren (EC-5/6) und ändert nie Dokument-, Finanz- oder Stufendaten (AK-23). Kein Fremdschlüssel auf `doc_*`.
- **Ereignisse:** Abhaken/Zurücknehmen schreibt `source_events` (`review_checked`, `review_unchecked`) mit Merker und Admin-Name.

## C) Abläufe
- `GET /etl/review` → Zahlen je Merker (offen, geprüft, gesamt offen).
- `GET /etl/review/items?flag=&status=open|checked|all&q=&limit=&offset=` → Seite der Fälle, neueste Dokumentdaten oben, ohne Datum zuletzt; Merker ist je Zeile ein Fall (zwei Merker = zwei Zeilen, AK-7). Suche über Titel (ILIKE) oder `id`.
- `POST /etl/sources/{id}/review/{flag}/check` mit `{compare_value}`: wird nur gesetzt, wenn der Wert, den der Admin gesehen hat, noch der aktuelle ist, sonst 409 `changed` (EC-4/EC-2). Zweiter Aufruf aus zweitem Tab ändert nichts und meldet keinen Fehler (EC-3). `DELETE .../check` nimmt zurück, idempotent.
- Detail: `review` = Liste der Merker der Quelle mit Status und den Werten laut Spec-Tabelle (zusätzlich Summe der Buchungen/Positionen, Gebühren, Steuern aus den Tabellen).
- Zugriff wie das übrige Modul: JWT + Rolle `admin` aus der DB bei jeder Anfrage (401/403). Datenbank weg → 503, die Seite zeigt das bekannte Banner; Aktionen sind dann deaktiviert.

## D) Frontend
- Reiter "Prüfbedarf" in `EtlPage` (hält Auswahl/Filter/Seite im Zustand der Komponente, Auto-Refresh lädt nur nach). Filterchips je Merker mit Anzahl, Statusfilter, Suche, Seiten (50). Tabelle auf 375 px als Karten ohne Horizontalscroll.
- Zeile → Quellen-Detail (Seitenleiste). Dort Abschnitt "Prüfbedarf" und „Inhalt ansehen“ öffnet `WikiSourcePanel` aus PROJ-131 darüber; Schließen lässt Detail und Liste unverändert.
- Kachel: Zeile "Prüfbedarf" (`state.review.open`), Klick öffnet `/etl#review`; die Ampel (`traffic_light`) bleibt unverändert.

## E) Tests
- pytest gegen Wegwerf-Postgres (`tests/test_review.py`): Zahlen, Liste, Sortierung, Suche, 120 Fälle, zwei Merker, gelöschte Quelle, Stufe `database`, Abhaken/Zurücknehmen/Verfall/Neuaufbau, Zugriff (401/403), Last (60 000 Quellen / 5 000 Merker < 1 s).
- Frontend: `npx tsc --noEmit`, `npm run build`, Browser-Prüfung mit Attrappe.

## F) Annahmen
- Die Sicherheit der Klassifizierung wird als Prozent angezeigt, wenn der Wert ≤ 1 ist (×100), sonst unverändert.
- Gebühren/Steuern stehen nur mit vorhandener Transaktion zur Verfügung; sonst „nicht erkannt“.

## G) Umsetzungsnotizen
- Backend: `alice-etl-status/app/review.py` (Abfragen, Abhaken, Detailwerte), Routen in `main.py`; `/etl/state` liefert zusätzlich `review.open` (ändert die Ampel nicht).
- Schema: Abschnitt 32 in `sql/init-schema.sql` und `sql/migrations/2026-12-29_PROJ-176_review_checks.sql` (Tabelle `etl_review_checks`, Teil-Indizes).
- Frontend: `EtlReview.tsx` (Reiter), `EtlReviewSection.tsx` (Detail-Abschnitt, Formatierung, Quellenpanel), Kachelzeile in `EtlTile.tsx`, Texte unter `etl.review.*`.
- Abweichung: Die Kachelzeile steht als eigene Schaltfläche unter den drei bestehenden Zeilen (die Kachel ist selbst eine Schaltfläche, eine verschachtelte wäre ungültiges HTML).
- Die Auswahl, Filter und Listenseite liegen im Zustand der Reiter-Komponente; ein Wechsel auf einen anderen Reiter setzt sie zurück, Öffnen/Schließen des Details oder des Quellenpanels nicht.

## Deployment

**2026-12-29** (PR #131, vom Menschen deployt): Migration `sql/migrations/2026-12-29_PROJ-176_review_checks.sql` angewendet, `alice-etl-status` neu gebaut, Frontend gebaut und synchronisiert, nginx neu gestartet. Geprüft: `alice-etl-status` und nginx `healthy`, keine Fehler im Log.

**Live-Test AK-30:** Die Kachel „ETL“ zeigt die Zeile mit Zahl, der Reiter „Prüfbedarf“ ist vorhanden, ein Merker wurde abgehakt und zurückgenommen (beide Ereignisse stehen an der Quelle), Datenabgleich vorgenommen.

**Hinweis aus dem Betrieb:** Eine Hand-Korrektur von Werten unter `fields` lässt `classify` nicht erneut laufen (nur Änderungen an `content` oder `type`). Die Merker `balance_mismatch`, `line_items_mismatch` und `amount_mismatch` bleiben deshalb nach der Korrektur stehen, bis sie in der Quell-Markdown auf `false` gesetzt werden oder der Fall abgehakt wird.

**Nachbesserung 2026-12-29** (`1b00bb2`, live geprüft): Das Quellenpanel („Inhalt ansehen“) lud bei jeder automatischen Aktualisierung neu und flackerte, weil `onForbidden` bei jedem Rendern eine neue Funktion war. `EtlReviewSection` übergibt jetzt eine feste Funktion, wie Wiki und Finanz-Seite.
