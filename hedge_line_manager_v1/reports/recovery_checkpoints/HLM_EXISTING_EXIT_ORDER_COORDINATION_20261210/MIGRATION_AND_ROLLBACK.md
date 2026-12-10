# Existing exit order coordination — migration & rollback

**Target status:** `HLM_EXISTING_EXIT_ORDER_COORDINATION_VERIFIED`  
**Commit:** `421f0ae4`  
**Parent baseline:** `888f93fd` (partial TP reuse)  
**Scope:** Partial TP ↔ Close Rest ↔ Re-Hedge sibling coordination only (no new order types).

## Root cause corrections

| Gap | Fix |
|-----|-----|
| `short_qty <= 0` while Close Rest `ACTIVE` marked `CLOSE_REST_FILLED` without exchange fill | Removed fake fill in `process_automatic_close_rest_v1`; `process_exit_order_coordination_v1` cancels obsolete Close Rest on confirmed Partial TP fill |
| Close Rest cancel on re-hedge / Partial TP path stored as `FILLED` | `CLOSE_REST_CANCELLED` lifecycle state; `execute_close_rest_cancel_for_rehedge` and coordination `_mark_close_rest_cancelled` |
| Close Rest fill left stale Partial TP binding | `cancel_obsolete_partial_tp_sibling` + `cancel_obsolete_partial_tp` on real executor |
| Full hedge restored with stale reuse Partial TP | Coordination tick cancels obsolete PT when short ≥ 50% target and CR still active |
| Close Rest qty drift after partial exposure change | `reconcile_active_close_rest_qty` via existing qty amend hook |

## Lifecycle fields (persisted via `merge_lifecycle` whitelist)

- `close_rest_superseded_by_partial_tp` / `close_rest_superseded_by_rehedge`
- `close_rest_cancel_pending` / `partial_tp_clear_pending`
- `exit_coord_blockers` / `opening_writes_blocked` (blocks further opens until cancel/reconcile resolves)

## Trace events (`stage=worker`)

`exit_coord_partial_tp_fill`, `exit_coord_close_rest_obsolete`, `exit_coord_close_rest_cancel_confirmed|_failed`, `exit_coord_partial_tp_cancel_*`, `exit_coord_close_rest_qty_resize`, `exit_coord_rehedge_qty_amend`

## Validation (focused, no exchange writes)

```bash
cd spread_recovery_hedge_short_dev
PYTHONPATH=dashboard:spread_recovery_hedge_short_dev \
  .venv/bin/pytest \
  dashboard/research_charts/tests/test_hlm_exit_order_coordination_v1.py \
  dashboard/research_charts/tests/test_hlm_partial_tp_reuse_v1.py \
  dashboard/research_charts/tests/test_hlm_automatic_close_rest_v1.py -q
```

## Deployment requirements

1. Deploy dashboard + worker code together (orchestration in `hlm_hedge_execution_v1`, bridge in `hlm_live_real_worker_bridge_v1`).
2. **No** REAL flag / pool / frozen-runtime changes required.
3. Restart dashboard + HLM worker after deploy so coordination hooks load.
4. Personal test: confirm trace lines above on Partial TP-first, Close-Rest-first, and Re-Hedge-first paths.

## Rollback

```bash
git checkout 421f0ae4^ -- \
  dashboard/research_charts/hlm_live_exit_order_coordination_v1.py \
  dashboard/research_charts/hlm_hedge_execution_v1.py \
  dashboard/research_charts/hlm_live_close_rest_execution_v1.py \
  dashboard/research_charts/hlm_live_rehedge_coordination_v1.py \
  dashboard/research_charts/hlm_live_real_execution_v1.py \
  dashboard/research_charts/hlm_live_real_worker_bridge_v1.py \
  dashboard/research_charts/hlm_hedge_lifecycle_v1.py \
  fixed_cycle_hedge_bot/order_manager.py \
  dashboard/research_charts/tests/test_hlm_exit_order_coordination_v1.py
```

Remove coordination module if rolling back entirely:

```bash
rm -f dashboard/research_charts/hlm_live_exit_order_coordination_v1.py
```

Restart `dashboard.service` and HLM worker; no session JSON migration required (new lifecycle keys are optional and ignored by older code).

## Remaining limitations

- Partial TP cancel uses conditional `cancel_setup_order` and/or `clear_short_take_profit` (position partial TP); orders without mappable `order_id` rely on trading-stop clear + open-order reconciliation.
- Close Rest qty resize requires an active amend hook on the conditional Close Rest order.
- `test_hlm_dynamic_rehedge_v1` qty-amend cases still require full trade-coordinator session fixture (pre-existing at `888f93fd`).