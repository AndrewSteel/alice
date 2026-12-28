# Architektur: PROJ-175 Finanz-Seite in der WebApp (#122)

**Spec:** [spec.md](spec.md) · **Stand:** 2026-12-28

## A) Betroffene Bausteine
```
Frontend (statischer Export, kein neuer Container)
+-- Route /finance (eine Seite für alle Adressen darunter, wie /wiki)
+-- components/Finance/   Seite, drei Ebenen, Reiter „Jahre“, Hinweise, Tabellen/Karten
+-- services/financeApi.ts  lesender Zugriff auf /api/finance/…
+-- i18n: de.ts / en.ts (Block „finance“), format.ts (Beträge, Prozent, Stück, Kurse)
+-- Sidebar/UserCard: Eintrag „Finanzen“ nach „Wiki“
+-- Sidebar/ServiceLinks: Link „Finance Upload“ entfällt
+-- Wiki/WikiSourcePanel: wiederverwendet (Beleg), Wiki unverändert
nginx: location ^~ /finance/ → /finance.html (wie /wiki/)
Unverändert: Finanz-API (PROJ-174), Datenbank, scripts/deploy-frontend.sh, finance_upload/
```

## B) Datenmodell
Nichts wird gespeichert, nichts in Konsole, localStorage oder Adresse außer Depot-Kennung und ISIN. Daten stehen nur im Speicher der geöffneten Seite. Rechte: `admin` und `haushalt`; die API prüft, die Oberfläche blendet nur aus.

## C) Abläufe
1. Adresse = Zustand: `/finance` (Übersicht), `/finance/<depot>` (Depot), `/finance/<depot>/<isin>` (Wertpapier); Reiter `?tab=jahre` (Vorgabe Aktuell). Link-Klicks nutzen `pushState`, „Zurück/Vor“ lesen die Adresse neu.
2. Je Ebene und Reiter genau ein Abruf (Übersicht: `/depots`, Depot: `/depots/{id}/positions`, Wertpapier: `…/instruments/{isin}`, Jahre: `…/years`). Neuer Abruf nur bei Wechsel oder „Aktualisieren“. Eine Abrufnummer verwirft verspätete Antworten (EC-6).
3. Erstes Laden: Platzhalter; Fehler: Text + „Erneut versuchen“. Aktualisieren: Zahlen bleiben, Ladeanzeige; Fehler: Zahlen bleiben mit Hinweis.
4. Fehlercodes der API werden in übersetzte Texte abgebildet; `depot_not_found`/`instrument_not_found`/`invalid_id` → „nicht gefunden“ mit Link zur Übersicht.
5. Beleg: Klick auf „Beleg“ öffnet die Wiki-Quellenansicht (Desktop rechts neben der Liste, Handy als Blatt von rechts über der Liste). Die Liste bleibt gemountet.
6. Gast: „Kein Zugriff“, kein Abruf. Nicht angemeldet: Anmeldung über die vorhandene Schutzschicht des `(main)`-Layouts.
7. Nicht gezählte Transaktionen: Schalter blendet sie grau mit Grund ein; Gegenstück-Link und der Hinweis „amount_mismatch“ schalten ein, scrollen hin und heben hervor.

## D) Technische Entscheidungen
- **Eine optionale Catch-all-Route wie beim Wiki**, weil der statische Export keine Laufzeit-Kennungen kennt; nginx liefert für alle `/finance/…` dieselbe Seite.
- **Keine Rechnung im Browser außer Käufe + Wiederanlagen**, centgenau über ganze Cent (BigInt) aus den Zeichenketten der API.
- **Zahlenformat über `Intl.NumberFormat` direkt mit den Zeichenketten**, damit nichts durch Gleitkomma verfälscht wird; Sortierung nach Zahlenwert, `null` immer am Ende, fehlender Wert → „–“, nie 0.
- **Warnzeichen als antippbares Popover** (Radix), per Tastatur erreichbar, nicht an Mausüberfahren gebunden.
- **Eigene Tabellen aus vorhandenen `ui/table`, `ui/tabs`, `ui/collapsible`, `ui/switch`, `ui/popover`**; am Handy Karten statt Tabelle (`useIsMobile`).
- **Test im Browser mit `page.route`-Attrappe** (erfundene Daten), kein neues Test-Framework im Repo-Check; Skript unter `frontend/e2e/`.

