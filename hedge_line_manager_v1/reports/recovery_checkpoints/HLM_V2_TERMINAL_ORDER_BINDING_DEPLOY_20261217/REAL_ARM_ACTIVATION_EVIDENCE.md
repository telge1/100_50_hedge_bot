# HLM V2 terminal order binding — REAL re-arm evidence

**UTC:** 2026-12-17T14:46Z  
**Status:** `HLM_V2_TERMINAL_ORDER_BINDING_REAL_ARMED_OPERATOR_TEST_PENDING`  
**Classification:** REAL systemd re-arm only — **operator REAL START not performed**

## Operator acceptance (recorded)

- Personal **RESET** and **chart functionality** acceptance: `production_approval_operator_reset_acceptance_20261217.json`
- Candidate: `f3f0b9ca` | Deploy docs: `627fcf25`

## Pre-rearm DISARMED preflight (same session)

| Gate | Result |
|------|--------|
| `preflight_ok_disarmed` | **true** |
| `preflight_ok` | **true** |
| Exchange flat | **true** |
| Open orders | **0** |
| `real_session_active` disk | **false** |
| Pending entry | **false** |
| `last_execution_fault` | **null** |
| GOLDEN six | **6/6 PASS** |
| Terminal three-file | **3/3 PASS** |
| CR/RH seven post-terminal | **7/7 PASS** |

## REAL activation (systemd)

1. Disabled `zz-hlm-unified-controlled-deploy-disarm.conf` → `…disabled_20261217T1446Z_terminal_binding_rearm`
2. Enabled `zzzz-hlm-v2-real-activation.conf` (from `…disabled_20261217T1433Z_terminal_binding_deploy`)
3. `systemctl --user daemon-reload` + `restart dashboard.service`

## Post-rearm verification

| Check | Result |
|-------|--------|
| `/api/health` | **200** |
| MainPID | **3199031** |
| `HLM_LIVE_REAL_WRITES` | **1** |
| `HLM_LIVE_USER_REAL_ARMED` | **1** |
| `HLM_AUTONOMOUS_OBSERVE_ONLY` | **0** |
| `HLM_HEDGE_EXECUTION_ENABLED` | **1** |
| `HLM_CLOSE_REST_EXECUTION_ENABLED` | **1** |
| `HLM_REHEDGE_EXECUTION_ENABLED` | **1** |
| `HLM_TRADE_COORDINATOR_ENFORCEMENT` | **1** |
| `HLM_PRIVATE_READ_ENABLED` | **1** |
| Native amend drop-ins | Hedge / partial TP / CR / RH amend flags present on MainPID |
| Worker WS | connected, authenticated; subscriptions: order/position/execution **linear** online |
| Port **3001** | unchanged (pid **1554351**) |
| Runtime bytes | unchanged vs post-deploy manifests (three + seven + GOLDEN) |

## Live monitoring (read-only)

- `monitor_post_real_rearm_20261217T1446Z.txt` — `hlm_p1hfl_live_hedge_audit_monitor.sh` + `hlm_cols_v1_live_monitor.sh`
- No new `execution_fault` in worker status at activation time

## Operator pending

- Personal **REAL START** and live trade acceptance (not executed by automation)
- Monitor journal/audit during first REAL cycle

## DISARM rollback (reference)

Re-enable unified disarm drop-in; disable `zzzz-hlm-v2-real-activation.conf`; `daemon-reload`; restart (see CR/RH checkpoint).