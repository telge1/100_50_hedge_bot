# HLM_V2_TG48_NATIVE_EXIT_STALE_BE_OVERWRITE_FIX — DEV_VERIFIED

**Verdict:** `HLM_V2_TG48_NATIVE_EXIT_STALE_BE_OVERWRITE_FIX_DEV_VERIFIED`  
**Independent QA:** completed (`HLM_V2_TG48_NATIVE_EXIT_STALE_BE_OVERWRITE_FIX_FINALIZATION` assignment)  
**Functional baseline:** `512996cc`  
**Worktree:** `hlm-v2-tg46-corrections-integration-dev`  
**Branch:** `feature/hlm-v2-tg46-corrections-integration`

## Candidate identity (pre-commit)

| Item | Value |
|------|--------|
| Parent commit (immediate) | `811f9e85` |
| Functional neighbor | `512996cc` (accounting-pending flat release DEV_VERIFIED) |
| Runtime change scope | **1 file** — `hlm_live_real_exit_sync_v1.py` |
| New offline tests | `test_hlm_tg48_native_exit_stale_be_overwrite_v1.py` (5 cases) |

## Regression summary

- **25 passed** — TG48 + dynamic-BE lifecycle + TG20 initial-TP operator amend (overlay file excluded)
- **2 pre-existing failures** — `test_hlm_real_be_exit_overlay_integration_v1.py` (baseline `512996cc` without TG48 diff)
- **Initial-TP note** — TG20 module uses isolated fake transport; overlay submit guard limitation documented in `QA_EVIDENCE.md`

## Minimal production deploy candidate (supplement)

Single runtime path (checksum in `deploy_disarmed_runtime_supplement.sha256`):

1. `dashboard/research_charts/hlm_live_real_exit_sync_v1.py`

Apply only under separate DISARMED deploy authorization on top of current production byte overlay.

## Git tags (recorded post-commit in FINALIZATION_COMPLETE.md)

- Pre-recovery: `recovery-pre-hlm-v2-tg48-native-exit-stale-be-overwrite-fix-20261223T073500Z` → `811f9e85`
- DEV_VERIFIED: `HLM_V2_TG48_NATIVE_EXIT_STALE_BE_OVERWRITE_FIX_DEV_VERIFIED_20261222` → `76b77a4c87e4d89912cf54cec8869c32a451b6a7`
- Post-recovery: `recovery-post-hlm-v2-tg48-native-exit-stale-be-overwrite-fix-20261223T073500Z` → `76b77a4c87e4d89912cf54cec8869c32a451b6a7`