## E) Abhängigkeiten
- Pakete: keine neuen. Neue Umgebungsvariablen: keine.

## F) Test- und Deploy-Plan
| AK | Nachweis | Art |
|---|---|---|
| AK-1, 2, 3 | Menü je Rolle, Gast ohne Abruf, ohne Anmeldung Login | Browser |
| AK-4, 5 | Klickpfad, Neuladen, Zurück/Vor je Ebene und Reiter | Browser |
| AK-6 bis 9 | Übersicht, Sortierung, verkaufte eingeklappt | Browser |
| AK-10 bis 14 | Kopf, Transaktionen, Beleg, Nicht-gezählte | Browser |
| AK-15 bis 18 | Jahre auf drei Ebenen, Summe 1.050,30, Info | Browser |
| AK-19 bis 24 | Hinweise, „–“ statt 0, Mismatch, Antippen | Browser |
| AK-25 bis 29 | Abrufanzahl, Aktualisieren, Fehler, Nicht gefunden | Browser |
| AK-30 bis 33 | DE/EN-Format, Farben hell/dunkel, 375 px ohne Querlauf | Browser |
| AK-34, 35 | Link entfernt, Skript unverändert | Browser / Diff |
| AK-36 bis 39 | Live-Test | durch den Menschen |

Nicht ohne Produktivsysteme testbar: echte Finanz-API, Kurse, Beleg-Dokumente → Attrappe per `page.route` mit erfundenen Werten.

Deploy-Schritte für den Menschen:
1. `./scripts/sync-compose.sh`, danach nginx neu laden (neue Location `/finance/`).
2. `./scripts/deploy-frontend.sh`.

## Decision Log
| Entscheidung | Alternative | Abwägung |
|---|---|---|
| Reiter und Ebene in der Adresse (`?tab=`) | Reiter nur im Speicher | Neuladen und neuer Tab müssen denselben Reiter zeigen (AK-5) |
| Eigene Seite statt Einstellungsreiter | – | Spec verlangt Nutzermenü-Eintrag wie Wiki |

## Deployment

**Datum:** 2026-12-28, von `dev` (PR #124), durch den Nutzer: Compose-Sync, nginx-Neustart, Frontend-Deploy.

**Live-Test (Stand 2026-12-28):**
- Bestätigt (Nutzer): Link „Finance Upload“ fehlt in Seitenleiste und Dienste-Kachel, Menü „Finanzen“ führt zur Seite, Reiter „Aktuell“ und „Jahre“ zeigen Daten, Hinweise auf Betragsabweichungen in Übersicht, Depot und Transaktionsliste.
- AK-37, Befund: „1 Wertpapier unvollständig“ ließ sich keinem Wertpapier zuordnen. Ursache: Die Position (Verkauf ohne Zugang) hat Bestand 0 und steht im eingeklappten Bereich „Verkaufte Wertpapiere“; der Hinweis erscheint erst aufgeklappt, die Überschrift des Bereichs zeigte nichts an. Behoben mit `fix(PROJ-175)`: Unter der Überschrift stehen jetzt auch eingeklappt die Anzahl unvollständiger Wertpapiere und die Anzahl der Betragsabweichungen des Bereichs (Browser-Test ergänzt, ausgerollt und vom Nutzer bestätigt).
- AK-37, `amount_mismatch`: 8 Transaktionen, davon 7 Vorabpauschalen und 1 stornierter, nicht gezählter Verkauf. Der Nutzer möchte sie beheben. Ursache liegt in der Extraktion und in der Rechenprobe (PROJ-173), nicht in der Seite: Bei 6 Vorabpauschalen steht der Auszahlungsbetrag 0,00 statt der Vorabpauschale als Brutto, bei 1 ist das Brutto richtig, aber die Probe berücksichtigt den unterjährigen Kauf nicht; beim Verkauf wurden Steuern erfasst, die nicht einbehalten wurden.
- AK-36 (Desktop und Handy), AK-38 (Beleg) und AK-39 (alte App unter `/finance_upload/` erreichbar): bestanden (Nutzer).
