# HLM_PARTIAL_TP_NATIVE_AMEND_ACTIVATED_READY

**Status:** `HLM_PARTIAL_TP_NATIVE_AMEND_ACTIVATED_READY`  
**Date:** 2026-12-05 (UTC+3)  
**Evidence chain:** Lab U-M-A `a6ceaf7` · HLM parity `c7c65e9c` · mainnet amend verified (operator)

## 1. Preflight — PASS

| Check | Result |
|-------|--------|
| DOGEUSDT long / short | **0 / 0** |
| Open orders | **0** |
| `real_session_active` / pending entry | **false** |
| `entry_submit_status` | **ENTRY_POSITION_FLAT_RECONCILED** |
| Entry amend/cancel inflight | **false** |
| `execution_fault` | **null** |
| Worker / Private WS | **online**, connected + authenticated |

Checkpoint: `recovery_checkpoints/HLM_PARTIAL_TP_NATIVE_AMEND_ACTIVATED_20261205T1255Z/`

**Exchange writes (preflight + restart):** **0**

## 2. Regression — PASS

Mandatory H1 lifecycle + verified hedge path + **partial TP native amend** + panel/COLS/ownership:

**177 passed**, 5 deselected (`HLM_AUDIT_READ_ONLY=1`, `HLM_FORBID_LIVE_EXCHANGE_WRITES=1`).

## 3. Activation

| Item | Value |
|------|--------|
| Drop-in | `~/.config/systemd/user/dashboard.service.d/hlm-partial-tp-native-amend.conf` |
| Flag | **`HLM_PARTIAL_TP_NATIVE_AMEND=1`** |
| Restart | `systemctl --user restart dashboard.service` |
| Prior MainPID | **2790180** |
| Post MainPID | **2802036** |

No other drop-ins changed. Pool / UI freeze / hedge-create path / native **hedge** amend unchanged.

## 4. Post-deploy verification — PASS

| Check | Result |
|-------|--------|
| `dashboard.service` | **active** |
| `/api/health` | **200** |
| `:3000` listener | PID **2802036** (= MainPID) |
| Extra `app.py` on :3000 | **none** |
| `HLM_PARTIAL_TP_NATIVE_AMEND` | **1** in process environ |
| `HLM_HEDGE_STOP_NATIVE_AMEND` | **1** (preserved) |
| Worker / WS | **healthy** (post-restart) |

## 5. Live monitor

**Log:** `live_audit_runtime_cols_v1/monitor_post_partial_tp_native_amend_activated_20261205T1258Z.log`  
**Status index:** `live_audit_runtime_cols_v1/LIVE_AUDIT_MONITOR_STATUS.md`

## 6. Next personal REAL cycle (capture)

Use `REAL_EXECUTION_VERIFICATION_CYCLE_WORKSHEET.md` plus partial TP amend rows:

1. Long limit fill  
2. Automatic hedge stop (trigger + qty)  
3. Hedge fill  
4. Automatic partial TP create + **`order_map` bind** (`hedge_close_25_real`)  
5. Orange line **draggable** (flag ON)  
6. **One** native amend on mouse release → `POST /v5/order/amend` (four fields)  
7. Exchange trigger confirmed; **same** `orderId` and qty  

## 7. Tags

- `stable-hlm-partial-tp-native-amend-activated-ready-20261205`
- Prior: `stable-hlm-partial-tp-native-amend-exchange-verified-activation-ready-20261205`