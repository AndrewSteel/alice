# QA-Bericht: PROJ-155 PDF-Passwörter (#69)

**Stand:** 2026-12-18 · **Ergebnis:** bestanden (keine kritischen/hohen Fehler)

## Automatische Tests
| Bereich | Tests | Ergebnis |
|---|---|---|
| alice-source-registry (`tests/test_pdf_passwords.py`) | Verschlüsselung, Validierung, Dubletten, Parallel-Anlegen, Neuversuch, Zähler, Ereignisse, Löschen, Schlüsselproblem | ✅ |
| alice-etl-status (`tests/test_pdf_passwords.py`) | 401/403, Recht statt Rolle, Anlegen/Ändern/Löschen/Anzeigen, Admin-Name im Ereignis, Schlüsselmeldung | ✅ |
| alice-text-extraction | Durchprobieren, Umlaut-/Besitzerpasswort, kein Passwort passt, PDF ohne Passwort, Ende-zu-Ende mit echtem Register | ✅ |
| alice-thumbnails | Rendern mit Passwortliste, Ende-zu-Ende mit echtem Register (Zähler, Fehler bei falschem Passwort) | ✅ |
| Frontend | `tsc --noEmit`, `npm run build` | ✅ |

## Akzeptanzkriterien
| AK | Ergebnis | Nachweis |
|---|---|---|
| AK-1, AK-6, AK-11, AK-34 | ✅ | Abschnitt in `DmsSection`, Anzeigen-Knopf, Leerzustand, alle Texte in `de.ts`/`en.ts` (Build/Typecheck) |
| AK-2, AK-3 | ✅ | etl-status-Test 401/403 |
| AK-4, AK-5, AK-10 | ✅ | Register- und etl-status-Tests |
| AK-7–9 | ✅ | Validierung, Dubletten mit Bezeichnung, exakte Schreibweise |
| AK-12 | ✅ | Test liest die DB-Zeile |
| AK-13–20 | ✅ | Tests der Text-Extraktion und des Vorschaubilds |
| AK-21–26 | ✅ | Register-Tests (Neuversuch, Ereignis, nur Bezeichnung, andere Fehler/gelöschte Quellen) |
| AK-27–29 | ✅ | Register-Test Löschen; Dialog mit Anzahl im Frontend |
| AK-30–32 | ✅ | Ereignistexte (Ende-zu-Ende), Link im Quellen-Detail |
| AK-33 | ✅ | Tests prüfen Logs, Ereignisse, Markdown |
| AK-35 | offen | Live-Test nach Deploy |

## Nicht geprüft
- Pixelvergleich des Vorschaubilds nur über die Farbe der ersten Seite; kein Test mit den echten ~100 PDFs (Live-Test).
- Browser-Test der neuen Oberfläche gegen die echten Dienste nicht durchgeführt (Typecheck/Build grün).

## Sicherheit
- Passwörter nur verschlüsselt (Fernet), Schlüssel aus `PDF_PASSWORD_KEY`; Liste ohne Klartext; Klartext nur über den Anzeigen-Aufruf mit Recht `can_manage_dms_folders` und den internen Aufruf der Stufen (Register ohne nginx-Route).
