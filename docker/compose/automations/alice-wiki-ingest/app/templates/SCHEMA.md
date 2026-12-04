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
| `organization` | Firma, Behörde, Verein, Praxis als Absender, Empfänger, Vertragspartner, Bank | Stammdaten (Name, Rolle für den Haushalt, Adresse), Verknüpfungen (Verträge, Konten), Chronik |
| `person` | Haushaltsmitglied oder Person als Partei (Absender, Vertragspartner, Ansprechpartner mit Rolle) | Stammdaten (Rolle/Beziehung), Verknüpfungen, Chronik |
| `contract` | laufendes Vertragsverhältnis (Versicherung, Strom, Gas, Mobilfunk, Internet, Miete, Abo, Wartung) oder Kauf-/Werkvertrag über eine größere Anschaffung (z. B. Wärmepumpe, Auto) | Stammdaten (Vertragspartner, Vertrags-/Kundennummer, Beginn, Laufzeit, Kündigungsfrist), Kosten, Änderungen über die Zeit, Chronik (Rechnungen, Zahlungen) |
| `account` | Bankkonto oder Depot | Stammdaten (Bank, Art, Zweck, Inhaber, Kennung gekürzt), bei Depots: Wertpapiere (Links) |
| `security` | Wertpapier, identifiziert über ISIN (ersatzweise WKN, sonst Name) | Stammdaten (Name, ISIN/WKN, Art), Depots (Links), Chronik (Käufe, Verkäufe, Ausschüttungen, Vorabpauschalen, Kapitalmaßnahmen, datierte Bestände), Analysen und Einschätzungen |
| `place` | Ort mit Bezug zum Haushalt (Wohnadresse, Ferienwohnung, Grundstück) | Stammdaten (Adresse, Bezug), Verknüpfungen |
| `topic` | übergreifendes Thema mit mehreren Quellen (z. B. „Steuer 2025“, „Hausbau“) | Kurzfassung, Wissensstand, Zusammenhänge, Quellenlage, Widersprüche und Unsicherheiten, Entwicklung, Verwandte Seiten |

Index-Seiten (je Typ eine Übersicht plus Startseite) legt der Dienst selbst an.

Ergänzende Regeln je Typ:

- **Personen:** Jedes Haushaltsmitglied bekommt eine Seite, sobald es in einer Quelle als Partei vorkommt (Kunde,
  Empfänger, Absender, Reisender, Vertragsunterzeichner) — insbesondere jede Kundin bzw. jeder Kunde und jede
  Inhaberin bzw. jeder Inhaber eines Vertrags oder Kontos; Vertrags- und Kontoseite verlinken die Person. Eine Person, die unter mehreren Namen vorkommt (z. B.
  Geburts- und Ehename), hat genau eine Seite; die weiteren Namen stehen als Aliase, der Namenswechsel als Aussage
  mit Datum. Die Chronik einer Person enthält nur Ereignisse, die ihre Rolle im Haushalt betreffen (Namensänderung,
  Umzug, Vertragsabschlüsse mit Link auf den Vertrag) — keine Einzelkäufe, Hotelaufenthalte oder Abo-Kündigungen;
  diese gehören auf die Seite der Organisation bzw. des Vertrags.
- **Organisationen:** Jede Firma, Behörde, Praxis oder jeder Verein, die bzw. der dem Haushalt eine Rechnung,
  Quittung, Buchungs- oder Auftragsbestätigung ausstellt oder mit ihm einen Vertrag schließt, bekommt eine Seite —
  auch beim ersten und einzigen Kauf. Ein Verein, in dem ein Haushaltsmitglied aktiv ist (z. B. Chor, Sportverein),
  bekommt eine Seite, sobald er in einer Quelle mit Bezug zum Haushalt vorkommt (auch als Rechnungsempfänger,
  Auftraggeber oder Lieferadresse).
