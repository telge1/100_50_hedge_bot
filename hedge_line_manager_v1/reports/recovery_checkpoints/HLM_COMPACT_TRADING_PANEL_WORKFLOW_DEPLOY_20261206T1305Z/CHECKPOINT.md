# HLM compact trading panel workflow — production deploy 20261206T1305Z

**Code:** `94670a34` (cache buster `hlm-compact-trading-panel-workflow-v1`)  
**Prior MainPID:** `3086863` → **Post:** `3096738`  
**Exchange writes (preflight/deploy):** **0**

## Regression — PASS

**242 passed**, **11 deselected** — `files/regression_full_bundle.txt`

Browser proof (candidate): `HLM_COMPACT_TRADING_PANEL_WORKFLOW_VERIFIED` — commit `94670a34`

## Preflight — PASS

`files/exchange_readonly_snapshot.json` — DOGE **0/0**, **0** orders, no REAL/pending, no UNKNOWN reconcile, WS authenticated, no worker fault.  
`files/state_backup/` + `files/sha/backup_sha256.json`

## Activation

- **No new systemd flags**
- Canonical `dashboard.service` restart ([DASHBOARD_RESTART.md](../../../DASHBOARD_RESTART.md))
- Execution gates unchanged (`pre_restart_hlm_env.txt` ≡ `post_restart_hlm_env.txt`, empty `pre_post_hlm_env.diff`)

## Post-deploy — PASS

- Health **200** — `post_restart_health_code.txt`
- Worker / WS — `post_restart_worker_check.txt`
- Gates — `post_restart_hlm_gates.txt`
- Cache buster + PREPARE LONG / RESET SETUP — `post_restart_compact_panel_asset_hits.txt`, `post_restart_js_cache_busters.txt`
- Monitor: `monitor_post_compact_panel_workflow_deploy.txt`

**Tag (remote):** `stable-hlm-compact-trading-panel-workflow-deployed-ready-20261206`

## Operator

**No PREPARE LONG or RESET SETUP executed by Cursor.**

Hard refresh `hlm-compact-trading-panel-workflow-v1` before use.