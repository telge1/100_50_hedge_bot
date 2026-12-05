# HLM_DYNAMIC_REHEDGE_NATIVE_QTY_PRICE_AMEND_DEPLOYED_READY

**Status:** `HLM_DYNAMIC_REHEDGE_NATIVE_QTY_PRICE_AMEND_DEPLOYED_READY`  
**Date:** 2026-12-05 (UTC)  
**Code (verified):** `be024f42`  
**Regression:** **201 passed**, 8 deselected (`HLM_DYNAMIC_REHEDGE_REGRESSION_VERIFIED_ACTIVATION_READY`)  
**Rollback:** `stable-hlm-close-rest-native-amend-deployed-ready-20261205` / `stable-hlm-real-execution-lifecycle-20261205`

## 1. Recovery baseline

Existing recovery tags **unchanged**. Pre-deploy backup:

- Checkpoint: `recovery_checkpoints/HLM_DYNAMIC_REHEDGE_DEPLOY_20261205T1615Z/`
- Drawings, preview, real_exec, worker status + SHA256 (`files/state_backup/`, `files/sha/backup_sha256.json`)

## 2. Flat preflight — PASS

| Check | Result |
|-------|--------|
| DOGEUSDT long / short | **0 / 0** |
| Open orders | **0** |
| Active REAL session | **false** |
| UNKNOWN / inflight | **none** |
| Private read | **enabled** (readonly snapshot) |
| Worker / Private WS | **online**, connected + authenticated |
| `active_sessions` | **0** |

Artifact: `…/files/exchange_readonly_snapshot.json`  
**Exchange writes:** **0**

## 3. Production gates

| Variable | Value |
|----------|--------|
| `HLM_REHEDGE_EXECUTION_ENABLED` | **1** (new) |
| `HLM_REHEDGE_NATIVE_AMEND` | **1** (new) |
| `HLM_PARTIAL_TP_NATIVE_AMEND` | **1** (preserved) |
| `HLM_CLOSE_REST_EXECUTION_ENABLED` | **1** (preserved) |
| `HLM_CLOSE_REST_NATIVE_AMEND` | **1** (preserved) |
| `HLM_HEDGE_EXECUTION_SCOPE` | **initial_p1hfg** (preserved) |
| Combined BE execution | **not in scope** (`initial_p1hfg`) |

Drop-in: `~/.config/systemd/user/dashboard.service.d/hlm-dynamic-rehedge.conf`  
Copy in repo: `recovery_checkpoints/HLM_DYNAMIC_REHEDGE_DEPLOY_20261205T1615Z/systemd_dropins/`

Restart: `systemctl --user daemon-reload` && `systemctl --user restart dashboard.service` (`DASHBOARD_RESTART.md`)

## 4. Post-deploy runtime verification — PASS

| Check | Result |
|-------|--------|
| `dashboard.service` | **active** |
| `/api/health` | **200** |
| Port **3000** | MainPID **2855404** (= listener) |
| Prior MainPID | **2826675** |
| Runtime gates | `files/runtime_gate_verify.json` — re-hedge + close-rest + partial TP **true** |
| `re_hedge_50` assignable | **yes** (schema + scope) |
| Violet overlay color | **#7e57c2** |
| Pools / indicators | **unchanged** (no pool module deploy) |

No productive test drags or exchange writes by automation.

## 5. Live monitor (Re-Hedge)

**Script:** `hedge_line_manager_v1/tools/hlm_cols_v1_live_monitor.sh` — extended for:

- Initial hedge fill, partial TP create/fill, Close Rest create/fill
- Re-Hedge create, **qty amend** (`hedge_qty_only`, same `order_id`, trigger preserved), native **price amend**
- Re-Hedge fill, Close Rest cancel, confirmations, OVER_HEDGE / UNKNOWN, flat reconcile + drawing ownership
- Dedicated audit slice for **Close Rest fill → Re-Hedge qty amend** latency (`execution_timing`, qty fields)

**Log:** `live_audit_runtime_cols_v1/monitor_post_dynamic_rehedge_deploy_20261205T1616Z.log`  
**Index:** `live_audit_runtime_cols_v1/LIVE_AUDIT_MONITOR_STATUS.md`

## 6. Operator next cycle

After partial TP fill → expect automatic **violet Re-Hedge** (50% of long at bind). After Close Rest fill → expect **one** qty amend on bound Re-Hedge order (monitor for prior/new qty, same order id, unchanged trigger). Optional violet native trigger amend on line release.

## 7. Tag

**`stable-hlm-dynamic-rehedge-deployed-ready-20261205`**