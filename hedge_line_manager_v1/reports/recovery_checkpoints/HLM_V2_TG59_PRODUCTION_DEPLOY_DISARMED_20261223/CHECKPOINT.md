# HLM_V2_TG59 — production deploy checkpoint

**Status:** `TG59_PRODUCTION_VERIFIED_READY_FOR_MANUAL_START`  
**Protocols:** Global V1.0.2 · HLM Master V5 · CONTROLLED · OPERATOR_APPROVED_PRODUCTION_DEPLOY  
**Candidate:** `0ed4835a49d01eef5cdb2dcc504634f688ae4b92`  
**DEV_VERIFIED tag:** `HLM_V2_LONG_TG59_REHEDGE_ID_DEV_VERIFIED_20261223`  
**Functional parent:** `38f19a3d` (TG58 on :3000 stack)  
**UTC window:** 2026-12-23T18:31:00Z  

## Byte deploy (2 files)

| File | Post-deploy SHA256 |
|------|---------------------|
| `hlm_live_rehedge_prepare_v1.py` | `78bcf459c084c5558243c69f67926b20cdb4cda4cf6672c38413e544ccb25faf` |
| `hlm_live_rehedge_execution_v1.py` | `02ba7fc4901dd85095e6b58627a9b08e015f7f82f76bfd458fcd28c761541a23` |

Manifests: `manifests/tg59_two_file_runtime.sha256`, `manifests/tg59_production_stack_compatibility.sha256` (**8/8** on disk post-deploy).

## Recovery backups

| Artifact | Path |
|----------|------|
| Pre-deploy re-hedge prepare | `pre_deploy_20261223T183100Z/backup_runtime/hlm_live_rehedge_prepare_v1.py` (`0e1ebc5a…`) |
| Pre-deploy re-hedge execution | `pre_deploy_20261223T183100Z/backup_runtime/hlm_live_rehedge_execution_v1.py` (`48138088…`) |
| REAL activation snapshot | `pre_deploy_20261223T183100Z/zzzz-hlm-v2-real-activation.conf.active_snapshot` |

## Evidence

- `DEPLOY_DISARMED_VERIFICATION.md`
- `pre_deploy_20261223T183100Z/precheck_fresh_*.json`
- `pre_deploy_20261223T183100Z/post_deploy_disarmed_*.json`
- `pre_deploy_20261223T183100Z/post_rearm_*.json`