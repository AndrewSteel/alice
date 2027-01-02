# PROJ-188: „Liste“, „fällig“ und ähnliche Wörter nicht mehr fälschlich als Listen-Auftrag verstehen

**Erstellt:** 2027-01-02
**Phase:** 4.6

<!-- Der Status steht nur in features/INDEX.md. Diese Datei schreibt nur der Mensch (/write-spec, /refine). -->

## Ausgangslage
- Die Vorprüfung für Listen reagiert auf einzelne Wörter und zwingt das Modell dann in die Listen-Werkzeuge. „Liste mir alle Kontobuchungen …“ wurde mit offenen Aufgaben beantwortet (Live-Test 2026-12-30).
- Betroffen sind jedes Wort auf „…liste“, das Verb „Liste“/„list“ und Wörter wie „fällig“, „Frist“, „spätestens“, „erledigt“, „due“, „deadline“, „shopping“ (geprüft 2027-01-02).

## Abhängigkeiten
- Benötigt: PROJ-106 (Aufgaben & Listen) — Listen, Einträge und Listen-Werkzeuge
- Benötigt: PROJ-151 (Antwortqualität des Chats) — Suchpflicht und Archivwörter
- Benötigt: PROJ-190 (Bildanfragen) — Erkennung klarer Bildanfragen
- Benötigt: PROJ-121 (Rollenmodell Haushalt) — Archivzugriff nur `admin`/`haushalt`
- Grundlage für: PROJ-191 (Skills für Alice)

## Begriffe
- **Archivwort:** die vorhandene Wortliste aus PROJ-151 (Rechnung, Vertrag, Mail, Archiv …).
- **Listenbegriff:** Einkaufsliste, Einkaufszettel, Aufgabe, Aufgabenliste, To-do, „meine Liste(n)“, „auf der/die Liste“, shopping list, task, „my list(s)“.
- **Eigene Liste:** eine für den Nutzer sichtbare Liste, private und gemeinsame. Namen werden so verglichen wie im Listen-Dienst.
- **Schwacher Auslöser:** fällig, Frist, spätestens, erledigt, due, overdue, deadline, shopping.
- **Auftrag:** eintragen, abhaken, ändern, löschen, anlegen. Alles andere ist eine **Frage**.

Die erste passende Zeile gilt:

| # | Bedingung | Ziel |
|---|---|---|
| 1 | Antwort auf eine offene Listen-Rückfrage | Listen, wie bisher |
| 2 | „Liste“/„list“ als Verb | Das Verb zählt nicht, der restliche Satz entscheidet nach den folgenden Zeilen |
| 3 | Auftrag mit einem bisherigen Auslöser | Listen, wie bisher |
| 4 | Frage, die Archiv, Dokument, Mail oder Wiki ausdrücklich als Ort nennt | Archiv-Suche |
| 5 | Frage mit Listenbegriff oder dem Namen einer eigenen Liste | Listen, wie bisher |
| 6 | Frage mit Archivwort | Archiv-Suche |
| 7 | Frage mit einem Wort auf „…liste“, zu dem es keine eigene Liste gibt | Archiv-Suche |
| 8 | Alles andere | wie bisher |

## User Stories
- Als Haushaltsmitglied möchte ich mir Rechnungen oder Buchungen auflisten lassen, ohne dass Alice mir meine Aufgaben vorliest, damit ich die gewünschten Daten bekomme.
- Als Haushaltsmitglied möchte ich nach Fristen und Fälligkeiten in Verträgen und Rechnungen fragen können, damit ich keine verpasse.
- Als Haushaltsmitglied möchte ich meine Einkaufsliste, Aufgaben und eigenen Listen wie gewohnt nutzen, damit sich im Alltag nichts verschlechtert.

## Außerhalb des Umfangs
- Skills für Alice (PROJ-191), Trefferkacheln (PROJ-184)
- Änderungen an Kalender-Erkennung, Tagesübersicht und Timern
- Neue Listen-Funktionen, neue Archivwörter, Änderungen an Suchdienst und WebApp
- Archivfunde als Aufgabe übernehmen

