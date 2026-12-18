# PROJ-155: PDF-Passwörter

**Erstellt:** 2026-12-18
**Phase:** 4.6

<!-- Der Status steht nur in features/INDEX.md. Diese Datei schreibt nur der Mensch (/write-spec, /refine). -->

## Abhängigkeiten
- Benötigt: PROJ-117 (Text-Extraktion → Quell-Markdown) — Stufe Text-Extraktion, heute endgültiger Fehler „PDF ist passwortgeschützt“
- Benötigt: PROJ-126 (Vorschaubilder aus dem neuen ETL) — Stufe Vorschaubild, heute derselbe endgültige Fehler
- Benötigt: PROJ-115 (Quellen-Register) — Stufenzustände, Neuversuch, Ereignisse je Quelle
- Benötigt: PROJ-122 (ETL-Status-Ansicht) — Quellen-Detail mit Ereignissen und Fehlermeldungen
- Benötigt: PROJ-121 (Rollenmodell Haushalt) — Rollen und Rechte

## Ausgangslage
Rund 100 PDFs im Bestand sind mit einem Passwort zum Öffnen geschützt. Text-Extraktion und Vorschaubild brechen bei ihnen mit dem endgültigen Fehler „PDF ist passwortgeschützt“ ab. Die Dateien nutzen unterschiedliche Passwörter, aber meist teilen sich mehrere Dateien dasselbe Passwort (z. B. alle Kontoauszüge einer Bank).

## User Stories
- Als Admin möchte ich die Passwörter meiner geschützten PDFs einmal in den Einstellungen hinterlegen, damit Alice diese Dokumente wie alle anderen verarbeitet (Text, Vorschaubild, Suche, Chat, Wiki).
- Als Admin möchte ich jedem Passwort eine Bezeichnung geben und sehen, wie viele Dokumente damit entschlüsselt wurden, damit ich die Liste später noch verstehe und pflegen kann.
- Als Admin möchte ich nach dem Hinzufügen eines neuen Passworts nichts weiter tun müssen, damit alle passenden, bisher fehlgeschlagenen PDFs automatisch nachverarbeitet werden.
- Als Admin möchte ich in der ETL-Status-Ansicht sehen, mit welchem Passwort (Bezeichnung) ein PDF entschlüsselt wurde und bei welchen PDFs kein Passwort passt, damit ich weiß, ob ein neues Passwort im Spiel ist.

## Außerhalb des Umfangs
- Passwortgeschützte Office-Dateien (docx, xlsx, odt usw.): Fehler „Dokument ist passwortgeschützt“ bleibt unverändert; mögliches eigenes Feature später
- Zuordnung von Passwörtern zu Ordnern, Absendern oder Dokumenttypen: das System probiert immer alle Passwörter
- Erraten oder Knacken von Passwörtern (Wörterbuch, Brute Force)
- Verändern der Original-PDFs (Passwort entfernen, entschlüsselte Kopie neben das Original legen)
- Sonderbehandlung entschlüsselter Dokumente (eigene Rechte, Ausschluss aus Wiki/Chat/Suche)
- Entfernen bereits abgeleiteter Daten, wenn ein Passwort gelöscht wird
- Passwortliste per Chat oder Sprache pflegen
- PDFs, die nur Rechte-Einschränkungen haben (Drucken/Kopieren gesperrt), sich aber ohne Passwort öffnen lassen: werden schon heute verarbeitet, keine Änderung

## Funktionsbeschreibung

### Passwortliste (Einstellungen → Tab „DMS“)
- Eigener Abschnitt „PDF-Passwörter“ im vorhandenen Tab „DMS“, unter den überwachten Ordnern.
- Sichtbar und bedienbar mit demselben Recht wie die DMS-Ordnerverwaltung (`can_manage_dms_folders`, laut Rollenvorlage nur `admin`). Die Schnittstelle prüft dieses Recht ebenfalls, nicht nur das Frontend.
- Ein Eintrag besteht aus:
  - **Passwort** (Pflicht)
  - **Bezeichnung** (optional, Freitext)
  - **Anzahl entschlüsselter Dokumente** (vom System, nur lesbar): Anzahl der Quellen, die aktuell mit diesem Eintrag entschlüsselt wurden
