# HLM hedge close 25% drag recovery — production deploy 20261206

**Code (deployed):** `49ac89f6` · Scalar sync preserved **`a6b67d2a`**  
**Prior MainPID:** `3157530` → **Post:** `3185124`  
**Exchange writes (preflight/deploy):** **0**

## Regression — PASS

**247 passed**, **13 deselected** — `files/regression_full_bundle.txt`

Browser: `files/browser_e2e_pytest.txt`

## Preflight — PASS

`files/exchange_readonly_snapshot_post.json` — flat DOGE, **0** orders, worker/WS OK.  
`files/state_backup/` + `files/sha/backup_sha256.json`

## Activation

- Canonical `dashboard.service` restart (template cache buster)
- HLM env unchanged (`pre_post_hlm_env.diff` empty)
- Ports **3001/3002** unchanged

## Post-deploy — PASS

- Health **200** — `post_restart_health_code.txt`
- Listener PID **3185124** — `post_restart_listen_3000.txt`
- Template busters — `post_restart_template_cache_buster.txt`
- Served `research_charts.js` recovery symbols — `post_restart_research_charts_asset_hits.txt`
- Served `hlm_hedge_manager_v1.js` scalar sync — `post_restart_scalar_sync_asset_hits.txt`

**Tag (remote):** `stable-hlm-hedge-close-25-drag-recovery-deployed-ready-20261206` → **`49ac89f6`**

## Operator

No PREPARE LONG, RESET SETUP, Assign, Drag, or START REAL executed by Cursor on production.

Hard refresh `hlm-hedge-close-25-drag-recovery-20261206` before personal orange-line drag acceptance.