## Akzeptanzkriterien

### Erkennung
- [ ] AK-1: Angenommen ein Nutzer mit Archivzugriff, wenn er „Liste alle Rechnungen von 2025 auf“, „Liste mir alle Kontobuchungen vom Mai auf“ oder „List all invoices from 2025“ schreibt, dann erzwingt die erste Runde eine Archiv-Suche und bietet keine Listen-Werkzeuge an.
- [ ] AK-2: Angenommen „Liste meine Aufgaben auf“ oder „List my tasks“, wenn die Anfrage verarbeitet wird, dann erzwingt die erste Runde ein Listen-Werkzeug.
- [ ] AK-3: Angenommen „Liste alle Bilder aus Shanghai auf“, wenn die Anfrage verarbeitet wird, dann gilt sie als klare Bildanfrage nach PROJ-190.
- [ ] AK-4: Angenommen „Wann ist die Stromrechnung fällig?“, „Welche Frist steht im Mietvertrag?“ oder „When is the invoice due?“, wenn die Anfrage verarbeitet wird, dann erzwingt die erste Runde eine Archiv-Suche.
- [ ] AK-5: Angenommen es gibt keine eigene Liste „Preisliste“, wenn der Nutzer „Zeig mir die Preisliste vom Lieferanten“ schreibt, dann erzwingt die erste Runde eine Archiv-Suche.
- [ ] AK-6: Angenommen es gibt eine eigene Liste „Preisliste“, wenn der Nutzer „Was steht auf der Preisliste?“ schreibt, dann erzwingt die erste Runde ein Listen-Werkzeug. Bei „Gibt es eine Preisliste im Archiv?“ erzwingt sie eine Archiv-Suche.
- [ ] AK-7: Angenommen eine private Liste eines anderen Nutzers heißt „Preisliste“, wenn der Nutzer nach der Preisliste fragt, dann wird sie wie nicht vorhanden behandelt, und die Antwort verrät nichts über sie.
- [ ] AK-8: Angenommen eine Liste mit mindestens 25 Listen-Sätzen, 25 Archiv-Sätzen und 10 anderen Sätzen, deutsch und englisch, darunter alle Beispiele dieser Spec, wenn die Erkennung läuft, dann ordnet sie alle richtig ein, ohne LLM-Lauf.

### Listen funktionieren wie bisher
- [ ] AK-9: Angenommen „Setz Rechnung bezahlen auf die Aufgabenliste“, „Hak Versicherung kündigen ab“ oder „Rechnung bezahlen, spätestens Freitag“, wenn der Auftrag verarbeitet wird, dann erzwingt die erste Runde ein Listen-Werkzeug.
- [ ] AK-10: Angenommen „Was steht auf der Einkaufsliste?“, „Welche Listen habe ich?“, „Was ist diese Woche fällig?“, „Ist die Aufgabe Rechnung bezahlen erledigt?“ oder „Steht die Steuererklärung auf meiner Liste?“, wenn die Anfrage verarbeitet wird, dann erzwingt die erste Runde ein Listen-Werkzeug.
- [ ] AK-11: Angenommen es gibt keine Campingliste, wenn der Nutzer „Setz Zelt auf die Campingliste“ sagt, dann fragt Alice wie bisher, ob sie angelegt werden soll.

### Aufgaben nach leerem Archiv
- [ ] AK-12: Angenommen eine Frage mit Archivwort und schwachem Auslöser („Wann ist die Steuererklärung fällig?“), wenn alle Archiv-Suchen ohne Treffer bleiben, dann erzwingt das System genau eine Abfrage der Aufgaben, bevor die Antwort entsteht.
- [ ] AK-13: Angenommen diese Abfrage findet eine passende Aufgabe, wenn die Antwort entsteht, dann ist das LLM angewiesen, in der Sprache des Nutzers zu sagen, dass die Angabe aus den Aufgaben stammt.
- [ ] AK-14: Angenommen auch die Aufgaben enthalten nichts Passendes, wenn die Antwort entsteht, dann ist das LLM angewiesen zu sagen, dass weder im Archiv noch in den Aufgaben etwas gefunden wurde.
- [ ] AK-15: Angenommen die Archiv-Suche liefert Treffer, wenn die nächste Runde beginnt, dann wird keine Abfrage der Aufgaben erzwungen, die Listen-Werkzeuge stehen aber zur Wahl.

