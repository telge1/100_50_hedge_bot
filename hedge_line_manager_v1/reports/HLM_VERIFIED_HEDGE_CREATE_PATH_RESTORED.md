# HLM_VERIFIED_HEDGE_CREATE_PATH_RESTORED

**Status:** `HLM_VERIFIED_HEDGE_CREATE_PATH_RESTORED`  
**Date:** 2026-12-05  
**Regression reference:** `HLM_CRITICAL_HEDGE_CREATE_REGRESSION_ROOT_CAUSE_VERIFIED` (deploy `abf2f238`)

## Summary

Surgical restore of the REAL-verified hedge create path: **priority WS hedge dispatch always runs `reconcile_exchange_snapshot()` before `rebuild_order_preparation`**, so confirmed long size from the exchange replaces stale `exchange_snapshot_ref.long_qty = 0`. No snapshot-reuse shortcut; safety gates unchanged. Partial TP amend (`54ec04ad`) remains gated OFF.

## Code changes

| Area | Change |
|------|--------|
| `hlm_live_real_session_v1.submit_line_order` | Removed priority-path skip of position reconcile; always reconcile → rebuild → submit; retain `no_confirmed_long` when `snap.long_qty <= 0` after reconcile |
| `hlm_live_real_session_v1.reconcile_exchange_snapshot` | **Qty/variant only** — does **not** copy `strategy.limit_price` or stale ref Last/Mark into `exchange_snapshot_ref` (trigger guard uses `fetch_live_price_snapshot` + `REAL_CR_LAST_PRICE_MAX_AGE_SEC`) |
| `test_hlm_p1hfld_real_hedge_dispatch_v1.py` | E2E expects `position_read_end`, not `position_read_skipped` |
| `test_hlm_verified_hedge_create_path_restored_v1.py` | Full worker-path regression: stale ref, WS priority, duplicate wake, no-long guards |

## Preserved (unchanged)

Private WS, fast execution listener, priority worker, immediate REAL order binding, native hedge amend, drawing ownership lifecycle, trading box, realtime drag, automatic LIVE sync, **partial TP create**, partial TP amend gate **OFF**, pools/indicators, UI.

## Production

- **No restart** in this deliverable.
- Disk at audit time may still run `abf2f238` until operator-approved reload.

## Automated test evidence

Environment: `HLM_AUDIT_READ_ONLY=1`, `HLM_FORBID_LIVE_EXCHANGE_WRITES=1`, isolated state + fake exchange + network guard.

```bash
cd dashboard
PYTHONPATH=research_charts:.. python3 -m pytest \
  research_charts/tests/test_hlm_verified_hedge_create_path_restored_v1.py \
  research_charts/tests/test_hlm_partial_tp_native_amend_v1.py \
  research_charts/tests/test_hlm_p1hfg_initial_hedge_partial_tp_v1.py \
  research_charts/tests/test_hlm_p1hfld_real_hedge_dispatch_v1.py \
  research_charts/tests/test_hlm_p1hfe_priority_fill_v1.py \
  research_charts/tests/test_hlm_p1hfd_cancel_outcome_ws_lock_v1.py \
  research_charts/tests/test_hlm_p1hfd_worker_lock_hold_v1.py \
  research_charts/tests/test_hlm_p1hfb_autonomous_worker_v1.py \
  research_charts/tests/test_hlm_p1hec_flat_position_reconcile_v1.py \
  research_charts/tests/test_hlm_worker_realtime_v1.py \
  research_charts/tests/test_hlm_p1gc_pending_entry_ownership_v1.py \
  research_charts/tests/test_hlm_p1hfle_dynamic_hedge_assign_sync_v1.py \
  research_charts/tests/test_hlm_p1hflh_v1.py \
  research_charts/tests/test_hlm_p1hflf1_stale_test_fault_v1.py \
  research_charts/tests/test_hlm_p1hfl_hedge_execution_scope_v1.py \
  research_charts/tests/test_hlm_cols_v1_native_hedge_amend_v1.py \
  research_charts/tests/test_hlm_p1heg_real_entry_amend_fast_path_v1.py \
  -q
```

**Result (2026-12-05):** **108 passed** (includes 5 new verified-path tests).

### Trigger / Last price safety (post-review)

| Layer | Behavior |
|-------|----------|
| `reconcile_exchange_snapshot` | Updates `long_qty` / `short_qty` / variant only — **no** `limit_price` injection |
| `prepare_line_order` (hedge conditional) | `fetch_live_price_snapshot` → `trigger_block_for_last_price` with `fresh_last_price()` age gate (`REAL_CR_LAST_PRICE_MAX_AGE_SEC` when REAL armed) |
| `strategy.limit_price` | Entry limit planning only — **not** written into exchange snapshot ref by reconcile |

Tests: `test_reconcile_snapshot_never_injects_strategy_limit_as_last_price`, `test_hedge_prepare_trigger_guard_uses_live_fetch_when_snap_has_no_last`.

Focused verified regression:

```bash
PYTHONPATH=research_charts:.. python3 -m pytest \
  research_charts/tests/test_hlm_verified_hedge_create_path_restored_v1.py \
  research_charts/tests/test_hlm_p1hfld_real_hedge_dispatch_v1.py -q
```

**19 passed.**

## Operator follow-up

1. Approve process restart to load this commit on the live DOGEUSDT session.
2. After restart: one controlled limit-fill → confirm single hedge conditional create + `order_map` bind (no `HEDGE_REJECTED` / `no_confirmed_long` with flat preview ref).