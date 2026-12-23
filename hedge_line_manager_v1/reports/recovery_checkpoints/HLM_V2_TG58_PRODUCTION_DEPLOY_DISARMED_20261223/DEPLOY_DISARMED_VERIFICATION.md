# HLM_V2_TG58 — production deploy (DISARMED) + REAL re-arm

**Marker:** `HLM_V2_TG58_PRODUCTION_DEPLOY_DISARMED_VERIFIED` · `HLM_V2_TG58_PRODUCTION_REAL_ARMED_VERIFIED`  
**Follow-on:** `READY_FOR_MANUAL_START` → **`TG58_PRODUCTION_VERIFIED_READY_FOR_MANUAL_START`**  
**Candidate:** `38f19a3d51ca007de276681383498c55a36e88a1`  
**DEV_VERIFIED tag:** `HLM_V2_LONG_TG58_BE_PHASE_PERSIST_DEV_VERIFIED_20261223`  
**Protocols:** Global V1.0.2 · HLM Master V5 · CONTROLLED · OPERATOR_APPROVED_PRODUCTION_DEPLOY  
**UTC window:** 2026-12-23T17:50:52Z  
**SHORT:** untouched

## Pre-deploy preflight

| Check | Result |
|-------|--------|
| Remote DEV_VERIFIED tag peel | `38f19a3d` |
| Pre-change recovery tag (TG58) | `HLM_V2_LONG_TG58_BE_PHASE_PERSIST_PRECHANGE_RECOVERY_20261223` → `44a27613` |
| Production stack pre-deploy | TG57 bridge `ac913301…`, session `2b53ba29…`, TG56 leg `c5f5ebb9…`, TG55 lifecycle `9c2950c9…`, TG53 JS/worker OK |
| `hlm_deploy_flat_preflight_snapshot_v1.py` (MainPID env) | **`preflight_ok`: true** → `pre_deploy_20261223T175052Z/precheck_fresh_20261223T175052Z.json` |
| Exchange DOGEUSDT | long **0**, short **0**, open orders **0** |
| Disk session | `real_session_active` **false**, `pending_entry` **false** |
| Worker | online, WS connected/authenticated, `last_execution_fault` **null** |

## DISARM + byte deploy (1 file)

- Snapshot: `zzzz-hlm-v2-real-activation.conf` → `…disabled_20261223T175052Z_tg58_deploy_disarm`
- Source: `git archive 38f19a3d` — `hlm_live_real_worker_bridge_v1.py` only
- Manifest: **1/1 OK** (`tg58_one_file_runtime.sha256` → `65e9399b…`)

## Post-deploy DISARMED

| Check | Result |
|-------|--------|
| `daemon-reload` + restart | `systemctl --user restart dashboard.service` |
| MainPID | **3829174** |
| `/api/health` | **200** |
| `HLM_LIVE_REAL_WRITES` / `HLM_LIVE_USER_REAL_ARMED` | **0** / **0** |
| `HLM_AUTONOMOUS_OBSERVE_ONLY` | **1** |
| Six-file stack manifest | **6/6 OK** |
| Flat preflight | **`preflight_ok`: true** (`post_deploy_disarmed_20261223T175052Z.json`) |

## REAL re-arm

- Restored `zzzz-hlm-v2-real-activation.conf`
- `systemctl --user daemon-reload` + restart **:3000**

## Post-rearm verification

| Check | Result |
|-------|--------|
| MainPID | **3829635** |
| Listener :3000 | PID **3829635** (3001/3002: **1554351**, **1629228** unchanged) |
| `/api/health` | **200** |
| `HLM_LIVE_REAL_WRITES` / `HLM_LIVE_USER_REAL_ARMED` | **1** / **1** |
| `HLM_AUTONOMOUS_OBSERVE_ONLY` | **0** |
| `HLM_EXECUTION_TRACE_MODE` | **FULL** |
| Exchange flat post-rearm | **`preflight_ok`: true** (`post_rearm_20261223T175052Z.json`) |
| Six-file stack manifest | **6/6 OK** |
| `real_start_allowed` | **true** |
| REAL-START button gate | `ready_for_start` **false** until operator preview refresh (idle **STALE** sync — expected; no auto-start) |

## Preserved runtime (unchanged bytes)

TG57 session, TG56 exit leg, TG55 lifecycle, TG53 JS + worker engine.

## Explicitly not done

No operator START · no orders/amends/cancels · no SHORT changes · no additional code edits.

**`TG58_PRODUCTION_VERIFIED_READY_FOR_MANUAL_START`**