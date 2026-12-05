# HLM Dynamic Re-Hedge — production activation 20261205T1615Z

**Code:** `be024f42` (verified regression `be024f42`; deploy artifacts may include monitor doc commit)  
**Rollback tags (preserved):** `stable-hlm-real-execution-lifecycle-20261205`, `stable-hlm-close-rest-native-amend-deployed-ready-20261205`  
**Prior MainPID:** `2826675` → **Post:** `2855404`  
**Exchange writes during preflight/deploy:** **0**

## Preflight — PASS

- `files/exchange_readonly_snapshot.json` — DOGEUSDT **0/0**, **0** open orders
- `real_session_active` **false**; flat reconciled session on disk
- No UNKNOWN / inflight ops; worker **0** active sessions; WS connected + authenticated
- `files/state_backup/` + `files/sha/backup_sha256.json` (drawings + preview + real_exec + worker)

## Regression (pre-activation)

- `files/regression_summary.txt` — **201 passed**, 8 deselected (`be024f42`)

## Activation

- Drop-in: `systemd_dropins/hlm-dynamic-rehedge.conf`
- **+** `HLM_REHEDGE_EXECUTION_ENABLED=1`, `HLM_REHEDGE_NATIVE_AMEND=1`
- **Preserved:** Close Rest + Partial TP native amend + `HLM_HEDGE_EXECUTION_SCOPE=initial_p1hfg`
- Restart: `systemctl --user daemon-reload` + `restart dashboard.service` per `DASHBOARD_RESTART.md`

## Post-deploy — PASS

- `/api/health` **200**; `:3000` listener = MainPID **2855404**
- `files/post_restart_hlm_env.txt`, `files/hlm_env_diff.txt`, `files/runtime_gate_verify.json`
- Worker online (`files/hlm_worker_status_post.json`)

**Tag:** `stable-hlm-dynamic-rehedge-deployed-ready-20261205`