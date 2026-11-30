# HLM V1 — Agent-Anweisungen

Geltung: alle Aufgaben am **Hedge Line Manager V1** in diesem Repository.

## Vor jeder HLM-Aufgabe lesen

1. `hedge_line_manager_v1/docs/MASTER_PLAN.md`
2. `hedge_line_manager_v1/docs/PHASE_TRACKER.md`
3. `hedge_line_manager_v1/docs/DECISION_LOG.md`
4. `hedge_line_manager_v1/docs/KNOWN_ISSUES.md`

## Pflicht aus Master-Plan (R01–R16, Kurzform)

- Nur die **vom Nutzer freigegebene** Teilphase implementieren.
- Keine erfundene Handelslogik; kanonische Order-/Accounting-Pfade wiederverwenden.
- Keine Änderungen an Poollogik, Indikatoren, Production-Dashboard (:3000) ohne Freigabe.
- Keine Live-Orderaktionen ohne dokumentierte Freigabe (R10).
- `MASTER_PLAN.md` nur nach **ausdrücklicher Nutzerfreigabe** ändern; Änderungen im Decision Log vermerken.
- Bei Widersprüchen oder fehlenden Anforderungen: **STOP**, Blocker in `KNOWN_ISSUES.md` und Abschlussbericht.

## Code-Ort

Neue Laufzeitmodule **nicht** blind in diesen Ordner legen. Implementierung bleibt vorerst in den bestehenden Pfaden (`dashboard/research_charts/`, Pools `manual_long_box_live_sync_v1/`), bis Phase B den Zielort festlegt.

## Berichte

Phasenabschlüsse nach Master-Plan „Berichtspflicht“ unter `hedge_line_manager_v1/reports/` ablegen.