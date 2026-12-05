# HLM — Automatic Close Rest V1 with native amend (candidate)

**Status:** `HLM_AUTOMATIC_CLOSE_REST_NATIVE_AMEND_CANDIDATE_READY`  
**Baseline tag:** `stable-hlm-real-execution-lifecycle-20261205` (`1c16683a`)  
**Date:** 2026-12-05

## Summary

Adds **automatic Close Rest** after confirmed partial TP fill using existing `CentralOrderOperations` / `order_engine` conditional create (`POST /v5/order/create`, Buy stop market, `positionIdx` 2, `reduceOnly`, `closeOnTrigger`, rising trigger). Optional **native trigger amend** on turquoise REAL overlay drag (same amend path as hedge/partial TP).

**Default production behaviour unchanged** — both gates **OFF** until operator enables drop-ins.

## Gates (default OFF)

| Variable | Default | Purpose |
|----------|---------|---------|
| `HLM_CLOSE_REST_EXECUTION_ENABLED` | unset / 0 | Automatic create after partial TP fill |
| `HLM_CLOSE_REST_NATIVE_AMEND` | unset / 0 | Draggable turquoise line + `/v5/order/amend` on release |

**Preserved:** `HLM_PARTIAL_TP_NATIVE_AMEND=1` on production (unchanged).  
**Not enabled:** Re-hedge execution, Combined BE, manual deferred `hedge_close_rest` submit (`initial_p1hfg` scope).

## Behaviour

1. After **confirmed partial TP fill** (`hedge_close_25_fill_confirmed` + `first_tp_done` / worker fill) and **remaining short** &lt; 50% long target:
   - Qty = actual remaining short (rounded to step).
   - Initial trigger = **confirmed hedge entry × 0.997** (tick-rounded), unless operator already amended (`close_rest_manual_trigger`).
   - Rising trigger (`triggerDirection` 1); **blocks** if last price already crossed (no market fallback).
   - **One** create per cycle (`close_rest_create_locked` + lifecycle state + `order_map` ref `close_rest_auto_v1`).
2. **Turquoise** overlay `hedge_close_rest_real` — label `CLOSE REST`, bound qty/trigger/status.
3. **Native amend** (when `HLM_CLOSE_REST_NATIVE_AMEND=1`): mousemove = UI only; release = one `triggerPrice` amend, rollback on reject/unknown.
4. **Close Rest fill:** when short → 0 with active close rest → `CLOSE_REST_FILLED`; long untouched.

## Order engine

- New payload: `short_close_buy_stop_market_conditional` → `CentralOrderOperations.short_close_buy_stop_market_conditional`
- Dispatch: `hlm_central_order_ops_bridge_v1.dispatch_prepared_order` (Buy + idx 2 + reduceOnly)
- Confirm: `hlm_live_hedge_conditional_confirm_v1` extended for reduce-only buy stop body

## Tests (no exchange writes)

```bash
cd spread_recovery_hedge_short_dev
HLM_AUDIT_READ_ONLY=1 HLM_FORBID_LIVE_EXCHANGE_WRITES=1 \
  .venv/bin/python -m pytest dashboard/research_charts/tests/test_hlm_automatic_close_rest_v1.py -q
```

Also run existing partial-TP / P1HFG suites before production arm.

## Production enable (after personal approval — not done in this change)

1. Flat preflight 0/0.
2. Add drop-in e.g. `hlm-close-rest-execution.conf` with `HLM_CLOSE_REST_EXECUTION_ENABLED=1` (and later `HLM_CLOSE_REST_NATIVE_AMEND=1`).
3. `systemctl --user daemon-reload && systemctl --user restart dashboard.service` per `DASHBOARD_RESTART.md`.
4. One REAL cycle: partial TP fill → single Close Rest create → optional turquoise drag amend.

## Files (core)

- `order_engine/payload_builders.py`, `order_engine/operations_v1.py`
- `dashboard/research_charts/hlm_live_close_rest_*.py`
- `dashboard/research_charts/hlm_hedge_execution_v1.py` (worker hook)
- `dashboard/research_charts/tests/test_hlm_automatic_close_rest_v1.py`