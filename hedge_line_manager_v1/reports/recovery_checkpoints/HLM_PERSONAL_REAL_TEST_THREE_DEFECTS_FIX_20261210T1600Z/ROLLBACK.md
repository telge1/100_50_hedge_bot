# Rollback — HLM personal REAL test three defects fix

**Target status:** `HLM_PERSONAL_REAL_TEST_THREE_DEFECTS_FIX_READY_FOR_PERSONAL_TEST`

## Revert commit

```bash
cd /home/telgenbuescher/projects/spread_recovery_hedge_short_dev
git revert --no-edit <FIX_COMMIT_SHA>
```

## Files touched (functional)

- `dashboard/research_charts/hlm_live_entry_fill_authority_v1.py` (new)
- `dashboard/research_charts/hlm_live_entry_overlay_v1.py`
- `dashboard/research_charts/hlm_live_flat_position_reconcile_v1.py`
- `dashboard/research_charts/hlm_live_preview_sync_v1.py`
- `dashboard/research_charts/hlm_live_real_dynamic_be_authorization_v1.py`
- `dashboard/research_charts/hlm_live_real_exit_sync_v1.py`
- `dashboard/research_charts/hlm_live_real_worker_bridge_v1.py`
- `dashboard/research_charts/hlm_live_real_status_v1.py`
- Tests: `test_hlm_personal_tg8_three_defects_fix_v1.py`, `test_hlm_personal_tg8_be_typeerror_repro_v1.py`

## Deploy note

Dashboard/worker restart required after deploy so Python modules reload. No REAL flag or exchange write changes in this patch.