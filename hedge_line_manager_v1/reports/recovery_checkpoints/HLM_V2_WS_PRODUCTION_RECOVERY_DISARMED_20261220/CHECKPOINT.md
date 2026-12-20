# HLM V2 — disarmed production WS recovery (Variant A)

**UTC:** 2026-12-20  
**Protocols:** Global V1.0.2 · HLM V5 · CONTROLLED · **PRODUCTION_WS_RECOVERY**

| Field | Value |
|-------|--------|
| Functional candidate | `76f1e7945660e895d2a7b2b7e11a457659e0ecf3` |
| Documentation HEAD | `00f864096d5f13760fd99f6fc77ddb7591899237` |
| Prior production activation | `f6be4d6285274503feb38a36f43523bb3f2e7b83` |
| DEV tag (immutable) | `HLM_V2_WS2B_EXCHANGE_SYNC_EPOCH_LOCK_DEV_VERIFIED_20261220` → `76f1e794` |
| Rollback bytes | `f6be4d62` + disarmed restart |

## Objective

Load WS-1 / WS-2A / WS-2B corrections via dashboard restart; restore private WS **READY** under **disarmed** REAL policy. No REAL re-arm in this activation.

## Manifest

`deploy_production_source_76f1e794.sha256` (1038 paths)

## REAL re-arm (2026-12-20, operator-approved)

After disarmed WS recovery **READY**, production **REAL** policy was restored from  
`systemd_backup_pre_disarmed_ws_recovery/zzzz-hlm-v2-real-activation.conf`,  
`dashboard.service` restarted on **:3000** only, post-restart **private WS READY** and **flat preflight PASS**.

Evidence: `ACTIVATION_EVIDENCE_REAL_REARM_20261220.txt`  
Tag: `deployment-recovery-hlm-v2-ws-real-rearm-after-disarmed-recovery-20261220T0905Z` → `76f1e794`  
Status: **READY_FOR_MANUAL_REAL_TEST**