# HLM v2 Chart Performance P3 R2 — per-symbol dropped overlay retry QA pending

**Status:** `HLM_V2_CHART_PERFORMANCE_P3_R2_QA_PENDING`  
**Baseline:** P2 checkpoint `def7416f` on `feature/hlm-v2-chart-performance-refresh-dev`  
**Defect:** D1 — single `_realOverlayRefreshDropped` slot; BTC overwrote DOGE

## Correction

- `_realOverlayRefreshDroppedKeys` map (symbol → true)
- `maybeRetryProductiveOverlayRefreshAfterDrag` drains **one** symbol per poll tick via `scheduleProductiveOverlayRefresh` (avoids shared debounce timer swallowing multi-symbol retries; no new timers)

## Regression

```bash
node dashboard/tests/test_hlm_chart_p1_symbol_scoped_refresh_v1.js
node dashboard/tests/test_hlm_chart_p2_real_state_trailing_v1.js
node dashboard/tests/test_hlm_chart_p3_drag_end_overlay_retry_v1.js
```

| Evidence | Status |
|----------|--------|
| P1 + P2 + P3 Node | **PASS** (local) |
| Commit / push | **NOT AUTHORIZED** |

**STOP**