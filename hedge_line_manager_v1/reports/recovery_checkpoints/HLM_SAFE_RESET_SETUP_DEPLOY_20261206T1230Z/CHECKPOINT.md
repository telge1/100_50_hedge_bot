# HLM safe RESET SETUP — production deploy 20261206T1230Z

**Code:** `115cf664` (cache buster `hlm-safe-reset-setup-v1`)  
**Prior MainPID:** `3082485` → **Post:** `3086863`  
**Exchange writes (preflight/deploy):** **0**

## Regression

| Run | Result |
|-----|--------|
| Candidate (accepted) | **241 passed**, **10 deselected** — `files/regression_candidate_241_pass.txt` |
| Deploy bundle re-run | **240 passed**, **10 deselected**, **1 failed** — `files/regression_full_bundle.txt` |

Failed: `test_assess_gate_fails_closed_in_isolated_test_env` — production exchange flat at deploy time; `assess_safe_reset_flat_gate` live read returns `ok: true` in pytest (environment coupling, not deploy regression).

Browser proof (candidate): `files/browser_e2e.json` — `HLM_SAFE_RESET_SETUP_BROWSER_VERIFIED`

## Preflight — PASS

`files/exchange_readonly_snapshot.json` — DOGE **0/0**, **0** orders, no REAL/pending, no UNKNOWN reconcile, WS authenticated, no worker fault.  
`files/state_backup/` + `files/sha/backup_sha256.json`

## Activation

- **No new systemd flags**
- Canonical `dashboard.service` restart ([DASHBOARD_RESTART.md](../../../DASHBOARD_RESTART.md))
- Execution gates unchanged (`pre_restart_hlm_env.txt` ≡ `post_restart_hlm_env.txt`)

## Post-deploy — PASS

- Health **200** — `post_restart_health_code.txt`
- Gates — `post_restart_hlm_gates.txt`
- Cache buster `hlm-safe-reset-setup-v1` — template + served `hlm_hedge_manager_v1.js` (`post_restart_js_cache_busters.txt`)
- RESET SETUP UI + API path — `post_restart_safe_reset_asset_hits.txt`
- Monitor: `monitor_post_safe_reset_setup_deploy.txt`

**Tag (pending push):** `stable-hlm-safe-reset-setup-deployed-ready-20261206`

## Operator

**No productive RESET SETUP executed by Cursor.**

After hard refresh: confirm flat → **RESET SETUP** in browser → redraw all lines → prepare/sync before START. Do not restore old drawing IDs or trigger prices.