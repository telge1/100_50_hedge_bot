# HLM Close Rest % offset — production deploy 20261205T1710Z

**Code:** `27380847`  
**Rollback tags (preserved):** `stable-hlm-dynamic-rehedge-deployed-ready-20261205`, `stable-hlm-close-rest-native-amend-deployed-ready-20261205`  
**Prior MainPID:** `2855404` → **Post:** `2869139`  
**Exchange writes (preflight/deploy):** **0**

## Regression — PASS

- Bundle: **201 passed**, 8 deselected (`files/regression_full_bundle.txt`)
- Offset: **11 passed** (`files/regression_close_rest_offset_only.txt`)
- **Total: 212** regression tests green

## Preflight — PASS

`files/exchange_readonly_snapshot.json` — flat, 0 orders, WS OK  
`files/state_backup/` + SHA256

## Activation

- **No new systemd flags** — runtime gates unchanged (Re-Hedge + Close Rest + Partial TP ON)
- `systemctl --user restart dashboard.service` per `DASHBOARD_RESTART.md` (loads UI + Python `27380847`)

## Post-deploy — PASS

- Health **200**; gates in `files/post_restart_hlm_gates.txt`
- Monitor: `files/monitor_post_close_rest_offset_deploy.txt`

**Tag:** `stable-hlm-close-rest-offset-deployed-ready-20261205`

## Browser Abnahme (operator)

Preview-Sync kann `sim_drawing_id_replaced_or_added`, `action_line_count_mismatch`, `trigger_price_mismatch:hedge_open_50` melden — **keine** pauschalen Resets/Drawing-Edits durch Deploy; nur Feld „Close Rest %“ + Sync beobachten.