# HLM_V2_TG59 — production deploy (DISARMED) + REAL re-arm

**Marker:** `HLM_V2_TG59_PRODUCTION_DEPLOY_DISARMED_VERIFIED` · `HLM_V2_TG59_PRODUCTION_REAL_ARMED_VERIFIED`  
**Follow-on:** `READY_FOR_MANUAL_START` → **`TG59_PRODUCTION_VERIFIED_READY_FOR_MANUAL_START`**  
**Candidate:** `0ed4835a49d01eef5cdb2dcc504634f688ae4b92`  
**DEV_VERIFIED tag:** `HLM_V2_LONG_TG59_REHEDGE_ID_DEV_VERIFIED_20261223`  
**Protocols:** Global V1.0.2 · HLM Master V5 · CONTROLLED · OPERATOR_APPROVED_PRODUCTION_DEPLOY  
**UTC window:** 2026-12-23T18:31:00Z  
**SHORT:** untouched

## Pre-deploy preflight

| Check | Result |
|-------|--------|
| Remote DEV_VERIFIED tag peel | `0ed4835a` |
| Pre-change recovery tag (TG59) | `HLM_V2_LONG_TG59_REHEDGE_ID_PRECHANGE_RECOVERY_20261223` → `38f19a3d` |
| Production stack pre-deploy (TG58 six-file) | **6/6 OK** (`tg58_production_stack_compatibility.sha256` ref) |
| Pre-TG59 re-hedge bytes | `hlm_live_rehedge_prepare_v1.py` `0e1ebc5a…`; `hlm_live_rehedge_execution_v1.py` `48138088…` |
| `hlm_deploy_flat_preflight_snapshot_v1.py` (MainPID env) | **`preflight_ok`: true** → `pre_deploy_20261223T183100Z/precheck_fresh_20261223T183100Z.json` |
| Exchange DOGEUSDT | long **0**, short **0**, open orders **0** |
| Disk session `hlm-dogeusdt-baee881d-live` | `real_session_active` **false**, `pending_entry` **false**, `trade_generation` **64** (idle; prior TG63 path not active) |
| Worker | online, WS connected/authenticated, `last_execution_fault` **null** |
| TG63 gate | **No active REAL session** — deploy authorized (no recovery of rejected Re-Hedge intent) |

## DISARM + byte deploy (2 files)

- Snapshot: `zzzz-hlm-v2-real-activation.conf` → `…disabled_20261223T183100Z_tg59_deploy_disarm`
- Source: `git archive 0ed4835a` — `hlm_live_rehedge_prepare_v1.py`, `hlm_live_rehedge_execution_v1.py`
- Manifest: **2/2 OK** (`manifests/tg59_two_file_runtime.sha256`)

## Post-deploy DISARMED

| Check | Result |
|-------|--------|
| `daemon-reload` + restart | `systemctl --user restart dashboard.service` |
| MainPID (disarmed) | **4120072** |
| `/api/health` | **200** |
| `HLM_LIVE_REAL_WRITES` / `HLM_LIVE_USER_REAL_ARMED` | **0** / **0** |
| `HLM_AUTONOMOUS_OBSERVE_ONLY` | **1** |
| Eight-file stack manifest | **8/8 OK** |
| Flat preflight | **`preflight_ok`: true** (`post_deploy_disarmed_20261223T183100Z.json`) |

## REAL re-arm

- Restored `zzzz-hlm-v2-real-activation.conf`
- `systemctl --user daemon-reload` + restart **:3000**

## Post-rearm verification

| Check | Result |
|-------|--------|
| MainPID | **4120461** |
| Listener :3000 | PID **4120461** (3001/3002: **1554351**, **1629228** unchanged) |
| `/api/health` | **200** |
| `HLM_LIVE_REAL_WRITES` / `HLM_LIVE_USER_REAL_ARMED` | **1** / **1** |
| `HLM_AUTONOMOUS_OBSERVE_ONLY` | **0** |
| `HLM_EXECUTION_TRACE_MODE` | **FULL** |
| Exchange flat post-rearm | **`preflight_ok`: true** (`post_rearm_20261223T183100Z.json`) |
| Eight-file stack manifest | **8/8 OK** |
| `live_status_payload` (MainPID env) | `real_start_allowed` **true**, `execution_locked` **false**, `live_armed` **true** |
| REAL-START button gate | `ready_for_start` **false** until operator preview refresh/validate (idle — expected; **no auto-start**) |

## Preserved runtime (unchanged bytes)

TG58 bridge, TG57 session, TG56 exit leg, TG55 lifecycle, TG53 JS + worker engine.

## Explicitly not done

No operator START · no orders/amends/cancels · no TG63 rejected-intent recovery · no SHORT changes · no chart refresh · no additional code edits on disk beyond the two-file deploy.

**`TG59_PRODUCTION_VERIFIED_READY_FOR_MANUAL_START`**