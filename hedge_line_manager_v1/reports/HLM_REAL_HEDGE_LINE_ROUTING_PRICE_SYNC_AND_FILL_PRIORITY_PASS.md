# HLM_REAL_HEDGE_LINE_ROUTING_PRICE_SYNC_AND_FILL_PRIORITY_PASS

**Status:** PASS (isolated harness + unit gates)  
**Baseline:** REAL Long Limit path unchanged — shared `drawings/event` → `handle_exit_chart_event` → dispatch.

## Shared REAL line path (Long Limit vs Hedge Stop)

| Stage | Long `long_limit_real` | Hedge `hedge_open_real` |
|-------|------------------------|-------------------------|
| Overlay id | `hlm-exit:{setup}:long_limit_real` | `hlm-exit:{setup}:hedge_open_real` |
| Chart hit/drag | `chart.js` HLM exit registry | Same |
| Parent `handleDrawingEvent` | `hlm-exit:` early path | Same (+ `coerceRealHedgeDragToExitOverlay` when session-bound) |
| Backend | `hlm_exit_service_v1.handle_exit_chart_event` | Same handler branch |
| Exchange write | `live_real_entry_amend` (`price`) | `live_real_hedge_stop_amend` (`triggerPrice`) |
| UI sync | `chart_rollback` / `revert_price` on failure | Same |

No parallel hedge-only drag controller; preview SIM drag is suppressed when `hasRealHedgeOrderBound()`.

## Fix 1 — REAL hedge line routing

- Canonical binding: `__HLM_REAL_HEDGE_ORDER_ID`, `__HLM_REAL_HEDGE_CONFIRMED_TRIGGER`, `__HLM_LIVE_LINE_REF`, generation — synced parent/iframe via `syncHlmHedgeBindingToPanes` / `researchApplyHlmHedgeBinding`.
- `paneHasRealHedgeOpenOverlay` also true when `hasRealHedgeOrderBound()` (not only `pendingOverlays`).
- SIM `hedge_open_50` drags coerced to `hedge_open_real` exit overlay when order bound; mismatch blocks with visible error.
- `livePreviewDrag` skipped when REAL hedge bound.

## Fix 2 — Price sync / HTTP 400

- `preview_drag_update_price` returns `revert_price` + `chart_rollback` on trigger block.
- `POST …/preview/drag` returns **400** when `ok=false` and `chart_rollback` (validation + trigger block).
- Prepared drag failure in parent restores confirmed trigger via `rollbackHedgePreviewDragChart` / `patchOverlayPrice`.
- `bind_chart_line_to_exchange(..., workspace=workspace)` on hedge create — fixes `drawing_sync = skipped:no_workspace_or_drawing` when workspace available.

## Fix 3 — Fill priority (production cycle 2026-12-05)

| Segment | ms (observed) |
|---------|----------------|
| Long fill → hedge create (total) | ~10233 |
| Setup lock wait (long amend during fill) | ~3469 |
| Remainder (reconcile, hedge dispatch, confirm chain) | ~6764 |

**Change:** `execute_main_entry_limit_amend` fast-aborts on `needs_lifecycle_reconcile` with `entry_order_already_filled` / `entry_order_terminal` / `no_open_entry_order_on_exchange` — no `reconcile_entry_lifecycle_session` on hot path (`fast_fill_amend_abort`).

## Verification

- `test_hlm_p1heg_real_entry_amend_fast_path_v1.py::test_session_amend_fast_abort_when_entry_already_filled`
- `test_hlm_cols_v1_simple_verification_v1.py` (browser E2E bundle): hline/assign, prepared drags, **rejected prepared drag 400+revert**, seed REAL hedge, pane drag → **one** native `triggerPrice` amend, same order id, no cancel/create.
- Guards: `HLM_AUDIT_READ_ONLY=1`, `HLM_FORBID_LIVE_EXCHANGE_WRITES=1` in automated runs.

## Tag

`HLM_REAL_HEDGE_LINE_ROUTING_PRICE_SYNC_AND_FILL_PRIORITY_PASS`