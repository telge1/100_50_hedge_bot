# HLM_V2_TG57 — production deploy (DISARMED) + REAL re-arm

**Marker:** `HLM_V2_TG57_PRODUCTION_DEPLOY_DISARMED_VERIFIED` · `HLM_V2_TG57_PRODUCTION_REAL_ARMED_VERIFIED`  
**Follow-on:** `READY_FOR_MANUAL_START` (armed idle; operator preview/validate required for button `ready_for_start`) → **`TG57_PRODUCTION_VERIFIED_READY_FOR_MANUAL_START`**  
**Candidate:** `44a27613a3e95b75e37e2b65b92b7fb48817cbe9`  
**DEV_VERIFIED tag:** `HLM_V2_LONG_TG57_SIMPLIFIED_PRICE_AUTHORITY_DEV_VERIFIED_20261223`  
**Protocols:** Global V1.0.2 · HLM Master V5 · CONTROLLED · OPERATOR_APPROVED_PRODUCTION_DEPLOY  
**UTC window:** 2026-12-23T17:26:23Z  
**SHORT:** untouched (no runtime files modified)

## Pre-deploy preflight

| Check | Result |
|-------|--------|
| Remote DEV_VERIFIED tag peel | `44a27613` |
| Pre-change recovery tag (TG56) | `HLM_V2_LONG_TG56_BE_EXIT_PRICE_AUTHORITY_DEV_VERIFIED_20261223` → `5e6ac3d1` |
| TG55 lifecycle manifest | **1/1 OK** (`9c2950c9…`) |
| TG56 exit-leg manifest (bridge superseded pre-patch) | **1/1 OK** on `hlm_live_real_exit_leg_v1.py` (`c5f5ebb9…`) |
| TG53 JS + worker engine | **OK** (`5e304355…`, `2628beae…`) |
| Pre-deploy bridge + session | TG56 bridge `78091095…`, pre-TG57 session `a6bfa9fb…` |
| `hlm_deploy_flat_preflight_snapshot_v1.py` (MainPID env) | **`preflight_ok`: true** → `pre_deploy_20261223T172623Z/precheck_fresh_20261223T172623Z.json` |
| Exchange DOGEUSDT | long **0**, short **0**, open orders **0** |
| Disk session | `real_session_active` **false**, `pending_entry` **false** |
| Worker | online, WS connected/authenticated, `last_execution_fault` **null** |
| Production Git HEAD | `e3e64f03` (chart branch; byte-deploy authority = candidate tag, not HEAD) |

## DISARM + byte deploy (2 files)

- Snapshot: `zzzz-hlm-v2-real-activation.conf` → `…disabled_20261223T172623Z_tg57_deploy_disarm`
- Source: `git archive 44a27613` from TG57 DEV worktree
- Manifest: **2/2 OK** (`manifests/tg57_two_file_runtime.sha256`)

| File | Post-deploy SHA256 |
|------|---------------------|
| `hlm_live_real_worker_bridge_v1.py` | `ac913301575b06d8f75f5bbb2ae6ee7220c0fe481502632fc2a2812c103f263d` |
| `hlm_live_real_session_v1.py` | `2b53ba29565f4252b15096d85ed9a46d3a031d15d522052b2c520ca0f54da86c` |

**Preserved (unchanged bytes):** TG55 `hlm_live_real_exit_lifecycle_v1.py`, TG56 `hlm_live_real_exit_leg_v1.py`, TG53 `hlm_hedge_manager_v1.js`, TG53 `hlm_worker_engine_v1.py`.

## Post-deploy DISARMED

| Check | Result |
|-------|--------|
| `daemon-reload` + restart | `systemctl --user restart dashboard.service` |
| MainPID | **3617756** |
| `/api/health` | **200** |
| `HLM_LIVE_REAL_WRITES` / `HLM_LIVE_USER_REAL_ARMED` | **0** / **0** |
| `HLM_AUTONOMOUS_OBSERVE_ONLY` | **1** |
| TG57 2-file manifest | **2/2 OK** |
| TG55 lifecycle | **1/1 OK** |
| Flat preflight | **`preflight_ok`: true** (`post_deploy_disarmed_20261223T172623Z.json`) |

## REAL re-arm

- Restored `zzzz-hlm-v2-real-activation.conf` from disabled snapshot
- `systemctl --user daemon-reload` + restart **:3000**

## Post-rearm verification

| Check | Result |
|-------|--------|
| MainPID | **3617945** |
| Listener :3000 | PID **3617945** (3001/3002 listeners unchanged: **1554351**, **1629228**) |
| `/api/health` | **200** |
| `HLM_LIVE_REAL_WRITES` / `HLM_LIVE_USER_REAL_ARMED` | **1** / **1** |
| `HLM_AUTONOMOUS_OBSERVE_ONLY` | **0** |
| `HLM_EXECUTION_TRACE_MODE` | **FULL** |
| Exchange flat post-rearm | **`preflight_ok`: true** (`post_rearm_20261223T172623Z.json`) |
| Session disk | `real_session_active_disk` **false**, `trade_generation` **60** |
| TG57 runtime | **2/2 OK** |
| Combined stack manifest | **6/6 OK** (`post_deploy_production_runtime_20261223T172623Z.sha256`) |
| `live_status_payload` | `real_start_allowed` **true**, `execution_locked` **false**, `live_armed` **true** |
| REAL-START button gate | `real_start_allowed` **true**; `ready_for_start` **false** until operator refreshes/validates preview (`sync_state` **STALE** idle — expected, no auto-start) |

## TG55 / TG56 / TG53 compatibility

| Layer | Status |
|-------|--------|
| TG55 exit lifecycle | **Preserved** (`9c2950c9…`) |
| TG56 exit leg | **Preserved** (`c5f5ebb9…`) |
| TG53 hedge manager JS | **Preserved** (`5e304355…`) |
| TG53 worker engine | **Preserved** (`2628beae…`) |
| TG57 bridge + session | **Deployed** (field-owned session persist + drag projector removal) |

## Explicitly not done

No operator START · no orders/amends/cancels · no SHORT changes · no additional code edits · no production Git merge of `dev/hlm-v2-tg57-*`.

**`TG57_PRODUCTION_VERIFIED_READY_FOR_MANUAL_START`**