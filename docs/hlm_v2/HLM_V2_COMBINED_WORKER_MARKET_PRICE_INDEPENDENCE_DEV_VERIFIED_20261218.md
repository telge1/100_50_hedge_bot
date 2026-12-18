# Combined worker WS/REST + P2/P3 market price independence — dev verified

**Status:** `HLM_V2_COMBINED_WORKER_MARKET_PRICE_INDEPENDENCE_DEV_VERIFIED`  
**Date:** 2026-12-18  
**Branch:** `feature/hlm-v2-combined-worker-p3-integration-v1`  
**Basis:** `c233cf90` + cherry-pick `9127dc0f` (P2) + `92b11911` (P3) + minimal `flat_position_lifecycle` delta  
**Flag:** `HLM_V2_ISOLATED_PRIVATE_WS_WORKER` default **OFF**

## Integration method

- No full branch merge.
- Functional cherry-picks only; `hlm_live_real_worker_bridge_v1.py` union: WS/REST tick bridge **and** `_strategy_automatic_tick=True` on automatic hedge submit.
- `flat_position_lifecycle.py`: minimal confirmed P3 block (`open_orders_remain` + owned cancel) — Agent 1 may evolve same module in parallel.

## Regression (local mock)

```bash
export HLM_FORBID_LIVE_EXCHANGE_WRITES=1 HLM_TEST_ALLOW_EXCHANGE_MOCK=1 HLM_PRIVATE_READ_ENABLED=1
PYTHONPATH="src:$PWD/dashboard:$PWD" python3 -m pytest -q \
  tests/hlm_v2/test_isolated_ws_rest_pa_sm_handoff_v1.py \
  tests/hlm_v2/test_reconciliation_isolated_private_ws_worker_integration.py \
  tests/hlm_v2/test_reconciliation_ws_rest_confirmation.py \
  tests/hlm_v2/test_position_authority_ws_rest_integration.py \
  tests/hlm_v2/test_central_reconciliation_ws_rest_integration.py \
  dashboard/research_charts/tests/test_hlm_v2_ws_rest_worker_bridge_v1.py \
  dashboard/research_charts/tests/test_hlm_combined_worker_ws_rest_market_price_v1.py \
  dashboard/research_charts/tests/test_hlm_market_price_independence_p1_baseline_v1.py \
  dashboard/research_charts/tests/test_hlm_market_price_independence_p2_automatic_strategy_v1.py \
  dashboard/research_charts/tests/test_hlm_market_price_independence_p3_manual_paths_v1.py \
  dashboard/research_charts/tests/test_hlm_p1a_cr_safety_v1.py \
  dashboard/research_charts/tests/test_hlm_p1hec_flat_position_reconcile_v1.py \
  dashboard/research_charts/tests/test_hlm_automatic_close_rest_v1.py \
  dashboard/research_charts/tests/test_hlm_partial_tp_native_amend_v1.py
```

**Result:** **103 passed** (assignment run).

`test_hlm_native_amend_latency_p3_audit_v1.py`: **9 passed / 13 failed** — same failure profile as pre-integration `c233cf90` (thread/timing suite; not a regression from this merge).

## Exclusions

- No merge/deploy to production `hlm-v2`.
- No production flag ON.