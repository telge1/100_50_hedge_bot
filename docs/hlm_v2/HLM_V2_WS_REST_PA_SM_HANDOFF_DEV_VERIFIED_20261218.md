# HLM V2 — isolated WS / REST / PA / SM handoff

**Status:** `HLM_V2_WS_REST_PA_SM_HANDOFF_DEV_VERIFIED`  
**Date:** 2026-12-18  
**Worktree:** `/home/telgenbuescher/git_worktrees/hlm-v2-component-integration` (temporary isolation; not a canonical root)  
**Branch:** `feature/hlm-v2-component-integration-v1`  
**Baseline:** `92b11911` (P3 DEV_VERIFIED)

## Protocol

Global Master Development Protocol **V1.0.2** · HLM Master Operating Protocol **V5** · **CONTROLLED**

## Change

Isolated harness now passes **confirmed REST open-order rows** into the existing `IntegratedCentralStateComposer`, using the **existing session context factory** and **existing PA overlay**. Feature flag `HLM_V2_ISOLATED_PRIVATE_WS_WORKER` remains **OFF**. No production cutover.

## Local verification

```bash
cd /home/telgenbuescher/git_worktrees/hlm-v2-component-integration
HLM_FORBID_LIVE_EXCHANGE_WRITES=1 HLM_TEST_ALLOW_EXCHANGE_MOCK=1 \
PYTHONPATH="src:$PWD/dashboard:$PWD" python3 -m pytest -q \
  tests/hlm_v2/test_reconciliation_ws_rest_confirmation.py \
  tests/hlm_v2/test_reconciliation_isolated_private_ws_worker_integration.py \
  tests/hlm_v2/test_position_authority_ws_rest_integration.py \
  tests/hlm_v2/test_central_reconciliation_ws_rest_integration.py \
  tests/hlm_v2/test_central_state_machine_integration.py \
  tests/hlm_v2/test_isolated_ws_rest_pa_sm_handoff_v1.py
```

**Result:** 56 passed (Fake-Transport, LONG and SHORT).

## Exclusions

No merge, no production deploy, no worker cutover, no Chart/TM/REAL START changes.