- Liste: Passwort verdeckt (`••••••`), Augen-Knopf zeigt das Passwort dieses Eintrags im Klartext, bis es wieder verdeckt oder die Seite verlassen wird.
- Aktionen: hinzufügen, bearbeiten (Passwort und/oder Bezeichnung), löschen.
- Leere Liste: Hinweistext, wozu die Passwörter dienen.
- Alle Texte über die i18n-Schicht.

### Validierung
- Passwort darf nicht leer sein; höchstens 256 Zeichen.
- Das Passwort wird exakt so gespeichert wie eingegeben: Groß-/Kleinschreibung zählt, Leerzeichen am Anfang/Ende werden nicht entfernt.
- Ein Passwort, das schon gespeichert ist, wird abgelehnt: „Dieses Passwort ist schon gespeichert“, ergänzt um die Bezeichnung des vorhandenen Eintrags, falls vorhanden. Gilt auch beim Bearbeiten.
- Bezeichnung: optional, höchstens 100 Zeichen.

### Verarbeitung
- Stößt die Text-Extraktion oder das Vorschaubild auf ein PDF, das ein Passwort zum Öffnen braucht, probiert die Stufe die gespeicherten Passwörter durch.
- Passt eines: die Stufe läuft normal weiter wie bei einem ungeschützten PDF. Alle Folgestufen (Klassifizierung, strukturierte Daten, RAG, Wiki) laufen wie bei jedem anderen Dokument.
- Das System merkt sich je Quelle, welcher Eintrag gepasst hat. Spätere Läufe (andere Stufe, Neuaufbau) nehmen zuerst diesen Eintrag.
- Passt keins (oder ist die Liste leer): endgültiger Fehler mit genau der heutigen Meldung „PDF ist passwortgeschützt“.
- Das Original-PDF bleibt unverändert.

### Automatischer Neuversuch
- Nach dem Hinzufügen eines Passworts und nach dem Ändern des Passworts eines Eintrags setzt das System bei allen nicht gelöschten Quellen, deren Text-Extraktion oder Vorschaubild mit „PDF ist passwortgeschützt“ fehlgeschlagen ist, genau diese Stufen auf wartend (Versuchszähler 0).
- Je betroffener Quelle wird ein Ereignis protokolliert: „Neuversuch nach neuem PDF-Passwort“, mit dem Namen des Admins.
- Das Ändern nur der Bezeichnung löst keinen Neuversuch aus.

### Löschen
- Bestätigungsdialog. Wurden mit dem Eintrag Dokumente entschlüsselt, nennt er die Anzahl und den Hinweis: Texte und Vorschaubilder bleiben erhalten; bei einem Neuaufbau oder einer erneuten Extraktion schlagen diese Dokumente mit „PDF ist passwortgeschützt“ fehl, wenn kein anderes Passwort passt.
- Abgeleitete Daten (Quell-Markdown, Vorschaubild, DB, RAG, Wiki) bleiben unverändert.

### ETL-Status-Ansicht
- Nach erfolgreicher Entschlüsselung steht im Quellen-Detail ein Ereignis „Mit PDF-Passwort ‚<Bezeichnung>‘ entschlüsselt“, bei Einträgen ohne Bezeichnung „Mit gespeichertem PDF-Passwort entschlüsselt“. Ein Ereignis je Quelle und Entschlüsselungslauf der Text-Extraktion genügt.
- Bei der Fehlermeldung „PDF ist passwortgeschützt“ zeigt das Quellen-Detail einen Link „Passwort in den Einstellungen hinzufügen“ auf den Abschnitt im Tab „DMS“.

### Vertraulichkeit
- Passwörter werden verschlüsselt gespeichert (nicht im Klartext in der Datenbank), der Schlüssel kommt aus der Umgebung, nicht aus dem Code.
- Passwörter erscheinen nie in Logs, Fehlermeldungen, Ereignissen, Quell-Markdown, Frontmatter oder Antworten anderer Schnittstellen als der Passwortliste.
- Den Klartext liefert die Schnittstelle nur an Nutzer mit dem Recht aus der Passwortliste.

## Akzeptanzkriterien

