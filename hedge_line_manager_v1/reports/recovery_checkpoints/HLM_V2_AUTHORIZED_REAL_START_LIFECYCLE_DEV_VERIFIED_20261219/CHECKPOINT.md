# HLM V2 — authorized REAL START lifecycle reset (dev verified)

**Status:** `HLM_V2_AUTHORIZED_REAL_START_LIFECYCLE_DEV_VERIFIED_20261219`  
**Branch:** `hlm-v2`  
**Pre-change baseline:** `3efb569d`  
**Recovery tag (pre-change):** `HLM_V2_AUTHORIZED_REAL_START_LIFECYCLE_PRECHANGE_RECOVERY_20261219` → `3efb569d`

## Root cause

After gate-approved automatic clean-start, `clear_active_trade_execution_state` stripped active bindings but left prior-trade terminal central-state markers (`ENTRY_POSITION_FLAT_RECONCILED`, `hlm_order_substates`, `hlm_exit_reconciliation_active`, `opening_writes_blocked`, `hlm_main_state`). Post-fill dual-write then derived **S9**, blocking coordinator authorization for hedge open and initial TP (tg15 live).

## Correction

`initialize_authorized_real_start_lifecycle` in `hlm_live_real_clean_start_v1.py`, invoked **only** from `prepare_automatic_clean_start_for_real_trade` after existing gate + `clear_active_trade_execution_state`. `clear_active_trade_execution_state` unchanged for other callers.

## Verification (mock, no exchange writes)

| Gate | Result |
|------|--------|
| `test_hlm_authorized_real_start_lifecycle_reset_v1.py` | 7 passed (tg15 S9 repro + hedge/TP coordinator allow) |
| 115-test bundle (V2 worker OFF) + new tests | **122 passed** |
| Nine-step LONG PRIMARY ×3 (`HLM_V2_ISOLATED_PRIVATE_WS_WORKER=1`) | **3/3 passed** |
| LOG-1 `test_hlm_hedge_line_submit_trace_persistence_v1.py` | passed |
| LOG-2 `test_hlm_log2_productive_component_logs_v1.py` | 11 passed |

**Note:** `test_clean_start_realigns_persisted_exit_state_after_dynamic_trade` and modular-worktree duplicate of `test_d_accounting_conflict_*` fail in this environment on baseline `3efb569d` as well (exit-state path / `PYTHONPATH` worktree shadowing); not regressed by this change.

**Production:** no deploy, no restart, no live writes.