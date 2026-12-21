# PROJ-163: Schrittanzeige meldet „Ausgeführt“ nur bei echter Ausführung — Design

**Spec:** `spec.md` (Vertrag, unverändert). Kein neuer Container, keine neue Tabelle.

## Überblick

Die Schritte aus PROJ-135 kennen heute nur „erfolgreich“ und „Fehler“. Neu: ein dritter Zustand, der **nur für Home
Assistant** gilt (`home_assistant`-Tool und Schnellweg). Der Agent liefert den Zustand sprachneutral
(Schlüssel statt Sätze); die WebApp setzt die Texte aus der i18n-Schicht zusammen, auch nach dem Neuladen.

## Neue Schritt-Felder (additiv, AK-20)

| Feld | Bedeutung |
|---|---|
| `outcome` | fehlt = wie bisher; `not_executed` oder `partial` |
| `outcome_reason` | nur bei `not_executed`, wenn alle Teile denselben Grund haben: `denied`, `needs_room`, `not_recognized`, `confirmation_required`, `unknown` |
| `outcome_parts` | Liste je Teilbefehl: `{command, status, devices?}`; `status` = `executed`, `partial`, `denied`, `needs_room`, `not_recognized`, `confirmation_required`, `failed`, `unknown` |

Die Felder stehen im `tool_end`-Event und im gespeicherten Schritt (`alice.messages.tool_calls`). Alte Abnehmer
(`chat_client`, Eval) lesen sie nicht; alte Sitzungen haben sie nicht und werden wie bisher angezeigt (AK-19).

## Entscheidung (neues `steps.ha_outcome`, rein, ohne I/O)

LLM-Weg, Ergebnis `{"results": [...]}` ohne `error`:
- alle Teile `executed` und kein verweigertes Gerät → kein `outcome` („Ausgeführt“, AK-5)
- mindestens ein Teil ausgeführt, mindestens ein anderer nicht (inkl. `failed`, EC-1, oder `denied`-Geräte innerhalb
  eines ausgeführten Teils, AK-9) → `partial`
- kein Teil ausgeführt → `not_executed`; `outcome_reason` nur, wenn alle Teile denselben Status haben (AK-11)
- unbekannter Status → zählt als nicht ausgeführt, Grund `unknown` (EC-3)
- Ergebnis mit `error` (HA nicht erreichbar, Befehl fehlt, alles von HA mit Fehler beantwortet) → unverändert Fehler (AK-7)

Schnellweg (`steps.ha_fast_step`): leere Ergebnisliste → `not_executed` mit Grund aus der Entscheidung (Raum-Rückfrage →
`needs_room`, Bestätigung → `confirmation_required`, sonst `unknown`); gemischte Einzelergebnisse → `partial`;
alles `success` → wie bisher. Timer-Ergebnisse (`ok`) zählen als ausgeführt. Der Aufwand ist eine Schleife über wenige
Einträge (AK-15, weit unter 5 ms). Bei `not_executed`/`partial` ohne technischen Totalausfall ist `ok` = `true`
(kein Fehlertext, AK-6).

Der Weg zum LLM (`result_for_llm`, Tool-Nachricht) und die Metrik `outcome` bleiben unangetastet (AK-21).

## WebApp

- `lib/steps.ts`: `stepFromStart/stepWithEnd/storedStepMessages` übernehmen die drei Felder; neue Funktion `stepWarn(m)`
  (outcome gesetzt); `stepSummaryText` liefert „Nicht ausgeführt[: Grund]“ / „Teilweise ausgeführt“; neue
  `stepPartLines(m)` für die Teilbefehle. `summarizeSteps` zählt `hasWarning` (Sammelzeile, AK-16).
- `ToolCallMessage`: Warnsymbol (neutrale Farbe, nicht rot), aufgeklappt „Grund“ statt „Ergebnis“ plus Teilbefehle als
  reiner Text (React escaped, EC-5). `ToolStepGroup`: Warnsymbol bei Warnung.
- i18n de/en: `chat.step.outcome.*`, `chat.step.reason.*`, `chat.step.part.*`. Befehlstexte und Gerätenamen bleiben
  unübersetzt (EC-6).

## Tests

`test_ha_tool.py`/`test_steps.py` (Agent): jeder Fall AK-1–14, Stream-Felder, LLM-Nachricht unverändert,
Laufzeit des Schnellweg-Schritts. Frontend: Build (`npm run build`) und Typprüfung.

## Deployment

**Datum:** 2026-12-21 (PR #88). `sync-compose`, `alice-agent` neu gebaut, nginx neu geladen, Frontend deployt. Kein Schema-Update, keine n8n-Workflows. Health von `alice-agent` grün, Logs ohne Fehler.

**Live-Tests:**
- AK-23: Live nicht prüfbar. In der WebApp gibt es nur `haushalt`-Nutzer, und die haben Steuerberechtigung. Abgedeckt durch die Factory-Tests (`test_single_rejections_have_reason`, Stream-Test mit `denied`).
- AK-24: ✅ Die Raum-Rückfrage des Schnellwegs zeigt in der WebApp „Nicht ausgeführt: Raum fehlt“.
