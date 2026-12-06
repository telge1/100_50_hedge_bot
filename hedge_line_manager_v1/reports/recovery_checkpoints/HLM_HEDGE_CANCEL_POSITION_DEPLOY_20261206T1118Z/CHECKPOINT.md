# HLM hedge cancel position confirmation — production deploy 20261206T1118Z

**Code:** `c561deab` (+ deploy monitoring append)  
**Prior MainPID:** `3046598` → **Post:** `3064596`  
**Exchange writes (preflight/deploy):** **0**

## Regression — PASS

228 passed, 8 deselected (`files/regression_full_bundle.txt`)

## Preflight — PASS

`files/exchange_readonly_snapshot.json` — DOGE **0/0**, **0** orders, no REAL/pending, no UNKNOWN reconcile, WS authenticated, no worker fault.  
`files/state_backup/` + `files/sha/backup_sha256.json`

## Activation

- **No new systemd flags**
- Canonical `dashboard.service` restart (Python only)

## Post-deploy — PASS

Health **200**; gates in `post_restart_hlm_gates.txt` / `post_restart_hlm_process_flags.txt`  
Monitor: `monitor_post_hedge_cancel_position_deploy.txt` (includes `hedge_cancel_position_decision` audit section)

**Tag:** `stable-hlm-hedge-cancel-position-confirmation-deployed-ready-20261206`