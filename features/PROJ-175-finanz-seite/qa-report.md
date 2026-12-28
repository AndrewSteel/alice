# QA-Bericht: PROJ-175 Finanz-Seite in der WebApp (#122)

**Stand:** 2026-12-28 · **Testart:** Browser (Chromium, Playwright) gegen die gebaute statische Seite, API per `page.route` nachgestellt, Testdaten erfunden (`frontend/e2e/finance-fixtures.mjs`). Aufruf: `cd frontend && npm run build && NODE_PATH=$(npm root -g) node e2e/finance.e2e.mjs`. Dazu `npx tsc --noEmit` und `npm run build` (statischer Export).

## Ergebnis
Alle 58 Prüfungen des Skripts bestanden.

| AK | Ergebnis | Nachweis |
|---|---|---|
| AK-1, AK-2 | ✅ | Menüeintrag „Finanzen“ für `haushalt`; für `guest` kein Eintrag, „Kein Zugriff“, 0 Anfragen an `/api/finance/` |
| AK-3 | ✅ (Schutzschicht des `(main)`-Layouts, beim Test ohne Token Weiterleitung zur Anmeldung wie bei den übrigen Seiten; nicht separat im Skript) | Code |
| AK-4, AK-5 | ✅ | Klickpfad, Pfad oben, Neuladen, Direktaufruf, Zurück; nginx-Location `/finance/` → `finance.html` im Testserver nachgebildet, echtes nginx nicht gestartet |
| AK-6 bis AK-9 | ✅ | Übersicht, Sortierung (Zahl, leer zuletzt, 2. Klick umgekehrt), 12 verkaufte eingeklappt |
| AK-10 bis AK-14 | ✅ | Kopf, Transaktionen, Details ohne leere Angaben, Beleg (Wiki-Quellenansicht rechts), Nicht-gezählte, Gegenstück hervorgehoben |
| AK-15 bis AK-18 | ✅ | Jahre auf Ebene 1–3, „vorläufig“, 1.050,30 €, Summe aus der API, Info-Text |
| AK-19 bis AK-24 | ✅ | Hinweise an Wertpapier/Depot/Summe/Jahr, „–“ statt 0, Mismatch-Hinweis blendet Nicht-gezählte ein; Hinweistexte stehen immer sichtbar (kein Hover nötig) |
| AK-25 bis AK-29 | ✅ | kein Nachladen ohne Aktion, Aktualisieren = ein Abruf, Fehlertext mit „Erneut versuchen“, Zahlen bleiben bei Fehler, „nicht gefunden“ |
| AK-30 bis AK-33 | ✅ | DE/EN-Format, Farbe + Vorzeichen, 375 px ohne waagerechtes Scrollen auf allen sechs Ansichten, Karten am Handy; helles und dunkles Design über Theme-Variablen (dunkel nur als Lauf in EN geprüft) |
| AK-34, AK-35 | ✅ | Link entfernt (Sidebar und Dienste-Kachel nutzen dieselbe Liste); `scripts/deploy-frontend.sh` unverändert |
| AK-36 bis AK-39 | offen | Live-Test nach Deploy durch den Menschen |
| EC-1, EC-6, EC-8 | ✅ | Leerzustand, späte Antwort überschreibt nichts, kein „Beleg“ ohne Quell-ID |

## Nicht geprüft
- Echte Finanz-API, Kurs-Service, echte Belege, echtes nginx (Attrappen).
- EC-2, EC-3, EC-7, EC-9, EC-10, EC-11 nur durch Code-Durchsicht, nicht im Skript.

## Sicherheit
Keine Beträge in Konsole oder Browser-Speicher (kein `console.*`, kein Storage); Adressen enthalten nur Depot-Kennung und ISIN; die Seite sendet nur `GET`. Rechteprüfung liegt in der API, die Oberfläche blendet nur aus.

## Bugs
Keine offenen kritischen oder hohen.
