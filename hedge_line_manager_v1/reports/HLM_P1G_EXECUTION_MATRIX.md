# HLM P1G — REAL Execution Matrix (Central Engine)

**Baseline:** P1F `e3cc40f5` · **Target tag:** `HLM_CENTRAL_ENGINE_P1G_CANONICAL_REAL_EXECUTION_READY_BROWSER_PENDING`  
**Root cause (P1F):** `build_order_manager()` → legacy `core.bybit_order_manager.BybitOrderManager` (no `place_limit_order`).

## Factory (P1G fix)

| Step | Component | Result |
|------|-----------|--------|
| Credentials | `orders_hlm_dev` → `load_settings()` | Unchanged account/keys |
| OM class | `order_engine.canonical.BybitOrderManager` | `fixed_cycle_hedge_bot.order_manager` |
| HLM loader | `hlm_canonical_order_manager_v1.load_canonical_order_manager` | Replaces `credentials.build_order_manager` in REAL executor only |

## Capability preflight

| Check | Blocker code | When |
|-------|--------------|------|
| Canonical class | `CANONICAL_ORDER_MANAGER_CLASS_MISMATCH` | Legacy vendor OM loaded |
| Methods | `CANONICAL_ORDER_MANAGER_METHODS_MISSING` | Required method absent |
| Symbol guard | `HLM_SYMBOL_GUARD_PATH_MISSING` | Only if `HLM_REQUIRE_SYMBOL_GUARD=1` |

Preflight attached on preview finalize (`canonical_execution_preflight`).

## Function matrix

| HLM function | HLM path | Central / OM method | OM class (P1G) | Lab proof | Gap (pre-P1G) |
|--------------|----------|---------------------|----------------|-----------|---------------|
| Main Long Limit | `prepare_main_long_open` → `submit_prepared_order` | `place_limit_order(OrderPayload)` | Canonical | Action A | Legacy OM → no call |
| Main Long Market | same | `place_market_order` | Canonical | Action B | Legacy OM |
| Initial Short Stop Market | conditional prep → `submit_prepared_order` (trigger branch) | `place_limit_order` w/ trigger | Canonical | Action C | Legacy OM |
| Re-Hedge Stop Market | deferred submit | same as conditional | Canonical | Action H | Legacy OM |
| Cancel entry/hedge | `cancel_setup_order` | `cancel_order` | Canonical | Action J | Legacy lacks `cancel_order_by_link` (optional — use orderId) |
| Cancel/Replace exits | `execute_exit_drag` → `submit_trading_stop_prep` | `set_full_position_trading_stop` | Canonical | D, P | Legacy OM different API |
| Full Long TP / Short SL | exit trading stop prep | `set_full_position_trading_stop` | Canonical | D, P, Q, R | Legacy partial APIs only |
| Partial TP/SL Market/Limit | exit modules (deferred) | `set_*_partial*` on canonical OM | Canonical | S, T, U, V | Not via vendor OM |
| Reduce-only close | `submit_dl007_remainder_close` | `place_reduce_market_order` or `place_market_order(reduce_only)` | Canonical | G, K, L | Legacy OM |
| Amend | exit cancel/replace (if used) | `_post` amend | Canonical | I | — |
| Position reconcile (START) | `reconcile_positions` | `fetch_positions` (canonical) / `fetch_positions_direct` (legacy) | Canonical | readonly tests | — |

Transport: canonical `BybitOrderManager._post` → `POST /v5/order/create` or `POST /v5/position/trading-stop`.

## Expected Variant A Limit (DOGEUSDT 400 @ 0.05419)

```json
{
  "category": "linear",
  "symbol": "DOGEUSDT",
  "side": "Buy",
  "orderType": "Limit",
  "qty": "400",
  "price": "0.05419",
  "positionIdx": 1,
  "timeInForce": "GTC",
  "orderLinkId": "<compact h:… via setup_order_link_id>"
}
```

## Symbol guard (`no_guard_path`)

- **Meaning:** `write_guard_symbol` could not persist `hlm_active_live_symbols.json` because no env path was set.
- **Impact:** Other bots’ safety cancel sweeps may not preserve HLM `orderLinkId` orders; **does not block** order submit by itself.
- **P1G:** On REAL START, `HLM_LIVE_REAL_EXEC_DATA_DIR` is set from default `resolve_real_exec_dir()` so guard file is written under `user_data/hlm_live_real_exec_v1/`.
- **Strict mode:** `HLM_REQUIRE_SYMBOL_GUARD=1` adds blocker `HLM_SYMBOL_GUARD_PATH_MISSING`.

## UI / API (P1G)

- Variant A: browser `confirm()` before POST `/api/research/hlm/live/start`.
- API: `success` / `exchange_success` align with `ok && real_session_active` (not HTTP 200 alone).
- Server: `user_confirmed_real_start` required (unless Variant B adopt flow).

## References

- `bybit_order_execution_lab/docs/P6_ORDER_ENGINE_AUDIT.md`
- `bybit_order_execution_lab/docs/REAL_ORDER_VERIFICATION_MATRIX.md`
- `order_engine/operations_v1.py` (`CentralOrderOperations`)