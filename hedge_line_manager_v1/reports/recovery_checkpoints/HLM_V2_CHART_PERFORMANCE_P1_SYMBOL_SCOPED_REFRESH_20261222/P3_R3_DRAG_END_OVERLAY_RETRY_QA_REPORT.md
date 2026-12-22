# P3 R3 — Drag-end overlay retry (D2 dispatch-clear)

**Assignment:** `HLM_V2_CHART_PERFORMANCE_P3_R3_CORRECTION`  
**Baseline:** `def7416f` · branch `feature/hlm-v2-chart-performance-refresh-dev`  
**Operating mode:** CONTROLLED · DEV_ONLY · MINIMAL_FUNCTIONAL_CORRECTION  
**Status:** `HLM_V2_CHART_PERFORMANCE_P3_R3_QA_PENDING`  
**Commit / push:** not performed (await independent QA)

## Defect D2

Stored overlay catch-up was removed from `_realOverlayRefreshDroppedKeys` when `maybeRetryProductiveOverlayRefreshAfterDrag` scheduled a retry. If the shared 140 ms debounce was replaced by another symbol’s schedule, the cleared symbol never caught up.

## Minimal correction

| Change | Location |
|--------|----------|
| `clearProductiveOverlayRefreshDropped(sym)` | Remove map entry for one symbol only |
| Dispatch path in `scheduleProductiveOverlayRefresh` | Call clear **after** drag check passes, **before** `__researchRefreshOverlaysForSymbol` |
| `maybeRetryProductiveOverlayRefreshAfterDrag` | No `delete` on schedule; skip retry if shared timer already pending for same symbol (`_realOverlayRefreshPendingKey`) |
| `_realOverlayRefreshPendingKey` | Tracks symbol for existing single debounce timer (no per-key timers) |

Regular (non–`drag_end_retry`) dispatch for the same symbol satisfies pending catch-up.

## Regression (executed)

```bash
node dashboard/tests/test_hlm_chart_p1_symbol_scoped_refresh_v1.js
node dashboard/tests/test_hlm_chart_p2_real_state_trailing_v1.js
node dashboard/tests/test_hlm_chart_p3_drag_end_overlay_retry_v1.js
```

All **PASS**, including new R3 cases:

- DOGE retry scheduled then BTC schedule replaces timer → DOGE remains queued → later DOGE dispatch
- Regular DOGE refresh dispatch clears dropped map without `drag_end_retry`
- R2 cases unchanged (multi-symbol separate poll ticks, coalesced drops, active drag)

## Files touched (uncommitted)

- `dashboard/static/js/research/hlm_hedge_manager_v1.js`
- `dashboard/tests/test_hlm_chart_p3_drag_end_overlay_retry_v1.js`

## Out of scope (unchanged)

Production `:3000`, backend worktree, Package 4, commit/push until operator independent QA.