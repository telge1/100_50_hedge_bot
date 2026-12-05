# HLM_VERIFIED_HEDGE_CREATE_PATH — production deploy 20261205T1109Z

**Code:** `6a09bf47` (includes `c3740788` hedge create restore + limit_price safety)  
**Prior MainPID:** `2775728` (`abf2f238`)  
**Post-restart MainPID:** `2790180`  
**Exchange writes during preflight/deploy:** **0**

## Preflight — PASS

- `files/exchange_readonly_snapshot.json` — DOGEUSDT long/short **0 / 0**, **0** open orders
- Session idle — `ENTRY_POSITION_FLAT_RECONCILED`, `real_session_active` false, empty `order_map`
- `entry_amend_inflight` / `entry_cancel_inflight` — **false**
- Private WS — connected + authenticated; `execution_fault` **null**
- `state_backup/` + `sha/backup_sha256.json`

## Regression

- `files/regression_summary.txt` — **160 passed**, 8 deselected (mandatory H1 bundle + verified path + panel/COLS/ownership)

## Post-deploy — PASS

- `dashboard.service` **active**, `/api/health` **200**
- Listener :3000 = MainPID **2790180**
- HLM env pre/post identical (`files/hlm_env_diff.txt` empty)

**Tag:** `stable-hlm-verified-hedge-create-path-restored-deployed-20261205`