### Passwortliste
- [ ] AK-1: Angenommen ein Nutzer mit Rolle `admin`, wenn er Einstellungen → „DMS“ öffnet, dann sieht er den Abschnitt „PDF-Passwörter“ unter den überwachten Ordnern.
- [ ] AK-2: Angenommen ein Nutzer mit Rolle `haushalt`, wenn er die Schnittstelle der Passwortliste direkt aufruft (lesen, anlegen, ändern, löschen, Klartext anzeigen), dann wird jeder Aufruf mit 403 abgelehnt und nichts geändert.
- [ ] AK-3: Angenommen ein Aufruf ohne gültige Anmeldung, wenn er die Schnittstelle der Passwortliste aufruft, dann antwortet sie mit 401.
- [ ] AK-4: Angenommen ein Admin, wenn er ein Passwort mit Bezeichnung speichert, dann erscheint der Eintrag in der Liste mit Bezeichnung, verdecktem Passwort und Anzahl 0.
- [ ] AK-5: Angenommen ein gespeicherter Eintrag, wenn die Liste geladen wird, dann enthält die Antwort der Listen-Schnittstelle das Passwort nicht im Klartext.
- [ ] AK-6: Angenommen ein gespeicherter Eintrag, wenn der Admin den Augen-Knopf drückt, dann wird genau dieses Passwort im Klartext angezeigt; nach erneutem Drücken oder Verlassen der Seite ist es wieder verdeckt.
- [ ] AK-7: Angenommen ein Admin, wenn er ein leeres Passwort oder eines mit mehr als 256 Zeichen speichern will, dann wird es mit verständlicher Meldung abgelehnt.
- [ ] AK-8: Angenommen das Passwort „Geheim1“ ist mit Bezeichnung „Bank“ gespeichert, wenn der Admin „Geheim1“ erneut anlegt oder einen anderen Eintrag auf „Geheim1“ ändert, dann wird abgelehnt mit „Dieses Passwort ist schon gespeichert“ und der Bezeichnung „Bank“.
- [ ] AK-9: Angenommen „Geheim1“ ist gespeichert, wenn der Admin „geheim1“ oder „ Geheim1“ (mit führendem Leerzeichen) speichert, dann wird es als eigenes Passwort angenommen und exakt so gespeichert.
- [ ] AK-10: Angenommen ein Eintrag, wenn der Admin Bezeichnung oder Passwort ändert, dann zeigt die Liste die neuen Werte.
- [ ] AK-11: Angenommen die Liste ist leer, wenn der Admin den Abschnitt öffnet, dann sieht er einen Hinweistext statt einer leeren Tabelle.
- [ ] AK-12: Angenommen ein Passwort ist gespeichert, wenn man die Datenbank direkt liest, dann steht das Passwort dort nicht im Klartext.

### Entschlüsseln
- [ ] AK-13: Angenommen ein PDF mit Öffnungspasswort „A“ und gespeicherte Passwörter „X“, „A“, „Y“, wenn die Text-Extraktion läuft, dann ist sie `done` und die Quell-Markdown enthält den Text aller Seiten.
- [ ] AK-14: Angenommen dasselbe PDF, wenn die Stufe Vorschaubild läuft, dann ist sie `done` und das Vorschaubild zeigt die erste Seite (Pixelprüfung wie in PROJ-126).
- [ ] AK-15: Angenommen ein PDF mit Öffnungspasswort und keins der gespeicherten Passwörter passt (oder die Liste ist leer), wenn Text-Extraktion und Vorschaubild laufen, dann enden beide `failed_permanent` mit genau „PDF ist passwortgeschützt“.
- [ ] AK-16: Angenommen ein PDF wurde mit Eintrag „A“ entschlüsselt, wenn die Liste geladen wird, dann zeigt Eintrag „A“ die Anzahl 1 und die anderen Einträge 0.
- [ ] AK-17: Angenommen ein PDF wurde entschlüsselt, wenn die Folgestufen laufen, dann werden sie ganz normal ausgelöst wie bei einem ungeschützten PDF (Prüfung: Stufe Klassifizierung wird `pending`).
- [ ] AK-18: Angenommen ein PDF wurde entschlüsselt, wenn man das Original prüft, dann ist es unverändert (gleicher Hash, weiterhin passwortgeschützt).
- [ ] AK-19: Angenommen ein PDF ohne Öffnungspasswort (auch eines mit reinen Rechte-Einschränkungen), wenn es verarbeitet wird, dann verhält sich alles wie vor diesem Feature und es wird kein Entschlüsselungs-Ereignis geschrieben.
- [ ] AK-20: Angenommen ein PDF wurde mit Eintrag „A“ entschlüsselt, wenn ein Neuaufbau (PROJ-120) die Quelle erneut verarbeitet, dann wird sie wieder entschlüsselt, solange „A“ oder ein anderes passendes Passwort gespeichert ist.

