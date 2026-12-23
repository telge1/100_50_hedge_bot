# HLM_V2_TG57 — production deploy checkpoint

**Status:** `TG57_PRODUCTION_VERIFIED_READY_FOR_MANUAL_START`  
**Protocols:** Global V1.0.2 · HLM Master V5 · CONTROLLED · OPERATOR_APPROVED_PRODUCTION_DEPLOY  
**Candidate:** `44a27613a3e95b75e37e2b65b92b7fb48817cbe9`  
**DEV_VERIFIED tag:** `HLM_V2_LONG_TG57_SIMPLIFIED_PRICE_AUTHORITY_DEV_VERIFIED_20261223`  
**UTC window:** 2026-12-23T17:26:23Z  
**SHORT:** untouched

## Pre-deploy authority

| Check | Result |
|-------|--------|
| Remote DEV_VERIFIED tag peel | `44a27613` |
| TG56 on-disk stack pre-patch | TG55 lifecycle OK, TG56 exit_leg OK, TG56 bridge `78091095…`, session `a6bfa9fb…` |
| `hlm_deploy_flat_preflight_snapshot_v1.py` | **`preflight_ok`: true** |

## Recovery backups (rollback)

| Artifact | Path |
|----------|------|
| Pre-deploy bridge | `pre_deploy_20261223T172623Z/backup_runtime/hlm_live_real_worker_bridge_v1.py` (`78091095…`) |
| Pre-deploy session | `pre_deploy_20261223T172623Z/backup_runtime/hlm_live_real_session_v1.py` (`a6bfa9fb…`) |
| REAL activation snapshot | `pre_deploy_20261223T172623Z/zzzz-hlm-v2-real-activation.conf.active_snapshot` |
| SHA256 index | `pre_deploy_20261223T172623Z/pre_deploy_runtime_20261223T172623Z.sha256` |

## Byte deploy (2 files)

Manifest: `manifests/tg57_two_file_runtime.sha256` (from DEV_VERIFIED checkpoint)

Post-deploy full stack: `manifests/post_deploy_production_runtime_20261223T172623Z.sha256` (**6/6** on production disk after deploy + re-arm).

## Disarm / restart

- Renamed: `zzzz-hlm-v2-real-activation.conf` → `…disabled_20261223T172623Z_tg57_deploy_disarm`
- **Required:** `systemctl --user daemon-reload` before restart.

## Evidence files

- `pre_deploy_20261223T172623Z/precheck_fresh_20261223T172623Z.json`
- `pre_deploy_20261223T172623Z/post_deploy_disarmed_20261223T172623Z.json`
- `pre_deploy_20261223T172623Z/post_rearm_20261223T172623Z.json`
- `DEPLOY_DISARMED_VERIFICATION.md` — full gate table