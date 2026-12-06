# HLM canonical setup isolation — production deploy 20261206T1215Z

**Code:** `13f10de1` (+ cache buster `hlm-canonical-setup-isolation-v1`)  
**Prior MainPID:** `3072276` → **Post:** `3082485`  
**Exchange writes (preflight/deploy):** **0**

## Regression — PASS

**237 passed**, **9 deselected** — `files/regression_full_bundle.txt`  
Browser proof (separate): `files/browser_e2e.json` — `HLM_CANONICAL_SETUP_ISOLATION_BROWSER_VERIFIED`

**Additional deselect vs prior 230/8 bundle:** `test_canonical_setup_isolation_browser_e2e` (Playwright; name matches `browser_e2e` filter).

## Preflight — PASS

`files/exchange_readonly_snapshot.json` — DOGE **0/0**, **0** orders, no REAL/pending, no UNKNOWN reconcile, WS authenticated, no worker fault.  
`files/state_backup/` + `files/sha/backup_sha256.json`

## Activation

- **No new systemd flags**
- Canonical `dashboard.service` restart ([DASHBOARD_RESTART.md](../../../DASHBOARD_RESTART.md))
- Execution gates unchanged vs `pre_restart_hlm_env.txt`

## Post-deploy — PASS

Health **200**; gates in `post_restart_hlm_gates.txt`  
Monitor: `monitor_post_canonical_setup_isolation_deploy.txt`  
Served `research_charts.js`: rollback narrow path `if (!did)` present (`post_restart_research_charts_rollback_fn_hits.txt`)

**Tag (remote):** `stable-hlm-canonical-setup-isolation-deployed-recovery-plan-ready-20261206`

## Recovery

**No drawing/preview recovery executed.** Post-deploy inventory: `files/post_deploy_readonly/recovery_inventory.json`  
Operator table: `HLM_CANONICAL_SETUP_ISOLATION_PRODUCTION_RECOVERY_PLAN.md` (finalized section)