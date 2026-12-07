# HLM_REAL_HEDGE_CANCEL_RECURRENCE_CANDIDATE_COMMITTED

**Prior production:** `8b932585`  
**Branch:** `feature/ema-touch-structure-v2`  
**Regression (freeze):** 256 passed, 13 deselected  
**Checkpoint:** `recovery_checkpoints/HLM_REAL_HEDGE_CANCEL_RECURRENCE_COMMIT/` (`candidate_diff.patch`, `regression_bundle.txt`)

## Pre-commit freeze (read-only)

| # | Check | Result |
|---|--------|--------|
| 1 | `ENTRY_POSITION_FLAT_RECONCILED` only from exchange evidence | **PASS (unchanged).** Still set only in `reconcile_flat_position_lifecycle_session` after `build_flat_reconcile_snapshot` / `prefetch_exchange_snapshot` and `assess_flat_release_eligibility` (0/0 positions, no blocking open orders, snapshot `ok`). Cancel gate **reads** this status; it does not set it. |
| 2 | Stale prior-generation lifecycle must not authorize cancel | **PASS.** `allow_hedge_open_cancel: true` for mapped hedge requires `entry_flat_reconciled_for_hedge_cancel` (`ENTRY_POSITION_FLAT_RECONCILED`). Stale `hedge_lifecycle_p1hfg` alone only contributes to **block** (`recent_confirmed_long_fill_evidence`), never to authorize. `plan_open_hedge_cancels` enforces `order_belongs_to_setup` / `ownership_ok` per link. |
| 3 | No circular flat reconcile ↔ hedge cancel | **PASS.** Cancel path does not invoke flat reconcile. Flat worker hook (`maybe_flat_reconcile_at_worker_tick`) is upstream of `process_p1hfg_tick` and unchanged by this candidate. Cancel gate is independent of flat **write**; only consumes disk status if already reconciled. |
| 4 | Confirmed closed long still cancels open hedge | **PASS.** `test_d_confirmed_flat_still_cancels` + existing `test_confirmed_long_flat_still_cancels`; `CONFIRMED_LONG_FLAT` + `allow_hedge_open_cancel: true` when flat-reconciled + REST long 0. |
| 5 | REST must not slow hedge-create / partial-TP hot path | **PASS (freeze adjustment).** `resolve_long_position_for_hedge_tick` returns `CONFIRMED_LONG_ACTIVE` when accounting/fresh long `> 0` **before** `executor.reconcile_positions`. Extra REST runs only on zero-long cancel assessment path (and re-hedge coord when accounting long ≤ 0). |
| 6 | Mandatory audit before each cancel write | **PASS.** `execute_open_hedge_cancel_batch` calls `persist_hedge_cancel_position_decision` immediately before every `cancel_setup_order`. Tick-level audit on all `long_qty <= 0` branches. |

## Committed paths

```
dashboard/research_charts/hlm_hedge_cancel_audit_v1.py          (new)
dashboard/research_charts/hlm_hedge_cancel_position_confirm_v1.py
dashboard/research_charts/hlm_hedge_execution_v1.py
dashboard/research_charts/hlm_hedge_open_cancel_v1.py
dashboard/research_charts/hlm_live_real_worker_bridge_v1.py
dashboard/research_charts/hlm_live_rehedge_coordination_v1.py
dashboard/research_charts/tests/test_hlm_hedge_cancel_recurrence_v1.py (new)
dashboard/research_charts/tests/test_hlm_hedge_cancel_position_confirmation_v1.py
hedge_line_manager_v1/tools/hlm_run_regression_bundle.sh
hedge_line_manager_v1/reports/HLM_REAL_HEDGE_CANCEL_RECURRENCE_FIXED_CANDIDATE_READY.md
hedge_line_manager_v1/reports/HLM_REAL_HEDGE_CANCEL_RECURRENCE_CANDIDATE_COMMITTED.md
hedge_line_manager_v1/reports/recovery_checkpoints/HLM_REAL_HEDGE_CANCEL_RECURRENCE_COMMIT/*
```

## Remote commit

| Field | Value |
|-------|--------|
| Branch | `feature/ema-touch-structure-v2` |
| SHA | `6cc5bd75` (`6cc5bd750e53609eca843001e8bf95b0606f4495`) |
| Parent (prod baseline on branch) | `37c05665` → prior prod hedge path `8b932585` |