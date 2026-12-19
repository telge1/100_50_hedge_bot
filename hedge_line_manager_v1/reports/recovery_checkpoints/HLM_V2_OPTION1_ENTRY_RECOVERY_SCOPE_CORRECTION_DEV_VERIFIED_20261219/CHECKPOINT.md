# HLM V2 — Option 1 entry recovery scope correction (dev verified)

**Date:** 2026-12-19  
**Branch:** `hlm-v2`  
**Baseline:** `d2fa4b538ac723d305a5283c047b8e0b0ce7ca41`  
**Operating mode:** CONTROLLED  
**Deployment:** none

## Change

Restrict persisted `order_map[live-entry]` to the `0b09d9a2` contract on submit. REST confirm enrichment for market recovery remains only inside `try_recover_live_entry_executions_after_rest_confirm` (Market + `ORDER_CONFIRMED` gate unchanged).

## Verification (local)

- Option-1 + ws3 execution recovery: **11 passed**
- Nine-step chain **3/3** with `HLM_V2_ISOLATED_PRIVATE_WS_WORKER=1`
- `test_hlm_p1hegl_entry_create_confirm_v1`: **7 passed**
- Combined 115-test gate (V2 worker OFF): **115 passed**