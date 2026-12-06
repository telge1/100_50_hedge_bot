# HLM baseline restoration — production deploy 20261206T1808Z

**Code (deployed):** `a6b67d2a` (`hlm-baseline-restoration-scalar-sync-20261206`)  
**Stack:** baseline docs `1c16683a` · backend recovery `3606c161` · operator workflow `a8f80c80` · scalar sync `a6b67d2a`  
**Prior MainPID:** `3123776` → **Post:** `3157530`  
**Exchange writes (preflight/deploy):** **0**

## Regression — PASS

**246 passed**, **13 deselected** — `files/regression_full_bundle.txt`

Browser: `HLM_BASELINE_OPERATOR_SCALAR_SYNC_VERIFIED` — `files/browser_e2e_pytest.txt`

## Preflight — PASS

`files/exchange_readonly_snapshot.json` — DOGE flat **0/0**, **0** open orders, no REAL/pending on disk, no UNKNOWN reconcile, worker online, private WS authenticated.  
`files/state_backup/` + `files/sha/backup_sha256.json`

## Activation

- **No new systemd flags**
- Canonical `dashboard.service` restart ([DASHBOARD_RESTART.md](../../../../DASHBOARD_RESTART.md))
- HLM env unchanged (`pre_restart_hlm_env.txt` ≡ `post_restart_hlm_env.txt`, empty `pre_post_hlm_env.diff`)
- Ports **3001/3002/3003** unchanged (`ports_3001_3003.diff` empty)

## Post-deploy — PASS

- Health **200** — `post_restart_health_code.txt`
- Listener PID **3157530** — `post_restart_listen_3000.txt`
- Worker / WS — `post_restart_worker_check.txt`
- Gates — `post_restart_hlm_gates.txt`
- Served JS — `post_restart_scalar_sync_asset_hits.txt` (`entryFieldsDriftFromStrategy`, `_hlmCanonicalSyncChain`, `runCanonicalLiveSyncWorker`)
- Template cache buster — `post_restart_template_cache_buster.txt`
- Monitor: `monitor_post_baseline_restoration_deploy.txt`

**Tag (remote):** `stable-hlm-baseline-restoration-deployed-ready-20261206` → **`a6b67d2a`**

**Unchanged:** `stable-hlm-real-execution-lifecycle-20261205` (baseline tag `1c16683a` lineage)

## Operator

**No PREPARE LONG, RESET SETUP, Assign, Drag, or START REAL executed by Cursor on production.**

Hard refresh `hlm-baseline-restoration-scalar-sync-20261206` before personal browser acceptance.