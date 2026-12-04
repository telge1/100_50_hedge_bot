# HLM P1HFL-H1 — full hedge lifecycle regression (mandatory pre-deploy fix)

**Status:** `HLM_P1HLFH1_FULL_HEDGE_LIFECYCLE_REGRESSION_PASS`  
**Base:** P1HFL-H `423e07e9`  
**Guards:** `HLM_AUDIT_READ_ONLY=1`, `HLM_FORBID_LIVE_EXCHANGE_WRITES=1`  
**Production:** no restart, no exchange writes

## 1. Root cause — `test_priority_ws_e2e_single_hedge_create`

| Layer | Finding |
|-------|---------|
| **Primary (stale fake OM)** | P1HFL-H added `confirm_hedge_stop_market_create` after create ACK. `_HedgeDispatchFakeOM` returned empty `fetch_open_orders_direct` → confirm failed → `real_submit_prepared_with_fallback` escalated to DL-008 / emergency path. |
| **Secondary (runtime)** | `execute_emergency_hedge_real` called `place_market_order` without required keyword `price=None` → `TypeError` surfaced as `p1hfg_hedge_tick.execution_fault` with `actual_exchange_writes: 0` despite a successful `_post` hedge create. |
| **Persistence** | `submit_line_order` wrote `order_map` to disk, but `process_real_worker_tick` saved a stale in-memory `sess_doc` afterward and **wiped** the binding. |
| **Audit** | Conditional confirm embeds `Decimal` in `checks`; audit JSONL write raised `TypeError` before H1 audit default. |

**Verdict:** Mostly **stale test transport + worker persistence regression** from H binding; one small **canonical OM contract** fix on emergency market open.

## 2. Fixes (minimal)

1. **`_HedgeDispatchFakeOM`** — StopOrder book rows after conditional create (`Untriggered`); `place_market_order` / `set_short_take_profit` stubs aligned with `BybitOrderManager` keyword contract.
2. **`hlm_live_real_emergency_v1.py`** — pass `price=None` to `place_market_order`.
3. **`hlm_live_real_worker_bridge_v1.py`** — merge `order_map` from disk before final `save_real_session` after P1HFG tick.
4. **`hlm_live_real_audit_v1.py`** — JSON `default` for `Decimal` in audit rows.
5. **Test isolation** — `p1hfb` worker status dir; `p1hfj` clear_fault patch (no production `status.json` writes).
6. **E2E assertions strengthened** — untriggered confirm, `order_map` / `hedge_open_real` overlay, single create (no assertion removal).

## 3. Regression

```bash
cd dashboard && PYTHONPATH=research_charts:.. HLM_AUDIT_READ_ONLY=1 HLM_FORBID_LIVE_EXCHANGE_WRITES=1 python3 -m pytest \
  research_charts/tests/test_hlm_p1hfj_worker_open_orders_v1.py \
  research_charts/tests/test_hlm_p1hfh_hedge_execution_safety_v1.py \
  research_charts/tests/test_hlm_p1hfg_initial_hedge_partial_tp_v1.py \
  research_charts/tests/test_hlm_p1hfe_priority_fill_v1.py \
  research_charts/tests/test_hlm_p1hfd_cancel_outcome_ws_lock_v1.py \
  research_charts/tests/test_hlm_p1hfd_worker_lock_hold_v1.py \
  research_charts/tests/test_hlm_p1hfb_autonomous_worker_v1.py \
  research_charts/tests/test_hlm_p1hegf_entry_cancel_lifecycle_v1.py \
  research_charts/tests/test_hlm_p1hegl_entry_create_confirm_v1.py \
  research_charts/tests/test_hlm_p1hegl_create_fast_path_e2e_v1.py \
  research_charts/tests/test_hlm_p1heg_real_entry_amend_fast_path_v1.py \
  research_charts/tests/test_hlm_p1hege_entry_coordination_v1.py \
  research_charts/tests/test_hlm_p1hegb_entry_overlay_exclusivity_v1.py \
  research_charts/tests/test_hlm_p1ga_test_isolation_v1.py \
  research_charts/tests/test_hlm_p1hec_flat_position_reconcile_v1.py \
  research_charts/tests/test_hlm_worker_realtime_v1.py \
  research_charts/tests/test_hlm_p1gc_pending_entry_ownership_v1.py \
  research_charts/tests/test_hlm_p1hflb_preview_ui_sync_v1.py \
  research_charts/tests/test_hlm_p1hfld_real_hedge_dispatch_v1.py \
  research_charts/tests/test_hlm_p1hfle_dynamic_hedge_assign_sync_v1.py \
  research_charts/tests/test_hlm_p1hflh_v1.py \
  research_charts/tests/test_hlm_p1hflf1_stale_test_fault_v1.py \
  research_charts/tests/test_hlm_p1hfl_hedge_execution_scope_v1.py \
  research_charts/tests/test_hlm_live_p7d_fallback_emergency_v1.py \
  research_charts/tests/test_hlm_p1hee_production_state_isolation_v1.py -k "not test_selected_pytest_modules" -q
```

**Result:** **145 passed** (2026-12-04), including `test_priority_ws_e2e_single_hedge_create` and all **13** P1HFL-D / **5** P1HFL-H / P1HFL-F1 tests.

Mandatory path verified: WS fill → promotion → REAL session → hedge dispatch → CentralOrderOperations → fake create → conditional confirm → `order_map` → chart binding / overlay.

## 4. Out of scope (unchanged)

- REAL Long Limit entry freeze  
- Partial TP exchange amend blocked  
- No new hedge features or architecture changes