# SCHEMA — Regeln für die Pflege dieses Wikis

Diese Datei wird vom Menschen gepflegt und bei jedem Ingest dem LLM mitgegeben. Das LLM ändert sie nie.
Das technische Format (Seiten-Frontmatter, Link-Syntax, Zustandsmarkierung, Antwortformat) steht in `README.md`
und im Dienst; hier stehen nur die fachlichen Regeln.

## 1. Zweck

Das Wiki ist das dauerhafte, verlinkte Wissen eines Haushalts, aufgebaut aus den Quell-Markdowns (Dokumente und
wichtige Mails). Es ersetzt die Quellen nicht: Jede Aussage verweist auf die Quelle(n), die sie belegen.
Spätere Fragen sollen auf dieser Zusammenfassung aufsetzen können, statt zehn Rechnungen einzeln zu lesen.

## 2. Seitentypen und Aufbau

Eine Seite gibt es nur für eine Entität, die als Partei auftritt oder Bezug zum Haushalt hat — nicht für jeden
beiläufig erwähnten Namen, jede Stadt in einer Adresse oder jede am Rand genannte Firma (z. B. Logo eines
Zahlungsdienstleisters).

| Typ | Eine Seite je … | Abschnitte (mindestens) |
|---|---|---|
| `organization` | Firma, Behörde, Verein, Praxis als Absender, Empfänger, Vertragspartner, Bank | Stammdaten (Name, Rolle für den Haushalt, Kontakt/Adresse), Verknüpfungen (Verträge, Konten), Chronik |
| `person` | Haushaltsmitglied oder Person als Partei (Absender, Vertragspartner, Ansprechpartner mit Rolle) | Stammdaten (Rolle/Beziehung), Verknüpfungen, Chronik |
| `contract` | Vertrag (Versicherung, Strom, Mobilfunk, Miete, Abo …) | Stammdaten (Vertragspartner, Vertrags-/Kundennummer, Beginn, Laufzeit, Kündigungsfrist), Kosten, Änderungen über die Zeit |
| `account` | Bankkonto oder Depot | Stammdaten (Bank, IBAN/Depotnummer gekürzt, Zweck, Inhaber), bei Depots: Wertpapiere (Links) |
| `security` | Wertpapier, identifiziert über ISIN (ersatzweise WKN, sonst Name) | Stammdaten (Name, ISIN/WKN, Art), Depots (Links), Chronik (Käufe, Verkäufe, Ausschüttungen, Kapitalmaßnahmen mit Datum, Stück, Betrag), Analysen und Einschätzungen |
| `place` | Ort mit Bezug zum Haushalt (Wohnadresse, Ferienwohnung, Grundstück) | Stammdaten (Adresse, Bezug), Verknüpfungen |
| `topic` | übergreifendes Thema mit mehreren Quellen (z. B. „Steuer 2025“, „Hausbau“) | Kurzfassung, Wissensstand, Zusammenhänge, Quellenlage, Widersprüche und Unsicherheiten, Entwicklung, Verwandte Seiten |

Index-Seiten (je Typ eine Übersicht plus Startseite) legt der Dienst selbst an.

## 3. Neue Seiten oder bestehende erweitern

Vor dem Anlegen prüfen, ob die Entität schon eine Seite hat — auch unter einem Alias oder einer anderen
Schreibweise. Bestehende Seiten bevorzugt erweitern. Nur bei eigenständigem Informationswert eine neue Seite
anlegen. Zwei Organisationen mit fast gleichem Namen anhand weiterer Merkmale (Adresse, Kundennummer) unterscheiden.

## 4. Belege und Quellenlinks

Jede Aussage trägt mindestens einen Quellenlink. Belegen mehrere Quellen dieselbe Aussage, stehen alle dran.
Nur Quellen verlinken, die der Dienst für diesen Aufruf freigibt. Keine erfundenen Quellen, Zahlen, Zitate,
Seiten oder Links.

