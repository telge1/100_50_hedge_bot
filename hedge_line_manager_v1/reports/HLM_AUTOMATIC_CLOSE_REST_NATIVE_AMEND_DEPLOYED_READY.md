# HLM_AUTOMATIC_CLOSE_REST_NATIVE_AMEND_DEPLOYED_READY

**Status:** `HLM_AUTOMATIC_CLOSE_REST_NATIVE_AMEND_DEPLOYED_READY`  
**Date:** 2026-12-05 (UTC+3)  
**Code:** `d4b0de37`  
**Rollback:** `stable-hlm-real-execution-lifecycle-20261205` → `1c16683a`

## 1. Regression — PASS

Full HLM lifecycle bundle (ownership persistence + partial TP native amend + **automatic Close Rest** tests):

**190 passed**, 8 deselected — `HLM_AUDIT_READ_ONLY=1`, `HLM_FORBID_LIVE_EXCHANGE_WRITES=1`, Close Rest flags unset in test env.

Checkpoint: `recovery_checkpoints/HLM_CLOSE_REST_DEPLOY_20261205T1310Z/files/regression_summary.txt`

## 2. Preflight — PASS

| Check | Result |
|-------|--------|
| DOGEUSDT long / short | **0 / 0** |
| Open orders | **0** |
| `real_session_active` | **false** |
| `entry_submit_status` | **ENTRY_POSITION_FLAT_RECONCILED** |
| Inflight / UNKNOWN ops | **none** |
| Worker / Private WS | **online**, connected + authenticated |
| `active_sessions` | **0** |

Snapshot: `recovery_checkpoints/HLM_CLOSE_REST_DEPLOY_20261205T1310Z/files/exchange_readonly_snapshot.json`  
State backup: `…/files/state_backup/` + `sha/backup_sha256.json`

**Exchange writes (preflight + restart):** **0**

## 3. Code confirmation — PASS

Close Rest behaviour matches candidate spec (`HLM_AUTOMATIC_CLOSE_REST_NATIVE_AMEND_CANDIDATE_READY.md`): gated create after partial TP fill only; session-scoped remaining short; dedupe locks; fresh price + rising trigger with no market fallback; central `submit_hedge_conditional_trigger_amend`; manual trigger preserved; `CLOSE_REST_UNKNOWN` does not auto-recreate.

## 4. Activation

| Item | Value |
|------|--------|
| Drop-in | `~/.config/systemd/user/dashboard.service.d/hlm-close-rest-native-amend.conf` |
| Flags | **`HLM_CLOSE_REST_EXECUTION_ENABLED=1`**, **`HLM_CLOSE_REST_NATIVE_AMEND=1`** |
| Preserved | **`HLM_PARTIAL_TP_NATIVE_AMEND=1`**, hedge scope **`initial_p1hfg`** |
| Restart | `systemctl --user daemon-reload` + `systemctl --user restart dashboard.service` |
| Prior MainPID | see checkpoint `pre_restart_mainpid.txt` |

## 5. Post-deploy verification — PASS

| Check | Result |
|-------|--------|
| `dashboard.service` | **active** |
| `/api/health` | **200** |
| `:3000` listener | PID **2826675** (= MainPID) |
| `HLM_CLOSE_REST_EXECUTION_ENABLED` | **1** |
| `HLM_CLOSE_REST_NATIVE_AMEND` | **1** |
| `HLM_PARTIAL_TP_NATIVE_AMEND` | **1** (preserved) |
| `HLM_HEDGE_EXECUTION_SCOPE` | **initial_p1hfg** |
| Prior MainPID | **2813828** |

Env diff: `recovery_checkpoints/HLM_CLOSE_REST_DEPLOY_20261205T1310Z/files/hlm_env_diff.txt`  
Monitor log: `live_audit_runtime_cols_v1/monitor_post_close_rest_native_amend_deploy_20261205T1312Z.log`

## 6. Live monitor (Close Rest)

**Script:** `hedge_line_manager_v1/tools/hlm_cols_v1_live_monitor.sh` — extended for:

- Partial TP fill (`hedge_close_25_fill`, `partial_tp_fill`)
- Close Rest create / trigger (`close_rest`, `close_rest_auto_v1`, `initial_close_rest`)
- Order id + qty in audit jsonl
- Native amend (`native_close_rest_trigger_amend`, `/v5/order/amend`)
- Exchange confirmation + Close Rest fill + flat reconcile

**Status index:** `reports/live_audit_runtime_cols_v1/LIVE_AUDIT_MONITOR_STATUS.md`

## 7. Next REAL cycle (operator)

After partial TP fill → expect **one** automatic Close Rest (turquoise). Optional **one** native trigger amend on release. Capture monitor log + audit jsonl rows.

## 8. Tags

- **`stable-hlm-close-rest-native-amend-deployed-ready-20261205`**
- Prior stable: `stable-hlm-real-execution-lifecycle-20261205` (`1c16683a`)