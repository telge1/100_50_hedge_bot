# Rollback — HLM tg8 OM TypeError fix

**Restore status:** `HLM_TG8_REAL_BE_EXECUTION_PATH_VERIFIED` (code) on parent `b4772c65`  
**Remove status:** `HLM_TG8_COMPLETE_FIX_COMMITTED_READY_FOR_DEPLOYMENT`

## Revert fix commit

```bash
cd /home/telgenbuescher/projects/spread_recovery_hedge_short_dev
git revert --no-edit "$(cat hedge_line_manager_v1/reports/recovery_checkpoints/HLM_TG8_COMPLETE_FIX_COMMITTED_20261210T1715Z/post_commit_head.txt)"
```

Or revert by SHA:

```bash
git revert --no-edit <TG8_OM_FIX_COMMIT_SHA>
```

## Files in functional commit

- `fixed_cycle_hedge_bot/order_manager.py`
- `dashboard/research_charts/tests/fixtures/tg8_be_fault_session_v1.json`
- `dashboard/research_charts/tests/test_hlm_tg8_real_be_execution_path_v1.py`
- `hedge_line_manager_v1/reports/recovery_checkpoints/HLM_TG8_COMPLETE_FIX_COMMITTED_20261210T1715Z/`
- `hedge_line_manager_v1/reports/recovery_checkpoints/HLM_TG8_REAL_BE_EXECUTION_PATH_VERIFIED_20261210T1700Z/EXECUTION_PATH_REPORT.md`

## Deploy note

Restart dashboard/worker after rollback so canonical `BybitOrderManager` reloads. BE sync will again raise `TypeError` on string TP/SL from HLM prep if only `b4772c65` is deployed without this OM patch.