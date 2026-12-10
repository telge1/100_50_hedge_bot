# HLM_REAL_BE_EXECUTION_AUTHORIZATION_AND_TRADE_CLOSURE — migration and rollback

**Target:** `HLM_REAL_BE_EXECUTION_AUTHORIZATION_AND_TRADE_CLOSURE_VERIFIED`  
**Baseline parent:** `c5a31c0d` (dynamic BE exit lifecycle)

## Root cause (authorization)

Dynamic BE worker sync was gated by `hedge_worker_legacy_dependent_writes_allowed()`, which is **intentionally False** under production `HLM_HEDGE_EXECUTION_SCOPE=initial_p1hfg`. That gate covers deferred lines and other legacy dependents—not a canonical path for trading-stop BE exits.

## Fix (canonical path)

- New coordinator actions: `DYNAMIC_BE_EXIT_SYNC`, `TRADE_EXIT_ORDER_CLEANUP`, `DL007_SHORT_REMAINDER`, `CLOSE_REST_QTY_AMEND`.
- `hlm_live_real_dynamic_be_authorization_v1.py` — coordinator + confirmed-snapshot gating without enabling legacy blanket writes.
- Worker bridge uses `dynamic_be_exit_worker_writes_authorized()` instead of `_legacy_ok()` for BE sync only.
- `hlm_live_full_trade_closure_v1.py` — long-flat remainder, short-flat binding, both-flat cleanup.
- `hlm_exit_sync_v1.py` — initial placement uses direct trading-stop build (no bogus cancel/replace without order id).
- Close-rest qty resize uses coordinator allow-list; remainder apply does not mark setup completed while short remains.

## Rollback

```bash
git revert <THIS_COMMIT_SHA> --no-edit
```

## Validation

```bash
PYTHONPATH=dashboard:spread_recovery_hedge_short_dev .venv/bin/pytest \
  dashboard/research_charts/tests/test_hlm_real_be_execution_authorization_trade_closure_v1.py \
  dashboard/research_charts/tests/test_hlm_live_real_dynamic_be_exit_lifecycle_v1.py \
  dashboard/research_charts/tests/test_hlm_central_post_fill_reconcile_v1.py \
  dashboard/research_charts/tests/test_hlm_exit_order_coordination_v1.py \
  dashboard/research_charts/tests/test_hlm_dynamic_rehedge_v1.py -q
```

## Deployment requirements

- Deploy code commit only.
- Production should run with `HLM_TRADE_COORDINATOR_ENFORCEMENT=1` when coordinator staging is desired; BE sync evaluates coordinator allow-list even when enforcement is off.
- No change to `HLM_HEDGE_EXECUTION_SCOPE`, REAL flags, or pool runtime in this milestone.