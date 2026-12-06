# HLM Entry Qty + Preview Integration — production deploy 20261206T1001Z

**Code:** `d8ab3c6f`  
**Prior MainPID:** `2869139` → **Post:** `3041937` (incl. chart cache-buster reload)  
**Exchange writes (preflight/deploy):** **0**

## Regression — PASS

219 passed, 8 deselected (`files/regression_full_bundle.txt`)

## Preflight — PASS

`files/exchange_readonly_snapshot.json`

## Activation

- **No new systemd flags**
- Canonical restart `dashboard.service` — loads Python + static `hlm-entry-qty-sync-v1`

## Post-deploy — PASS

- Health **200**; gates in `files/post_restart_hlm_gates.txt` / `post_restart_hlm_process_flags.txt`
- Live monitor: `files/monitor_post_entry_qty_preview_deploy.txt`

**Tag:** `stable-hlm-entry-qty-preview-sync-deployed-ready-20261206`

## Browser Abnahme

Hard refresh → verify qty sync, Close Rest trigger, Re-Hedge box/violet, sync status (STALE should clear after successful canonical sync when chart matches preview).