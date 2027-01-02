# PROJ-190: Bildanfragen gehen direkt an die Bildsuche

**Erstellt:** 2027-01-02
**Phase:** 4.6

<!-- Der Status steht nur in features/INDEX.md. Diese Datei schreibt nur der Mensch (/write-spec, /refine). -->

## Ausgangslage
- Die Suchpflicht (PROJ-151) bietet in der ersten Runde nur Mails, Dokumente und Wiki an, die Bildsuche fehlt. „Zeige mir 3 Bilder aus Shanghai“ läuft deshalb erst durch andere Bestände (beobachtet 2026-12-31).
- Bildtreffer zählen nicht als „gefunden“.
- Manche Bildanfragen gelten fälschlich als „keine eigenen Daten“ („Fotos vom Leuchtturm“ wegen „leuchte“).

## Abhängigkeiten
- Benötigt: PROJ-128 (Such-Tools als Service) — Bildsuche mit Ort, Suchtext und Zeitraum
- Benötigt: PROJ-151 (Antwortqualität des Chats) — Suchpflicht und Erkennung eigener Daten
- Benötigt: PROJ-121 (Rollenmodell Haushalt) — Archivzugriff nur `admin`/`haushalt`
- Benötigt: PROJ-185 (Akzente bei allen Archiv-Suchen) — Schreibweisen im Ortsfilter
- Grundlage für: PROJ-184 (Trefferkacheln), PROJ-191 (Skills für Alice)

## Begriffe
- **Bildwort:** Bild, Foto, Aufnahme, Schnappschuss, photo, picture, image, auch in Mehrzahl und als Wortende („Urlaubsfotos“). **Nicht:** Bildschirm, Bilderrahmen, Bildung, Fotovoltaik, Fotograf.
- **Archivwort:** die vorhandene Wortliste aus PROJ-151 (Rechnung, Mail, Vertrag, Dokument, Kosten …).
- **Ort / Suchtext:** Der Ort filtert streng nach Stadt, Stadtteil und Land aus den GPS-Daten. Der Suchtext durchsucht Bildbeschreibung, Titel und Text im Bild, auch nach Bedeutung.

| Art der Anfrage | Bedingung | Erste Runde |
|---|---|---|
| **Klare Bildanfrage** | Bildwort, kein Archivwort | nur Bildsuche, Pflicht |
| **Gemischte Anfrage** | Bildwort und Archivwort | alle Suchen einschließlich Bildsuche, Pflicht |
| **Folgefrage** | kein Bildwort, höchstens 8 Wörter, kein anderes Thema (kein Archivwort, nichts zu Smart Home, Kalender, Listen, Timer, kein reiner Dank oder Gruß), direkt nach einer klaren Bildanfrage oder einer Folgefrage in derselben Unterhaltung | alle Suchen einschließlich Bildsuche, Pflicht |
| **Alles andere** | – | wie bisher |

## User Stories
- Als Haushaltsmitglied möchte ich, dass Alice bei Fragen nach Fotos sofort in den Bildern sucht, damit die Antwort schnell kommt und keine fremden Treffer erscheinen.
- Als Haushaltsmitglied möchte ich nach einer Bildanfrage kurz weiterfragen können („Und aus Peking?“), damit ich „Bilder“ nicht wiederholen muss.
- Als Haushaltsmitglied möchte ich eine klare Auskunft, wenn es keine passenden Bilder gibt oder die Treffer nur inhaltlich passen, damit ich sie richtig einordnen kann.

## Außerhalb des Umfangs
- Auswahl und Zeitpunkt der Trefferkacheln (PROJ-184)
- Insel und Region im Ortsfilter (PROJ-186)
- Skills für Alice (PROJ-191)
- Erkennung von Listen-Aufträgen (PROJ-188)
- Blättern: „Mehr davon“ zeigt mehr Treffer über eine höhere Anzahl, schließt schon gezeigte aber nicht aus
- Bildfragen ohne Bildwort außerhalb von Folgefragen („Zeig mir Sonnenuntergänge“)
- Änderungen am Suchdienst, an Bildbeschreibungen und an der Darstellung in der WebApp

## Akzeptanzkriterien

