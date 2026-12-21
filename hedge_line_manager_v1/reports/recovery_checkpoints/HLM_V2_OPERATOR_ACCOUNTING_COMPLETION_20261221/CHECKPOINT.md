# HLM V2 operator accounting completion

**Baseline:** `6c9ddcc450123a9d17bd5faef532dfa48064c806`  
**Pre-change recovery tag:** `recovery-pre-hlm-operator-accounting-completion-20261221T0915Z`

## Changes

1. `recover_flat_real_session_operator`: canonical worker load + TG mismatch guard; pass `worker_state` into flat reconcile (ledger residual deferral).
2. `hlm_safe_reset_setup_v1`: preserve persisted `recorded_trade_generation`; block mismatch; block safe reset while `accounting_recovery_pending`.

## Rollback

Revert commit; reset to pre-change recovery tag.

## Not in scope

Production deploy, REAL rearm.