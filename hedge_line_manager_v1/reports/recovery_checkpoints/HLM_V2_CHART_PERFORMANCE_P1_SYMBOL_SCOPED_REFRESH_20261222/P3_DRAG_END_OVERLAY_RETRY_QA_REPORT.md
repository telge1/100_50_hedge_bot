# HLM v2 Chart Performance P3 — drag-end overlay retry QA pending

**Status:** `HLM_V2_CHART_PERFORMANCE_P3_QA_PENDING`  
**Branch:** `feature/hlm-v2-chart-performance-refresh-dev` (local uncommitted atop P2 `def7416f`)

## Package 3

- `_realOverlayRefreshDropped` set at schedule- and dispatch-time drag-lock drops
- `maybeRetryProductiveOverlayRefreshAfterDrag()` in existing 1s `ensureRealPoll` tick (no new timer)
- Retry calls `scheduleProductiveOverlayRefresh` with `caller: "drag_end_retry"` (reuses P1 symbol-scoped path)

## Regression

```bash
node dashboard/tests/test_hlm_chart_p1_symbol_scoped_refresh_v1.js
node dashboard/tests/test_hlm_chart_p2_real_state_trailing_v1.js
node dashboard/tests/test_hlm_chart_p3_drag_end_overlay_retry_v1.js
```

| Evidence | Status |
|----------|--------|
| P1 + P2 + P3 Node | **PASS** (local) |
| Commit / push P3 | **NOT AUTHORIZED** |
| Browser / pool | **PENDING** |

**STOP**