### Erkennung
- [ ] AK-1: Angenommen ein Nutzer mit Archivzugriff, wenn er „Zeige mir 3 Bilder aus Shanghai“ schreibt, dann bietet die erste Runde dem LLM nur die Bildsuche an und erzwingt ihren Aufruf.
- [ ] AK-2: Angenommen eine gemischte Anfrage („Gibt es eine Mail mit Fotos vom Zaun?“), wenn sie verarbeitet wird, dann erzwingt die erste Runde eine Suche und bietet Mails, Dokumente, Wiki und Bilder an.
- [ ] AK-3: Angenommen „Fotos vom Leuchtturm“, „Bilder vom letzten Termin“ oder „Fotos von der alten Heizung“, wenn sie verarbeitet werden, dann gelten sie als klare Bildanfragen.
- [ ] AK-4: Angenommen Wörter wie „Bildschirm“, „Bilderrahmen“, „Bildung“, „Fotovoltaik“ oder „Fotograf“ ohne Bildwort, wenn die Anfrage verarbeitet wird, dann ist das Verhalten wie vor PROJ-190.
- [ ] AK-5: Angenommen ein Geräte-, Kalender-, Listen- oder Timer-Auftrag mit Bildwort („Setz Fotos ausdrucken auf die Einkaufsliste“, „Schalte das Licht über dem Bild aus“), wenn er verarbeitet wird, dann wird keine Bildsuche erzwungen und der Auftrag läuft wie bisher.
- [ ] AK-6: Angenommen eine Liste mit mindestens 20 klaren Bildanfragen, 10 gemischten und 20 anderen Sätzen, deutsch und englisch, darunter alle Beispiele dieser Spec, wenn die Erkennung läuft, dann ordnet sie alle richtig ein, ohne LLM-Lauf und in höchstens 300 ms je Satz.

### Folgefragen
- [ ] AK-7: Angenommen die vorherige Anfrage war eine klare Bildanfrage, wenn der Nutzer „Und aus Peking?“ oder „Mehr davon“ schreibt, dann erzwingt die erste Runde eine Suche und bietet auch die Bildsuche an. Das gilt auch für die zweite und dritte Folgefrage.
- [ ] AK-8: Angenommen eine vorherige Bildanfrage, wenn der Nutzer „Und die Rechnung vom Hotel?“, „Danke“ oder „Mach das Licht an“ schreibt, dann ist das Verhalten wie vor PROJ-190.
- [ ] AK-9: Angenommen zwischen Bildanfrage und kurzer Nachfrage liegt eine Anfrage zu einem anderen Thema oder eine neue Unterhaltung, wenn die Nachfrage kommt, dann gilt sie nicht als Folgefrage.

### Treffer
- [ ] AK-10: Angenommen eine klare Bildanfrage oder eine Folgefrage, wenn die Bildsuche Treffer liefert, dann wird keine weitere Suche erzwungen.
- [ ] AK-11: Angenommen eine gemischte Anfrage, wenn nur die Bildsuche Treffer liefert, dann werden Mails, Dokumente und Wiki trotzdem durchsucht wie in PROJ-151 AK-6.
- [ ] AK-12: Angenommen „Wie viele Bilder haben wir aus Shanghai?“, wenn die Bildsuche eine Gesamtzahl liefert, dann erhält das LLM diese Zahl, und keine weitere Suche wird erzwungen.

### Kein Treffer
- [ ] AK-13: Angenommen eine Bildsuche mit Ort ohne Treffer, wenn das Ergebnis vorliegt, dann sucht das System ohne weitere LLM-Runde genau einmal erneut: Der Ort wird Teil des Suchtexts, ein vorhandener Suchtext, Zeitraum, Sortierung und Anzahl bleiben erhalten.
- [ ] AK-14: Angenommen der zweite Versuch liefert Treffer, wenn das Ergebnis an das LLM geht, dann ist es als „nach Bildbeschreibung gefunden, nicht nach Aufnahmeort“ gekennzeichnet, und das LLM ist angewiesen, das in der Sprache des Nutzers zu sagen.
- [ ] AK-15: Angenommen auch der zweite Versuch ist leer oder die Suche hatte keinen Ort, wenn die Antwort entsteht, dann wird bei einer klaren Bildanfrage und bei einer Folgefrage, in der das LLM die Bildsuche gewählt hat, keine andere Suche erzwungen, und das LLM ist angewiesen zu sagen, dass es keine passenden Bilder gibt und wonach gesucht wurde.
- [ ] AK-16: Angenommen die Bildsuche liefert einen Fehler, wenn die Antwort entsteht, dann gibt es keinen zweiten Versuch und keine erzwungene andere Suche, und das LLM ist angewiesen, die Suche als nicht verfügbar zu nennen statt „nichts gefunden“.

