# HLM — bestätigte Designentscheidungen (Doku)

**Lab-Referenz:** `bybit_order_execution_lab/docs/HLM_DESIGN_DECISIONS_CONFIRMED.md`  
**Status:** vereinbart — Hedge Manager implementiert phasenweise.

## Baseline (heute)

1. Hedge-Zielgröße = 50 % der aktuellen tatsächlichen Long Size.
2. Nach bestätigtem Hedge-Fill: Partial TP **Market** für 50 % der Hedge-Menge.
3. Nach vollständig bestätigtem Partial-TP-Fill: Close-Rest Partial SL **Market** für Restmenge.
4. Close-Rest-Linie erreicht/überschritten → Market-Fallback nur nach expliziter Regel.
5. Bestehende Close-Rest-Order → gezielt canceln, terminal + Fills abgleichen.
6. Danach Short-Rest per Reduce-only Market schließen.
7. Re-Hedge = `max(0, Long×0.5 − Short)`.
8. Recovery über REST/WS + Setup-Ledger.
9. Keine Doppelorders bei unklarem Status.

## Ergänzung P1 (Doku only — nicht aktivieren)

Nach **vollständigem Partial-TP-Fill** gleichzeitig vorbereiten:

- **Close Rest:** Partial SL Market (tatsächliche Short-Restmenge).
- **Re-Hedge:** Short Stop Market (Ziel 50 % aktuelle Long Size).

OCO-ähnliche Verknüpfung: Fill einer Seite → andere gezielt canceln → Positionen abgleichen. Teilfills und Cancel/Fill-Races berücksichtigen.

**P1 Scope:** Initial Hedge + Chart-Linie Cancel/Replace nur; OCO-Folgelogik **aus**.

## Central Engine P1

- Initial / Re-Hedge conditional: `order_engine.payload_builders.short_stop_market_conditional` (Lab Action **C**).
- Checkpoint: Lab `08db317`, Engine `e5640527`.