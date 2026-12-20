# HLM V2 TG28-C2 — REST authoritative native exit orderId bind

**Baseline:** `2904374c84b7abb4f050dd8b396defe361ffb691`  
**Pre-change recovery tag:** `recovery-pre-hlm-tg28-c2-rest-native-exit-bind-20261220T1505Z`  
**Scope:** REST open-order diff bind for native full TP/SL on `exit_legs`; flat accounting deficit scan for bound legs; WS lifecycle sync only after REST bind.

## Change summary

- `hlm_native_exit_order_binding_v1.py`: `resolve_native_full_exit_order_diff`, `bind_native_exit_rest_after_trading_stop`; WS `maybe_bind` restricted to post-REST sync.
- `hlm_live_real_exit_sync_v1.py`: REST bind hook after trading-stop leg confirm.
- `hlm_live_be_exit_operator_persist_v1.py`: REST bind inside authoritative session mutator.
- `hlm_live_real_exit_leg_v1.py`: preserve bound `order_id` across amendments when identity unchanged.
- `hlm_flat_accounting_recovery_v1.py`: include bound `exit_legs` in deficit + recovery loops.

## Rollback

Revert TG28-C2 commit; reset to `recovery-pre-hlm-tg28-c2-rest-native-exit-bind-20261220T1505Z`.

## Not in scope

Production deploy, REAL exchange orders, TG28-A reconcile changes.