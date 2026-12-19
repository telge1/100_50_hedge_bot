# HLM V2 LOG-1 — hedge_line_submit timing trace persistence (dev verified)

**Date:** 2026-12-19  
**Branch:** `hlm-v2`  
**Baseline:** `41d6319e623a3d4caadc3a74a861a1dfbfc9f62f`  
**Operating mode:** CONTROLLED  
**Deployment:** none

## Change

Fail-soft `trace_emit` of existing `p1hfg_hedge_tick.timing.meta.hedge_line_submit` after autonomous P1HFG tick (`hedge_line_submit_timing` event).

## Verification

- `test_hlm_hedge_line_submit_trace_persistence_v1.py` — FULL + NORMAL, gate-off skip, trace failure isolation
- `test_hlm_execution_trace_e2e_v1.py` — pass
- `test_hlm_p1hfld_real_hedge_dispatch_v1.py` — 11 passed (3 pre-existing failures on duplicate-wake private-read / trigger-crossed / mock fault harness)
- Nine-step `test_long_primary_complete_trading_chain_integration_v1.py` — 3/3 with `HLM_V2_ISOLATED_PRIVATE_WS_WORKER=1`
- 115-test bundle — 115 passed (worker flag unset)

## Performance report (read-only)

```bash
jq -c 'select(.event_type=="hedge_line_submit_timing")' \
  dashboard/research_charts/user_data/hlm_execution_trace_v1/*_e2e_execution_trace*.jsonl
```