- **Verträge:** Einmalige Käufe, Tickets, Hotelbuchungen, Mietwagen und einzelne Rechnungen ohne laufendes
  Vertragsverhältnis sind **nie** Verträge — auch wenn das Dokument selbst „Vertrag“ heißt (z. B.
  Mietwagenvertrag, Kaufvertrag über einen Alltagsgegenstand). Sie stehen als ein Ereignis in der Chronik der
  Organisation (Datum, Gegenstand in wenigen Worten, Betrag, Kundin/Kunde) und, falls vorhanden, des Themas.
  Ausnahme bleibt der Kauf- oder Werkvertrag über eine größere Anschaffung (siehe Tabelle). Umgekehrt ist jedes
  laufende Vertragsverhältnis **immer** eine eigene Vertragsseite, verlinkt mit der Organisation: Strom, Gas,
  Wasser, Internet, Festnetz, Mobilfunk, Versicherung, Miete, Abo, Wartung, Zusatzdienste zu einem Vertrag (z. B.
  ein Energiemanager zum Stromvertrag) — auch wenn die Quelle nur eine Rechnung oder Bestätigung ist. Wiederkehrende
  Rechnungen eines Vertrags stehen in dessen Chronik (Datum, Zeitraum, Betrag), nicht in den Stammdaten; gibt es
  die Vertragsseite noch nicht, wird sie aus der Rechnung angelegt (Vertragspartner, Kunden-/Vertragsnummer,
  Tarif, soweit die Rechnung sie nennt).
- **Themen:** Ein Thema darf schon mit der ersten Quelle angelegt werden, wenn erkennbar ist, dass weitere Quellen
  dazu gehören werden. Das gilt immer für:
  - **Reisen:** Titel `Reise {Ziel} {Monat Jahr}` (z. B. „Reise USA Februar 2025“). Flug, Hotel, Mietwagen,
    Visum, Versicherung und Buchungsbestätigungen derselben Reise verlinken dasselbe Thema; Zuordnung über
    Reiseziel und überlappenden Zeitraum. Gibt es schon ein passendes Reise-Thema, wird es erweitert.
  - **Vereine und Aktivitäten:** Titel nach der Aktivität (z. B. „Chor Vokal Ensemble Isernhagen“), verlinkt mit der
    Organisationsseite des Vereins; Ausgaben, Auftritte, Mitgliedsbeiträge und Aufträge für den Verein stehen in
    der Chronik.
  - **Größere Vorhaben:** z. B. Hausbau, Renovierung, Autokauf, Steuerjahr.
- **Konten und Depots:** Eine Seite je Konto bzw. Depot. Depotauszüge und Kostenaufstellungen ergänzen die
  Depotseite (datierter Bestand, verlinkte Wertpapiere). Jedes Wertpapier, das laut Quelle im Depot liegt, wird von
  der Depotseite verlinkt, und die Wertpapierseite verlinkt das Depot.
- **Orte:** Die Wohnadresse des Haushalts bekommt eine Seite, sobald sie in einer Quelle als Wohn-, Liefer- oder
  Verbrauchsadresse vorkommt. Varianten derselben Adresse (z. B. Hausnummer mit und ohne Zusatz) stehen auf einer
  Seite; gehört ein Zusatz erkennbar zu einer eigenen Einheit, wird das als Aussage festgehalten.

## 2a. Kennungen

Kennungen identifizieren eine Entität eindeutig, auch wenn sich ihr Name ändert: ISIN und WKN (Wertpapier), IBAN,
Konto- und Depotnummer (Konto/Depot), Kunden- und Vertragsnummer (Vertrag). Gleiche Kennung bedeutet gleiche Seite —
auch bei Umbenennung (z. B. Fondsname wechselt von Lyxor zu Amundi) oder anderer Schreibweise (IBAN mit oder ohne
Leerzeichen). Eine neue Seite für eine Kennung, die schon eine Seite hat, ist ein Fehler. Der frühere Name wird zum
Alias, die Umbenennung zur datierten Aussage.

## 3. Neue Seiten oder bestehende erweitern

Vor dem Anlegen prüfen, ob die Entität schon eine Seite hat — auch unter einem Alias oder einer anderen
Schreibweise. Bestehende Seiten bevorzugt erweitern. Nur bei eigenständigem Informationswert eine neue Seite
anlegen; die Regeln für Organisationen und Themen in Abschnitt 2 gelten immer als eigenständiger Informationswert. Zwei Organisationen mit fast gleichem Namen anhand weiterer Merkmale (Adresse, Kundennummer) unterscheiden.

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

**Veraltet gilt nur für Zustände**, die von einem neueren Wert abgelöst werden: Konditionen, Preise, Laufzeiten,
Adressen, Ansprechpartner, Bestände und Salden (ein Bestand per 31.03.2024 wird durch den Bestand per 30.06.2026
abgelöst). **Ereignisse veralten nie:** eine Rechnung, Zahlung, ein Kauf, Verkauf, eine Ausschüttung oder eine Mail
bleibt ein Fakt mit Datum in der Chronik, auch wenn später eine weitere Rechnung kommt.

