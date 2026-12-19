# HLM V2 LOG-2 — productive component logs (dev verified)

**Date:** 2026-12-19  
**Branch:** `hlm-v2`  
**Baseline:** `b70850fc623a3d4caadc3a74a861a1dfbfc9f62f` (LOG-1)  
**Operating mode:** CONTROLLED  
**Deployment:** none

## Change

Fail-soft `hlm.observability.log_decision` on productive execution paths → durable `strategy_*.log`, `trading_manager.log`, `state_machine.log`. LOG-1 execution trace unchanged.

## Component mapping

| Log file | Mechanism |
|----------|-----------|
| `strategy_entry.log` | Entry submit + initial long TP worker sync |
| `strategy_hedge.log` | P1HFG hedge open |
| `strategy_partial_tp.log` | P1HFG partial TP |
| `strategy_close_rest.log` | `process_automatic_close_rest_v1` |
| `strategy_rehedge.log` | Re-hedge create, qty amend, coordination |
| `strategy_break_even.log` | Dynamic BE exit sync |
| `trading_manager.log` | `require_coordinator_write_authorization` + dynamic BE evaluation |
| `state_machine.log` | `apply_central_state_snapshot_dual_write` on transition |

## Verification

- `test_hlm_log2_productive_component_logs_v1.py` — 11 passed
- `test_hlm_hedge_line_submit_trace_persistence_v1.py` — LOG-1 regression
- Nine-step 3× with `HLM_V2_ISOLATED_PRIVATE_WS_WORKER=1` — 3 passed
- 115-test gate (worker OFF) — 115 passed
- `test_hlm_p1hfld_real_hedge_dispatch_v1.py` — 11 passed, **3 pre-existing failures** (unchanged vs `41d6319e` / `b70850fc`)

## Pre-existing p1hfld failures (out of scope)

1. `test_priority_ws_duplicate_wake_no_second_hedge` — `HlmPrivateReadBlocked`
2. `test_trigger_crossed_blocks_submit` — Sell order posted despite crossed trigger mock
3. `test_execution_fault_recorded_on_p1hfg_crash` — `MagicMock` vs `int` in worker accounting