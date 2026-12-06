# HLM Final Preview Sync — production deploy 20261206T1018Z

**Code:** `5bdf0512`  
**Prior MainPID:** `3041937` → **Post:** `3046598`  
**Exchange writes (preflight/deploy):** **0**

## Regression — PASS

220 passed, 8 deselected (`files/regression_full_bundle.txt`)

## Preflight — PASS

`files/exchange_readonly_snapshot.json` + `files/state_backup/`

## Activation

- **No new systemd flags**
- Canonical `dashboard.service` restart (Python + `hlm-final-preview-sync-v1` static)

## Post-deploy — PASS

Health **200**; gates in `post_restart_hlm_gates.txt` / `post_restart_hlm_process_flags.txt`  
Monitor: `monitor_post_final_preview_sync_deploy.txt`

**Tag:** `stable-hlm-final-preview-sync-deployed-ready-20261206`

## Browser Abnahme

Hard refresh → verify SYNCED, Close Rest trigger after hedge drag, qty sync unchanged.