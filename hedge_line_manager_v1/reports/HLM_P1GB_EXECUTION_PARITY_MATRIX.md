# HLM P1G-B — Central Order Execution Parity Matrix

**Engine:** `order_engine.CentralOrderOperations` (identical to Bybit Order Execution Lab)  
**OM:** `fixed_cycle_hedge_bot.order_manager.BybitOrderManager` via `hlm_canonical_order_manager_v1`  
**HLM bridge:** `hlm_central_order_ops_bridge_v1` → `hlm_live_real_execution_v1.HlmLiveRealExecutor`

## Personal REAL references (user mainnet)

| Ref | Lab action | CentralOrderOperations | Canonical OM | Endpoint | User evidence |
|-----|------------|------------------------|--------------|----------|---------------|
| A | Long Limit GTC | `long_limit_gtc` | `place_limit_order` → `_post` | POST /v5/order/create | retCode 0, order New, 400 @ 0.05363, orderLinkId `l:aebb55eb:1578aa` |
| B | Long Market | `long_market_open` | `place_market_order` | POST /v5/order/create | retCode 0, Long 400 idx1 avg ~0.05535, IOC, orderLinkId `l:2d72a1f7:740f7f` |
| C | Short Stop Market | `short_stop_market_conditional` | `_post` | POST /v5/order/create | Lab P6B/P7C (triggerDirection 2, idx 2) |

HLM uses **setup-scoped** `orderLinkId` (`h:…` / `hlm-setup:…`) from preview — not lab `l:…` prefixes.

## HLM path map

| Domain | HLM caller | CentralOrderOperations | HTTP | Response handling |
|--------|------------|------------------------|------|-------------------|
| Main long limit | `execute_start` → `submit_prepared_order` | `long_limit_gtc` | /v5/order/create | `ExchangeCallResult` → terminal poll → `classify_entry_submit` |
| Main long market | same | `long_market_open` | /v5/order/create | same |
| Initial / re-hedge stop | deferred / `submit_prepared_order` | `short_stop_market_conditional` | /v5/order/create | `_post` body = Lab C shape |
| Reduce-only close | `submit_dl007_remainder_close` | `reduce_only_market_close` | /v5/order/create | same |
| Full TP/SL exits | `submit_trading_stop_prep` | `set_full_tp_sl` | /v5/position/trading-stop | exchange_success bit |
| Partial TP/SL | exit sync / drag | `set_*_partial*` | /v5/position/trading-stop | dispatcher by `tpslMode` + leg |
| Cancel | `cancel_setup_order` | `cancel_order` | /v5/order/cancel | terminal wait |
| Reconcile | `reconcile_positions` | (read-only OM) | GET positions | no writes |

## Lifecycle guards (P1G-B)

| Rule | Implementation |
|------|----------------|
| Limit: no live session on ACK only | `entry_allows_live_session(..., entry_type="Limit")` requires `ORDER_CONFIRMED` |
| Market: ACK acceptable | `EXCHANGE_ACCEPTED` allowed when entry_type Market |
| No hedge on SIM fill | unchanged — exchange snapshot only |
| No hedge on entry ACK alone | `entry_allows_dependent_orders` → `ORDER_CONFIRMED` or exchange long qty > 0 |
| No duplicate START | session serialization + order map |

## Transport tests

`test_hlm_p1gb_central_order_parity_v1.py` intercepts `BybitOrderManager._post` / place_* and asserts serialized JSON fields match Lab builders (no live Bybit).

## Integrations corrected in P1G-B

1. HLM submit/cancel/exit/DL-007 → **CentralOrderOperations** (was direct OM calls).
2. Short hedge conditional → **`short_stop_market_conditional`** (`_post`), not `place_limit_order` with trigger.
3. Limit entry session gating → fill-confirmed before `real_session_active`.
4. Test OM subclasses recognized as canonical (`isinstance(BybitOrderManager)`).