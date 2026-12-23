# HLM_V2_TG58 — production deploy checkpoint

**Status:** `TG58_PRODUCTION_VERIFIED_READY_FOR_MANUAL_START`  
**Protocols:** Global V1.0.2 · HLM Master V5 · CONTROLLED · OPERATOR_APPROVED_PRODUCTION_DEPLOY  
**Candidate:** `38f19a3d51ca007de276681383498c55a36e88a1`  
**DEV_VERIFIED tag:** `HLM_V2_LONG_TG58_BE_PHASE_PERSIST_DEV_VERIFIED_20261223`  
**UTC window:** 2026-12-23T17:50:52Z  

## Byte deploy (1 file)

| File | Post-deploy SHA256 |
|------|---------------------|
| `hlm_live_real_worker_bridge_v1.py` | `65e9399b8467acd1c34ffc22439501e8ad9731ac74d5e185de43a14177cd6a17` |

Manifests: `manifests/tg58_one_file_runtime.sha256`, `manifests/tg58_production_stack_compatibility.sha256` (**6/6** on disk).

## Recovery backups

| Artifact | Path |
|----------|------|
| Pre-deploy bridge (TG57) | `pre_deploy_20261223T175052Z/backup_runtime/hlm_live_real_worker_bridge_v1.py` (`ac913301…`) |
| REAL activation snapshot | `pre_deploy_20261223T175052Z/zzzz-hlm-v2-real-activation.conf.active_snapshot` |

## Evidence

- `DEPLOY_DISARMED_VERIFICATION.md`
- `pre_deploy_20261223T175052Z/precheck_fresh_*.json`
- `pre_deploy_20261223T175052Z/post_deploy_disarmed_*.json`
- `pre_deploy_20261223T175052Z/post_rearm_*.json`