### Keine Regression
- [ ] AK-17: Angenommen ein Gast oder nicht erkannter Sprecher, wenn er nach Bildern fragt, dann wird nichts erzwungen und der Zugriff abgelehnt wie bisher.
- [ ] AK-18: Angenommen eine Bildanfrage per Sprache, wenn sie verarbeitet wird, dann gelten dieselben Regeln; die Form der gesprochenen Antwort bleibt unverändert.
- [ ] AK-19: Angenommen die bestehenden Tests, wenn die Änderung gebaut ist, dann sind alle grün; SSE-Format und Tool-Namen sind unverändert.

### Live-Tests nach Deploy
- [ ] AK-20 (Live-Test nach Deploy): Angenommen der Chat in der WebApp, wenn der Nutzer „Zeige mir 3 Bilder aus Shanghai“ und danach „Und aus Peking?“ schreibt, dann zeigen beide Antworten als einzigen Suchschritt die Bildsuche und die passenden Bilder.
- [ ] AK-21 (Live-Test nach Deploy): Angenommen der Chat in der WebApp, wenn der Nutzer „Zeige mir Bilder vom Eiffelturm“ schreibt, dann erscheinen passende Bilder oder die klare Auskunft, dass es keine gibt. Kamen die Bilder aus dem zweiten Versuch, sagt Alice das.
- [ ] AK-22 (Live-Test nach Deploy): Angenommen der Chat in der WebApp, wenn der Nutzer „Was hat die letzte Stromrechnung gekostet?“ fragt, dann wird die Frage beantwortet wie bisher, ohne Bildsuche.

## Edge Cases
- EC-1: Das LLM ruft trotz Pflicht kein Werkzeug auf → eine freie Ersatzrunde wie in PROJ-165.
- EC-2: „Zeige mir alle Bilder aus Tokio“ → erst die normale Anzahl, dann die Rückfrage, ob wirklich alle gezeigt werden sollen.
- EC-3: Ort und Motiv zusammen („Strand auf Gran Canaria“), Ort ohne Treffer → zweiter Versuch mit „Strand Gran Canaria“.
- EC-4: Sitzungsverlauf nicht lesbar → die Nachricht wird ohne Folgefragen-Regel beurteilt.
- EC-5: Bildindex unvollständig → Hinweis wie bisher.
- EC-6: Auftrag, ein Bild zu erstellen („Male mir ein Bild“) → keine erzwungene Suche.

## Technische Anforderungen
- Kein neuer Container, kein zusätzlicher LLM-Lauf für die Erkennung.
- Der HA-Schnellweg wird nicht langsamer.

## Offene Fragen
- Keine

## Product Decisions
- Klare Bildanfrage nur ohne Archivwort, sonst wählt das Modell: Ein falsch erkanntes Bildwort soll nicht in eine Sackgasse führen (2027-01-02)
- Ohne Bildtreffer keine Suche in Mails, Dokumenten und Wiki: Wer Fotos will, dem helfen andere Bestände nicht (2027-01-02)
- Ein zweiter Versuch in den Bildbeschreibungen: Das Modell kann Sehenswürdigkeiten und Regionen als Ort setzen; der Hinweis verhindert falsche Ortsangaben (2027-01-02)
- Folgefragen bieten alle Suchen an, nicht nur Bilder: Eine kurze Nachfrage kann auch etwas anderes meinen (2027-01-02)
- Bei gemischten Anfragen beenden Bildtreffer die Suche nicht: Die Suche in Bildbeschreibungen findet fast immer etwas Ähnliches (2027-01-02)
- „Mehr davon“ ohne Blättern und Bildfragen ohne Bildwort unverändert: Echtes Blättern wäre ein eigenes Feature, und ohne Bildwort ist die Absicht nicht sicher erkennbar (2027-01-02)
