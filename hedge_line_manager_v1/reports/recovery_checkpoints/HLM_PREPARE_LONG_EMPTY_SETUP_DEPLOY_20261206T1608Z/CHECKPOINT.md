# HLM PREPARE LONG empty setup — production deploy 20261206T1608Z

**Code:** `824b79c9` (cache buster `hlm-prepare-long-empty-setup-v1`)  
**Prior MainPID:** `3096738` → **Post:** `3123776`  
**Exchange writes (preflight/deploy):** **0**

## Regression — PASS

**244 passed**, **12 deselected** — `files/regression_full_bundle.txt`

Browser proof: `HLM_PREPARE_LONG_FROM_EMPTY_SETUP_BROWSER_VERIFIED` — `files/browser_e2e_pytest.txt`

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
- Cache buster + SIM prepare handler — `post_restart_prepare_long_asset_hits.txt`, `post_restart_js_cache_busters.txt` (`simEntryPrepareRequest` in served JS)
- Monitor: `monitor_post_prepare_long_empty_setup_deploy.txt`

**Tag (remote):** `stable-hlm-prepare-long-empty-setup-deployed-ready-20261206`

## Operator

**No PREPARE LONG, RESET SETUP, or START REAL executed by Cursor.**

Hard refresh `hlm-prepare-long-empty-setup-v1` before use.