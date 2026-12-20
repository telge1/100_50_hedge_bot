# HLM V2 TG30 — native exit sync out-leg bind (stale sess_legs)

**Baseline:** `c285bf9e0e699a0bb6e9dbcfcd1218cc50502de3` (preserves Agent 2 commits `e794f953`, `c285bf9e`)  
**Pre-change recovery tag:** `recovery-pre-hlm-tg30-native-exit-sync-out-leg-bind-20261220T1815Z`

## Root cause

After `bind_native_exit_rest_after_trading_stop`, `session_doc["exit_legs"]` held `order_id` and `native_order_bound`, but `sync_dynamic_exits_to_real_exchange` merged the **pre-bind** `sess_legs` snapshot into `out["legs"]`. `merge_worker_exit_legs` then overwrote the bound session leg → `no_link_or_binding` on WS ownership.

## Correction

When bind succeeds, merge **post-bind** `session_doc["exit_legs"][leg]` into `out["legs"]` (no new persist path, guards, or retries).

## Rollback

Revert this commit; reset to `recovery-pre-hlm-tg30-native-exit-sync-out-leg-bind-20261220T1815Z`.

## Not in scope

Production deploy, production session changes, REAL orders.