## 8. Konfliktprioritäten

Die Quelle geht vor Modellwissen: Modellwissen ersetzt nie eine Quelle und wird nicht als Beleg verwendet. Das gilt
auch für Aliase, die Art eines Wertpapiers (Aktien-, Anleihen-, Geldmarkt-ETF …) und Beschreibungen von Firmen:
Nur was in der Quelle steht, wird übernommen; Ergänzungen aus eigenem Wissen unterbleiben. Bei
Konflikt zwischen Quellen gilt die neuere für „aktuell“, die ältere bleibt als Veraltet sichtbar. Hand-korrigierte
Quellen gelten so, wie sie dastehen.

## 9. Sprache und Namen

Alle Seiteninhalte stehen in der vom Dienst genannten Wiki-Sprache (Standard Deutsch), auch wenn die Quelle
Englisch, Chinesisch oder anders geschrieben ist. Eigennamen, Vertragsbezeichnungen und Wertpapiernamen bleiben im
Original. Seitentitel stehen **immer** in lateinischer Schrift: offizieller lateinischer Name, sonst Pinyin bzw.
übliche Umschrift (z. B. Titel „Xiao Xiao Bao Mama“, Alias „小小包麻麻“) — nie in chinesischer oder anderer
nicht-lateinischer Schrift. Der Name in Originalschrift und weitere Schreibweisen stehen als Aliase. Zitate in Originalschrift sind erlaubt,
mit Übersetzung daneben.

## 10. Schreibregeln

- Kurze, einzelne, überprüfbare Aussagen; Zahlen und Daten genau wie in der Quelle. Ein Vorgang ist eine Aussage
  (ein Verkauf mit Datum, Stück, Kurs, Kosten und Endbetrag in einem Punkt, nicht auf vier verteilt).
- Rollen genau benennen: **Vertragspartner** ist die Gegenseite des Haushalts (Firma, Vermieter); ein
  Haushaltsmitglied ist **Kunde/Kundin**, **Inhaber/in** oder **Versicherungsnehmer/in**.
- Fachbegriffe richtig verwenden: eine Vorabpauschale wird nicht ausgezahlt (sie ist ein steuerlicher Wert);
  Ausschüttung, Thesaurierung, Vorabpauschale und Dividende nicht verwechseln.
- **Persönliche Daten sparsam:** IBAN, Konto-, Depot- und Kartennummern nur gekürzt (letzte 4 Stellen, z. B.
  „IBAN endet auf 9146“). Nicht ins Wiki gehören private E-Mail-Adressen und Telefonnummern von
  Haushaltsmitgliedern, Mandatsreferenzen, Buchungskonten, Verrechnungsnummern, Order-, Bestätigungs- und
  Referenznummern. Kunden- und Vertragsnummern sind erlaubt. Kontaktdaten von Organisationen (Adresse, Service-
  Telefon) sind erlaubt.
- Bestehendes Wissen erhalten, auch wenn die neue Quelle es nicht erwähnt.
- Nichts berechnen (keine Depotstände, Summen) und nichts aus dem Internet holen. Nennt eine Quelle einen Bestand
  oder Saldo, wird er mit Datum übernommen.
- Keine einzelnen Kontobuchungen oder Rechnungspositionen; bei Kontoauszügen nur Stammdaten und datierten Saldo.
- Unsicherheit sichtbar machen (Zustand Interpretation, Hypothese oder Offene Frage), nicht raten.
- Eine Quelle ohne wiki-relevante Aussagen ist kein Fehler: dann nichts schreiben. Eine Rechnung, Quittung,
  Buchungs- oder Auftragsbestätigung an ein Haushaltsmitglied ist jedoch immer wiki-relevant: mindestens ein
  Chronik-Eintrag auf der Seite der ausstellenden Organisation (siehe Abschnitt 2, Organisationen). Ausgenommen
  sind nur Werbung und reine Versandbenachrichtigungen ohne Betrag.

## 11. Lint

Der nächtliche Lint (PROJ-130) repariert nichts still inhaltlich: Er meldet Widersprüche, leere und verwaiste
Seiten, Dubletten und kaputte Links.

## 12. Änderungen an dieser Datei

Nur der Mensch ändert diese Datei. Änderungen gelten ab dem nächsten Ingest; bestehende Seiten werden dadurch nicht
automatisch neu aufgebaut (dafür: Neuaufbau ab `wiki`).
