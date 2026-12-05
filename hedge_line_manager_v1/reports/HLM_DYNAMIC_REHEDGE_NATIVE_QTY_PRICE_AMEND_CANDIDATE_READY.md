# HLM_DYNAMIC_REHEDGE_NATIVE_QTY_PRICE_AMEND_CANDIDATE_READY

**Status:** `HLM_DYNAMIC_REHEDGE_NATIVE_QTY_PRICE_AMEND_CANDIDATE_READY`  
**Date:** 2026-12-05  
**Baseline production:** Close Rest deploy `f020d632` / code `d4b0de37` (unchanged runtime — **no activation**)

## Summary

Adds **automatic Dynamic Re-Hedge V1** alongside existing partial TP create: after confirmed initial hedge fill and successful partial TP submit+bind, places operator-defined **violet** `re_hedge_50` conditional sell stop on Bybit via existing `CentralOrderOperations` / `submit_prepared_order`. Includes **native qty amend** after Close Rest fill (same `orderId`, trigger unchanged) and optional **native trigger price amend** on drag.

**Default OFF** — no production restart, no systemd changes, no exchange writes in CI.

## Gates (default OFF)

| Variable | Default | Purpose |
|----------|---------|---------|
| `HLM_REHEDGE_EXECUTION_ENABLED` | unset / 0 | Auto create + qty amend + coordination |
| `HLM_REHEDGE_NATIVE_AMEND` | unset / 0 | Violet line drag → `/v5/order/amend` triggerPrice |

**Preserved (production):** `HLM_PARTIAL_TP_NATIVE_AMEND=1`, Close Rest flags, `HLM_HEDGE_EXECUTION_SCOPE=initial_p1hfg`.  
**Deferred manual** `re_hedge_50` line submit remains blocked under `initial_p1hfg`; worker automatic path allowed when `HLM_REHEDGE_EXECUTION_ENABLED=1`.

## Behaviour (candidate)

1. After partial TP create+bind (same tick as hedge fill path): compute `initial_rehedge_qty = max(0, 0.5*long - (short - pending_partial_tp))`, validate re-hedge trigger **below** partial TP, rising/falling per line, no market fallback if crossed.
2. **Qty amend** when Close Rest terminal flat short: `required = max(0, 0.5*long - short)` via `POST /v5/order/amend` **qty only** + open-book confirm (worker coordination tick).
3. **Scenario A:** re-hedge fill restores 50% short → cancel obsolete Close Rest (owned `close_rest_auto_v1` only).
4. **Over-hedge** → `OVER_HEDGE` critical, block opens (no auto corrective trades).
5. **Long flat** → existing opening-order cancel batch (includes mapped `re_hedge_50`).
6. Violet overlay `re_hedge_real`, trading box fields via `build_hedge_panel_status` (`rehedge_*`).

## Tests

```bash
cd spread_recovery_hedge_short_dev/dashboard
HLM_AUDIT_READ_ONLY=1 HLM_FORBID_LIVE_EXCHANGE_WRITES=1 \
  env -u HLM_REHEDGE_EXECUTION_ENABLED -u HLM_REHEDGE_NATIVE_AMEND \
  PYTHONPATH=research_charts:.. ../.venv/bin/python -m pytest \
  research_charts/tests/test_hlm_dynamic_rehedge_v1.py -q
```

Full regression bundle (Close Rest deploy list + `test_hlm_dynamic_rehedge_v1.py`): **195 passed**, 6 failed, 8 deselected — baseline **≥190** satisfied. Failures isolated to `test_hlm_p1hegf_entry_cancel_lifecycle_v1` / `test_hlm_p1hegl_create_fast_path_e2e_v1` (wallet-balance network guard / `live_start` blocked in env; reproduce outside bundle). Re-hedge/close-rest flags unset. Log: `recovery_checkpoints/HLM_DYNAMIC_REHEDGE_CANDIDATE_20261205/files/regression_summary.txt`.

## Key modules

- `hlm_live_rehedge_*_v1.py` (gate, qty, prepare, bind, execution, qty amend, coordination, overlay, native amend)
- Hooks: `hlm_hedge_execution_v1.process_p1hfg_tick`, `hlm_live_real_worker_bridge_v1.py`
- `submit_hedge_conditional_qty_amend` on `HlmLiveRealExecutor`

## Not in scope (this candidate)

- Production activation / restart
- REAL cycle verification (operator)
- Combined BE, new worker, order-engine redesign

## Rollback

No runtime change. Revert commit on `feature/ema-touch-structure-v2`; production remains `stable-hlm-close-rest-native-amend-deployed-ready-20261205`.