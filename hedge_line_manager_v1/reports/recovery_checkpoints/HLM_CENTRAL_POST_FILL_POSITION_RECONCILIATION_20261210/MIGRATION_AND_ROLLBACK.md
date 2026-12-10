# Central post-fill position reconciliation — rollback

**Target status:** `HLM_REAL_CENTRAL_POST_FILL_POSITION_RECONCILIATION_VERIFIED`  
**Parent baseline:** `13f5f0c1` (exit order coordination)  
**Commit:** `5e0c196c`

## Added

- `dashboard/research_charts/hlm_central_post_fill_reconcile_v1.py` — REST after applied WS fills, `confirmed_position_snapshot` on REAL session
- Wiring: `hlm_live_real_worker_bridge_v1.py`, `hlm_hedge_execution_v1.py`
- Tests: `test_hlm_central_post_fill_reconcile_v1.py`

## Session fields

- `confirmed_position_snapshot` (schema `hlm_confirmed_position_snapshot_v1`)
- `opening_writes_blocked` when reconciliation pending/stale/mismatch

## Validation

```bash
cd spread_recovery_hedge_short_dev
PYTHONPATH=dashboard:spread_recovery_hedge_short_dev .venv/bin/pytest \
  dashboard/research_charts/tests/test_hlm_central_post_fill_reconcile_v1.py \
  dashboard/research_charts/tests/test_hlm_exit_order_coordination_v1.py -q
```

## Deploy

Deploy dashboard + worker together; restart worker to load bridge hook. No REAL flag or pool changes.

## Rollback

```bash
git checkout 5e0c196c^ -- \
  dashboard/research_charts/hlm_central_post_fill_reconcile_v1.py \
  dashboard/research_charts/hlm_live_real_worker_bridge_v1.py \
  dashboard/research_charts/hlm_hedge_execution_v1.py \
  dashboard/research_charts/tests/test_hlm_central_post_fill_reconcile_v1.py
rm -f dashboard/research_charts/hlm_central_post_fill_reconcile_v1.py
```

Stale `confirmed_position_snapshot` on disk is harmless after rollback (ignored by older code).