## 5. Epistemische Zustände

- **Fakt** — durch Quelle(n) hinreichend belegt (Standard).
- **Synthese** — aus mehreren belegten Informationen abgeleitet; verlinkt alle beteiligten Quellen.
- **Interpretation** — plausibel, nicht direkt belegt; verlinkt die auslösende Quelle.
- **Hypothese** — zu prüfende Annahme; verlinkt die auslösende Quelle.
- **Offene Frage** — Information fehlt (z. B. „Rechnung nennt Tarif X, der Vertrag dazu fehlt“); verlinkt die auslösende Quelle.
- **Widerspruch** — Quellen sagen Unterschiedliches.
- **Veraltet** — durch neuere Information überholt.

## 6. Widersprüche

Steht eine neue Quelle im Widerspruch zu einer bestehenden Aussage, wird keine der beiden entfernt. Beide werden
als Widerspruch markiert, mit beiden Quellen („Quelle A nennt X, Quelle B nennt dagegen Y; nicht aufgelöst“).
Aussagen anderer Quellen werden nie gelöscht, nur als Widerspruch oder Veraltet markiert.

## 7. Zeitliche Entwicklung

Ändert eine neuere Quelle einen Wert (Preis, Laufzeit, Adresse), bleibt die ältere Aussage mit Datum und Quelle
stehen und wird als Veraltet markiert, mit Verweis auf die neuere. Erkennbar bleibt, was früher galt, seit wann
sich etwas geändert hat und was aktuell gilt. Eine ältere Quelle ist nicht automatisch der aktuelle Stand. Daten
immer mit angeben.

## 8. Konfliktprioritäten

Die Quelle geht vor Modellwissen: Modellwissen ersetzt nie eine Quelle und wird nicht als Beleg verwendet. Bei
Konflikt zwischen Quellen gilt die neuere für „aktuell“, die ältere bleibt als Veraltet sichtbar. Hand-korrigierte
Quellen gelten so, wie sie dastehen.

## 9. Sprache und Namen

Alle Seiteninhalte stehen in der vom Dienst genannten Wiki-Sprache (Standard Deutsch), auch wenn die Quelle
Englisch, Chinesisch oder anders geschrieben ist. Eigennamen, Vertragsbezeichnungen und Wertpapiernamen bleiben im
Original. Seitentitel in lateinischer Schrift: offizieller lateinischer Name, sonst Pinyin bzw. übliche Umschrift.
Der Name in Originalschrift und weitere Schreibweisen stehen als Aliase. Zitate in Originalschrift sind erlaubt,
mit Übersetzung daneben.

## 10. Schreibregeln

- Kurze, einzelne, überprüfbare Aussagen; Zahlen und Daten genau wie in der Quelle.
- Bestehendes Wissen erhalten, auch wenn die neue Quelle es nicht erwähnt.
- Nichts berechnen (keine Depotstände, Summen) und nichts aus dem Internet holen. Nennt eine Quelle einen Bestand
  oder Saldo, wird er mit Datum übernommen.
- Keine einzelnen Kontobuchungen oder Rechnungspositionen; bei Kontoauszügen nur Stammdaten und datierten Saldo.
- Unsicherheit sichtbar machen (Zustand Interpretation, Hypothese oder Offene Frage), nicht raten.
- Eine Quelle ohne wiki-relevante Aussagen ist kein Fehler: dann nichts schreiben.

## 11. Lint

Der nächtliche Lint (PROJ-130) repariert nichts still inhaltlich: Er meldet Widersprüche, leere und verwaiste
Seiten, Dubletten und kaputte Links.

## 12. Änderungen an dieser Datei

Nur der Mensch ändert diese Datei. Änderungen gelten ab dem nächsten Ingest; bestehende Seiten werden dadurch nicht
automatisch neu aufgebaut (dafür: Neuaufbau ab `wiki`).
