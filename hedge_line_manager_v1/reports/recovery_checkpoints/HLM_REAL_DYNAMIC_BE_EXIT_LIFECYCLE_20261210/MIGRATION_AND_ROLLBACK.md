# HLM_REAL_DYNAMIC_BE_EXIT_LIFECYCLE — migration and rollback

**Target:** `HLM_REAL_DYNAMIC_BE_EXIT_LIFECYCLE_VERIFIED`  
**Baseline parent:** `92ef562d` (central post-fill REST reconciliation)

## What changed

- `hlm_live_real_exit_lifecycle_v1.py` — REAL BE exit planning, manual override binding, revision gating, fill-driven override reset.
- `hlm_live_real_exit_sync_v1.py` — passes `exit_levels`, skips redundant amends, cancels obsolete short SL when short flat.
- `hlm_live_real_worker_bridge_v1.py` — wires lifecycle planner, persists `applied_exit_revision`, reconcile-driven override reset, dynamic arm on fills.
- `hlm_live_real_session_v1.py` — manual drag persists override only after exchange-accepted amend.
- `hlm_live_real_execution_v1.py` — `clear_obsolete_short_sl` for short-flat BE lifecycle.
- `hlm_central_post_fill_reconcile_v1.py` — retries pending/stale REST reconcile on worker ticks without new fills.
- Tests: `test_hlm_live_real_dynamic_be_exit_lifecycle_v1.py`.

## Rollback

```bash
cd /home/telgenbuescher/projects/spread_recovery_hedge_short_dev
git revert <THIS_COMMIT_SHA> --no-edit
```

Or checkout baseline:

```bash
git checkout 92ef562d -- \
  dashboard/research_charts/hlm_live_real_exit_lifecycle_v1.py \
  dashboard/research_charts/hlm_live_real_exit_sync_v1.py \
  dashboard/research_charts/hlm_live_real_worker_bridge_v1.py \
  dashboard/research_charts/hlm_live_real_session_v1.py \
  dashboard/research_charts/hlm_live_real_execution_v1.py \
  dashboard/research_charts/hlm_central_post_fill_reconcile_v1.py \
  dashboard/research_charts/tests/test_hlm_live_real_dynamic_be_exit_lifecycle_v1.py
rm -rf hedge_line_manager_v1/reports/recovery_checkpoints/HLM_REAL_DYNAMIC_BE_EXIT_LIFECYCLE_20261210
```

No REAL flags, pool, or deployment changes.

## Validation

```bash
PYTHONPATH=dashboard:spread_recovery_hedge_short_dev .venv/bin/pytest \
  dashboard/research_charts/tests/test_hlm_live_real_dynamic_be_exit_lifecycle_v1.py \
  dashboard/research_charts/tests/test_hlm_central_post_fill_reconcile_v1.py -q
```

## Known blockers (unchanged)

- **Production automatic BE writes:** `hedge_worker_legacy_dependent_writes_allowed()` is `False` when `HLM_HEDGE_EXECUTION_SCOPE=initial_p1hfg` (default when hedge execution enabled). Dynamic exit sync in the worker remains gated behind this flag; no new scope flags were added.
- **Close Rest qty amend:** coordinator hook still limited; sibling cancel works, quantity amend path not fully wired (per `13f5f0c1`).
- **Partial TP trading-stop clear:** `cancel_obsolete_partial_tp` uses conditional cancel + `clear_short_take_profit`; persistent partial-TP field edge cases may still need REST confirmation loops.