### Automatischer Neuversuch
- [ ] AK-21: Angenommen drei Quellen mit „PDF ist passwortgeschützt“ in Text-Extraktion und Vorschaubild, wenn der Admin ein neues Passwort speichert, dann stehen bei allen drei genau diese beiden Stufen auf `pending` mit Versuchszähler 0.
- [ ] AK-22: Angenommen die Situation aus AK-21, wenn der Neuversuch ausgelöst wird, dann hat jede der drei Quellen ein Ereignis „Neuversuch nach neuem PDF-Passwort“ mit dem Namen des Admins.
- [ ] AK-23: Angenommen ein Admin ändert das Passwort eines vorhandenen Eintrags, wenn er speichert, dann wird derselbe Neuversuch wie in AK-21 ausgelöst.
- [ ] AK-24: Angenommen ein Admin ändert nur die Bezeichnung, wenn er speichert, dann wird kein Neuversuch ausgelöst.
- [ ] AK-25: Angenommen Quellen mit anderen endgültigen Fehlern (z. B. „PDF ist beschädigt“, „Dokument ist passwortgeschützt“ bei Office) oder gelöschte Quellen, wenn ein Neuversuch ausgelöst wird, dann bleiben sie unverändert.
- [ ] AK-26: Angenommen das neue Passwort passt zu zwei der drei Quellen aus AK-21, wenn die Stufen gelaufen sind, dann sind diese beiden `done` und die dritte wieder `failed_permanent` mit „PDF ist passwortgeschützt“.

### Löschen
- [ ] AK-27: Angenommen ein Eintrag, mit dem 2 Dokumente entschlüsselt wurden, wenn der Admin löschen wählt, dann nennt der Bestätigungsdialog die Anzahl 2 und den Hinweis zu Neuaufbau/erneuter Extraktion.
- [ ] AK-28: Angenommen der Admin bestätigt das Löschen aus AK-27, dann ist der Eintrag weg, und Quell-Markdown, Vorschaubild und Stufenzustände der beiden Dokumente sind unverändert.
- [ ] AK-29: Angenommen der Eintrag aus AK-28 ist gelöscht und kein anderes Passwort passt, wenn eines der beiden Dokumente neu extrahiert wird, dann endet die Stufe mit „PDF ist passwortgeschützt“.

### ETL-Status-Ansicht
- [ ] AK-30: Angenommen ein PDF wurde mit Eintrag „Bank“ entschlüsselt, wenn der Admin das Quellen-Detail öffnet, dann steht dort das Ereignis „Mit PDF-Passwort ‚Bank‘ entschlüsselt“.
- [ ] AK-31: Angenommen ein PDF wurde mit einem Eintrag ohne Bezeichnung entschlüsselt, wenn der Admin das Quellen-Detail öffnet, dann steht dort „Mit gespeichertem PDF-Passwort entschlüsselt“.
- [ ] AK-32: Angenommen eine Quelle mit Fehler „PDF ist passwortgeschützt“, wenn der Admin das Quellen-Detail öffnet, dann sieht er den Link „Passwort in den Einstellungen hinzufügen“, und er führt zum Abschnitt „PDF-Passwörter“ im Tab „DMS“.

### Vertraulichkeit
- [ ] AK-33: Angenommen ein Testlauf mit Anlegen, Ändern, Löschen, erfolgreicher und fehlgeschlagener Entschlüsselung, wenn man alle Logs der beteiligten Dienste, alle Ereignisse und die erzeugte Quell-Markdown durchsucht, dann kommt keins der verwendeten Passwörter darin vor.
- [ ] AK-34: Alle neuen Texte im Frontend kommen aus der i18n-Schicht (keine fest eingebauten Texte).

### Live-Test nach Deploy
- [ ] AK-35: Live-Test nach Deploy: Admin legt die bekannten Passwörter an; danach sind die bisher ~100 PDFs mit „PDF ist passwortgeschützt“ bis auf die ohne passendes Passwort in Text-Extraktion und Vorschaubild `done`; Stichprobe: Vorschaubild und Suche nach einem Inhalt eines entschlüsselten PDFs im Chat.

