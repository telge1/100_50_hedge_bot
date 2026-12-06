# HLM prepared drawing preview lifecycle sync — production deploy 20261206T1145Z

**Code:** `0900af21` (+ cache buster `hlm-prepared-lifecycle-sync-v1`)  
**Prior MainPID:** `3064596` → **Post:** `3072276`  
**Exchange writes (preflight/deploy):** **0**

## Regression — PASS

230 passed, 8 deselected (`files/regression_full_bundle.txt`)

## Preflight — PASS

`files/exchange_readonly_snapshot.json` — DOGE **0/0**, **0** orders, no REAL/pending, no UNKNOWN reconcile, WS authenticated, no worker fault.  
`files/state_backup/` + `files/sha/backup_sha256.json`

## Activation

- **No new systemd flags**
- Canonical `dashboard.service` restart (Python only)
- Execution gates unchanged vs `pre_restart_hlm_env.txt`

## Post-deploy — PASS

Health **200**; gates in `post_restart_hlm_gates.txt`  
Monitor: `monitor_post_prepared_lifecycle_sync_deploy.txt` (includes `hedge_cancel_position_decision` section)

**Cache busters:** `research_charts.js?v=hlm-prepared-lifecycle-sync-v1`, `hlm_hedge_manager_v1.js?v=hlm-prepared-lifecycle-sync-v1`  
**Served JS:** `rollbackHedgePreviewDragChart` present (`post_restart_research_charts_rollback_fn_hits.txt`)

**Tag:** `stable-hlm-prepared-drawing-preview-lifecycle-sync-deployed-ready-20261206`

## Browser acceptance (operator, hard refresh)

Preserve drawing IDs: `d-386e2576b5b1` (initial_long_tp), `d-6b9d95c75afa` (hedge_open_50), `d-779b91ecd15c` (hedge_close_25), `d-a08f046955cd` (re_hedge_50).