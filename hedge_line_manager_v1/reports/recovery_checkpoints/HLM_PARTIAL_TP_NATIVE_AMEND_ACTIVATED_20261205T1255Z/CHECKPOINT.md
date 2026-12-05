# HLM partial TP native amend — production activation 20261205T1255Z

**Code:** `c7c65e9c` (no application code changes this deploy)  
**Prior MainPID:** `2790180`  
**Post-restart MainPID:** `2802036`  
**Exchange writes during preflight/deploy:** **0**

## Preflight — PASS

- `files/exchange_readonly_snapshot.json` — DOGEUSDT **0/0** positions, **0** open orders
- `real_session_active` false; `ENTRY_POSITION_FLAT_RECONCILED`
- `entry_*_inflight` false; `execution_fault` null
- Worker online; Private WS connected + authenticated
- `state_backup/` + `sha/backup_sha256.json`

## Regression

- `files/regression_summary.txt` — **177 passed**, 5 deselected

## Activation

- New drop-in: `files/hlm-partial-tp-native-amend.conf` → `HLM_PARTIAL_TP_NATIVE_AMEND=1`
- `systemctl --user daemon-reload` + `restart dashboard.service` per `DASHBOARD_RESTART.md`

## Post-deploy — PASS

- `dashboard.service` **active**, `/api/health` **200**
- Listener :3000 = MainPID **2802036**
- Env delta: **only** `+HLM_PARTIAL_TP_NATIVE_AMEND=1` (`files/hlm_env_diff.txt`)
- All other HLM gates unchanged

**Tag:** `stable-hlm-partial-tp-native-amend-activated-ready-20261205`