## Edge Cases
- EC-1: Ein PDF passt zu keinem Passwort und es kommt später ein passendes hinzu → automatischer Neuversuch (AK-21).
- EC-2: Das gemerkte Passwort einer Quelle wurde inzwischen geändert oder gelöscht → die Stufe probiert die übrigen Passwörter; passt keins, Fehler „PDF ist passwortgeschützt“.
- EC-3: Ein PDF hat Benutzer- und Besitzerpasswort → das Öffnen mit einem der beiden genügt.
- EC-4: Ein Passwort enthält Umlaute oder Sonderzeichen → wird exakt so verwendet; PDFs mit solchen Passwörtern lassen sich öffnen (Testdatei mit Umlaut-Passwort).
- EC-5: Während Stufen laufen, ändert der Admin die Liste → laufende Stufen arbeiten mit dem Stand, den sie beim Start gelesen haben; der Neuversuch erfasst nur Quellen, die zu dem Zeitpunkt im Fehlerzustand sind. Kein Absturz, kein Datenverlust.
- EC-6: Zwei Admins legen gleichzeitig dasselbe Passwort an → genau einer gelingt, der andere bekommt „Dieses Passwort ist schon gespeichert“.
- EC-7: Viele Passwörter (z. B. 100) → das Durchprobieren verlängert eine Stufe je PDF um höchstens wenige Sekunden.
- EC-8: Der Schlüssel zum Entschlüsseln der gespeicherten Passwörter fehlt oder ist falsch → die Dienste behandeln das wie eine leere Liste mit klarer Warnung im Log (ohne Passwort), Fehler „PDF ist passwortgeschützt“ bleibt vorübergehend statt endgültig, damit nach Behebung automatisch weitergearbeitet wird; die Passwortliste zeigt eine verständliche Fehlermeldung.
- EC-9: Mail-Anhänge, die geschützte PDFs sind (PROJ-124), werden genauso behandelt, sie sind normale Quelldokumente.
- EC-10: Ein Passwort passt zu einem Office-Dokument → keine Wirkung, Office ist nicht im Umfang.

## Technische Anforderungen
- Passwörter verschlüsselt gespeichert, Schlüssel aus der Umgebung (neue Variable als Platzhalter in `.env.example`); keine Passwörter im Klartext in Logs.
- Testdateien (geschützte PDFs) erzeugt der Test selbst; keine echten Dokumente oder Passwörter im Repo.

## Offene Fragen
- Keine

## Product Decisions
- Nur PDF, Office-Dateien bleiben außerhalb des Umfangs: das sind die ~100 betroffenen Fälle, Office-Entschlüsselung ist ein eigener Aufwand (2026-12-18)
- Pflege nur durch `admin`, umgesetzt über das Recht der DMS-Ordnerverwaltung (`can_manage_dms_folders`): passt zum Rollenmodell aus PROJ-121, keine Sonderregel (2026-12-18)
- Eintrag = Passwort + optionale Bezeichnung + Anzahl entschlüsselter Dokumente, keine Zuordnung zu Ordnern/Absendern; das System probiert immer alle (2026-12-18)
- Passwort verdeckt mit Anzeigen-Knopf statt „nie wieder anzeigen“: der Admin soll nachsehen können, ob ein Passwort schon in der Liste steht (2026-12-18)
- Doppelte Passwörter werden abgelehnt; exakter Vergleich (Groß-/Kleinschreibung, Leerzeichen zählen) (2026-12-18)
- Automatischer Neuversuch aller „PDF ist passwortgeschützt“-Fehler nach neuem oder geändertem Passwort statt manuell über PROJ-122 (2026-12-18)
- Löschen eines genutzten Passworts erlaubt, mit Warnung und Anzahl; abgeleitete Daten bleiben (2026-12-18)
- Entschlüsselte Dokumente werden wie jedes andere Dokument behandelt (Quell-Markdown im Klartext, Suche, Chat, Wiki, `admin`/`haushalt` lesen); Original bleibt unverändert (2026-12-18)
- Fehlermeldung bleibt exakt „PDF ist passwortgeschützt“, erst wenn kein Passwort passt; ETL-Status zeigt das genutzte Passwort per Bezeichnung und einen Link zur Passwortliste (2026-12-18)
- Ort: Abschnitt im vorhandenen Tab „DMS“ statt eigenem Tab (2026-12-18)