### Rechte, Sprache, Regression
- [ ] AK-16: Angenommen ein Gast oder nicht erkannter Sprecher, wenn er eine Archivfrage mit Auslöser stellt, dann wird keine Suche erzwungen und der Archivzugriff abgelehnt wie bisher. Der nicht erkannte Sprecher darf weiterhin nur auf die Einkaufsliste schreiben.
- [ ] AK-17: Angenommen eine Anfrage per Sprache, wenn sie verarbeitet wird, dann gelten dieselben Regeln wie in der WebApp.
- [ ] AK-18: Angenommen die bestehenden Tests, wenn die Änderung gebaut ist, dann sind alle grün.

### Live-Tests nach Deploy
- [ ] AK-19 (Live-Test nach Deploy): Angenommen der Chat in der WebApp, wenn der Nutzer „Liste mir alle Kontobuchungen vom letzten Monat auf“ schreibt, dann zeigt die Antwort Buchungen und keine Aufgaben.
- [ ] AK-20 (Live-Test nach Deploy): Angenommen der Chat in der WebApp, wenn der Nutzer „Wann ist die letzte Stromrechnung fällig?“ fragt, dann stammt die Antwort aus dem Archiv.
- [ ] AK-21 (Live-Test nach Deploy): Angenommen WebApp und Sprache, wenn der Nutzer „Setz Milch auf die Einkaufsliste“ und danach „Was steht auf der Einkaufsliste?“ sagt, dann funktioniert beides wie bisher.

## Edge Cases
- EC-1: Listen-Dienst nicht erreichbar → Fragen mit einem Wort auf „…liste“ ohne Listenbegriff gehen an die Archiv-Suche. Bleibt sie leer, sagt Alice zusätzlich, dass die Listen gerade nicht erreichbar sind.
- EC-2: Archiv-Suche liefert einen Fehler → keine erzwungene Abfrage der Aufgaben, Alice nennt die Suche als nicht verfügbar.
- EC-3: Nutzer ohne Zugriff auf Listen → keine Abfrage der Aufgaben nach leerem Archiv.
- EC-4: „Welche Aufgaben hat der Vermieter laut Vertrag?“ → geht an die Listen, der Listenbegriff gewinnt (bekannte Grenze).
- EC-5: „Liste alle Lampen im Wohnzimmer auf“ → das Verb zählt nicht, die Anfrage läuft wie ohne „Liste“.
- EC-6: Satz enthält Auftrag und Archivfrage → der Auftrag gewinnt.

## Technische Anforderungen
- Kein neuer Container, kein zusätzlicher LLM-Lauf für die Erkennung.
- Der HA-Schnellweg wird für Sätze ohne Listen-Auslöser nicht langsamer.

## Offene Fragen
- Keine

## Product Decisions
- Alle Auslöser statt nur „Liste“: Es ist dieselbe Ursache, sonst bliebe „Wann ist die Rechnung fällig?“ falsch (2027-01-02)
- Abgleich mit den vorhandenen Listen statt fester Wortliste: Eine Wortliste bliebe lückenhaft (2027-01-02)
- Eigene Liste vor Archiv bei gleichem Namen: Wer das Dokument meint, kann „im Archiv“ dazusagen (2027-01-02)
- Aufträge gehen immer an die Listen: Aufgaben heißen oft „Rechnung bezahlen“ (2027-01-02)
- Nach leerem Archiv in den Aufgaben nachsehen: „fällig“ kann auch eine eingetragene Aufgabe meinen (2027-01-02)
- Auch ein nur entfernt passender Archivtreffer zählt als Treffer: Dann entscheidet das Modell, ob es in den Aufgaben nachsieht (2027-01-02)
