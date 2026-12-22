# HLM v2 Chart Performance P2 R2 — per-symbol trailing queue QA pending

**Status:** `HLM_V2_CHART_PERFORMANCE_P2_R2_QA_PENDING`  
**Branch:** `feature/hlm-v2-chart-performance-refresh-dev` (local; atop P1 checkpoint `8fce2935`)  
**Defect:** D1 — BTC intent overwrote queued DOGE trailing intent

## Correction (D1 only)

- `_realStateTrailingBySymbol` + FIFO `_realStateTrailingOrder`
- Same-symbol intents merged; other symbols queued, not replaced
- `dispatchRealStateTrailingFollowUp` dispatches one symbol per `finally`; next symbol after completion
- Still one `_realStateInFlight` at a time; no new timers/polls

## Regression

```bash
node dashboard/tests/test_hlm_chart_p1_symbol_scoped_refresh_v1.js
node dashboard/tests/test_hlm_chart_p2_real_state_trailing_v1.js
```

| Result | Status |
|--------|--------|
| P1 + P2 Node | **PASS** (local) |
| Independent QA | **PENDING** |
| Commit / push | **NOT AUTHORIZED** |

**STOP**