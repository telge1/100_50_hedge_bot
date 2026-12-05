# HLM_FAST_HEDGE_DISPATCH — production deploy 2026-12-05T1020Z

**Code:** `abf2f238`  
**Prior MainPID:** `2756339`  
**Post-restart MainPID:** `2775728`  
**Exchange writes during preflight/deploy:** **0**

## Preflight

- `files/exchange_readonly_snapshot.json` — DOGEUSDT **0/0**, **0** open orders
- Session idle — `ENTRY_POSITION_FLAT_RECONCILED`, no `order_map`, no inflight
- Private WS — connected + authenticated, `last_execution_fault` null
- `state_backup/` + `sha/backup_sha256.json`

## Regression

- `files/regression_summary.txt` — **165 passed**, 5 deselected (mandatory H1 bundle + panel/COLS/ownership)

## Post-deploy

- `dashboard.service` active, `/api/health` **200**
- Listener :3000 = MainPID **2775728**
- Served `hlm_hedge_manager_v1.js` includes `_lastKnownHedgeOrderId` immediate-bind path
- Runtime HLM env preserved (`files/pre_restart_hlm_env.txt` vs `post_restart_hlm_env.txt`)

**Tag:** `stable-hlm-fast-hedge-dispatch-immediate-order-binding-deployed-20261205`