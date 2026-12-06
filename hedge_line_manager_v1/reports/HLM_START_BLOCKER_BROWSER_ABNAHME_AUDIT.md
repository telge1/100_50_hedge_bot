# HLM START-Blocker — Browser-Abnahme (laufend)

Ergänzung 2026-12-05 nach Close-Rest-Trigger-Preview-Fix. Keine State-Resets, keine Exchange-Writes.

| ID | Symptom | Impact auf START | Maßnahme |
|----|---------|------------------|----------|
| SB-01 | `PREVIEW_SIM_SYNC_STALE` | START gesperrt bis Sync | Chart/Preview rebind (Prepare+Sync); keine pauschalen Drawing-Resets |
| SB-02 | `sim_drawing_id_replaced_or_added`, `action_line_count_mismatch`, `trigger_price_mismatch:hedge_open_50` | Sync/Validierung | Gleiches wie SB-01; Close-Rest-Trigger nutzt jetzt Chart-Fallback |
| SB-03 | Re-Hedge-Linie rot statt violett | Kosmetisch / Verwechslungsrisiko | **Mit Entry-Qty-Fix:** `#9c27b0` in Panel + `research_charts.js` / `chart.js` |
| SB-04 | Re-Hedge fehlt in Trading-Box | Operative Transparenz | **Mit Entry-Qty-Fix:** Karte Re-Hedge 25% (`hlmReHedgePx` / `hlmReHedgeQty`) aus `action_lines` |
| SB-07 | Long-Qty 400→500 nicht in Preview | START / Notional | **RC-1/RC-2** — siehe `HLM_ENTRY_QTY_SYNC_REGRESSION_ROOT_CAUSE.md` |
| SB-05 | Long-Limit Chart ≠ Trading-Box | Entry-Validierung | Prepared-bundle Limit-Sync prüfen |
| SB-06 | `RE_HEDGE_BELOW_MIN_NOTIONAL` | Policy-Blocker | **Absicht** — nicht umgehen |

**Nicht START-blockierend (nach Fix):** Close Rest Trigger `—` bei gesetztem Hedge Open → behoben unter `HLM_CLOSE_REST_TRIGGER_PREVIEW_SYNC_FIXED`.