# HLM_HEDGE_CANCEL_POSITION_CONFIRMATION_FIXED_CANDIDATE_READY

**Date:** 2026-12-06  
**Production unchanged:** no restart, no deploy, no exchange writes by Cursor  
**Code:** candidate on `feature/ema-touch-structure-v2`

## Summary

Minimal guard against **false `cancel_on_long_flat`** when disk session still shows **confirmed entry + mapped hedge** but worker accounting / REST reads **zero long**. Periodic worker ticks now reuse **REST long probe** for P1HF-G. START adds **`INVALID_HEDGE_TRIGGER_LADDER`** for variant-A full-hedge previews.

## Root cause

`HLM_HEDGE_CANCEL_POSITION_CONFIRMATION_ROOT_CAUSE.md`

## Regression

**228 passed**, 8 deselected — `recovery_checkpoints/HLM_HEDGE_CANCEL_POSITION_FIX_20261206T1105Z/files/regression_full_bundle.txt`

New module: `test_hlm_hedge_cancel_position_confirmation_v1.py` (8 cases).

## Files

| Area | Module |
|------|--------|
| Position confirm | `hlm_hedge_cancel_position_confirm_v1.py` |
| P1HF-G integration | `hlm_hedge_execution_v1.py` |
| Worker probe pass-through | `hlm_live_real_worker_bridge_v1.py`, `hlm_autonomous_worker_v1.py` |
| START ladder | `hlm_hedge_trigger_ladder_v1.py`, `hlm_live_readiness_v1.py` |
| Native amend error | `hlm_live_real_execution_v1.py`, `hlm_live_hedge_native_trigger_amend_v1.py` |

## Prior audit (accepted)

`HLM_REAL_HEDGE_ORDER_DISAPPEARED_AFTER_DRAG_AUDITED` + checkpoint `HLM_REAL_HEDGE_ORDER_DISAPPEARED_AFTER_DRAG_AUDIT_20261206T1045Z`

## Deploy note

Requires canonical restart + operator REAL re-test after merge; **not** performed in this step.