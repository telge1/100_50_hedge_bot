# HLM REAL Partial TP drag fix — rollback

**Target status:** `HLM_REAL_PARTIAL_TP_DRAG_ROOT_CAUSE_FIX_READY_FOR_PERSONAL_TEST`  
**Baseline before fix:** `9f543b4fec6bf5da9fe2647a457fbb63c9f33d48`

## Changed files (this fix only)

- `dashboard/research_charts/hlm_live_partial_tp_overlay_v1.py`
- `dashboard/research_charts/workspace_session.py`
- `dashboard/static/js/research/research_charts.js`
- `dashboard/static/research_trp/chart.js`
- `dashboard/research_charts/tests/test_hlm_partial_tp_native_amend_v1.py`

## Rollback

```bash
git checkout 9f543b4fec6bf5da9fe2647a457fbb63c9f33d48 -- \
  dashboard/research_charts/hlm_live_partial_tp_overlay_v1.py \
  dashboard/research_charts/workspace_session.py \
  dashboard/static/js/research/research_charts.js \
  dashboard/static/research_trp/chart.js \
  dashboard/research_charts/tests/test_hlm_partial_tp_native_amend_v1.py
```

Then operator-authorized `systemctl --user restart dashboard.service` and hard-refresh cache-busted JS.

## Deploy requirements

- Restart `dashboard.service` on :3000 (not performed automatically).
- Hard refresh research charts (bump `hlm_hedge_manager_v1.js` / `research_charts.js` cache params if needed).