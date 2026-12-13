# HLM prepared preview mutation barrier — DISARMED production deploy (2026-12-13)

**Limited acceptance:** `HLM_V1_PREPARED_PREVIEW_MUTATION_BARRIER_DEPLOYED_DISARMED_FOR_PERSONAL_BROWSER_TEST`

**Immutable functional candidate:** `067f4ff5baef3534f9d38adb9ac20cece0b83cfc`

**Prior deployed baseline (byte):** `f7b8b2e3fe39917c5bd7254dc85d3163b76b4d5c`

**Development checkpoint:** `HLM_PREPARED_PREVIEW_MUTATION_BARRIER_20261213/CHECKPOINT.md`

**Frozen RESET tag (reference):** `HLM_V1_PREPARED_LOCAL_RESET_PERSONALLY_VERIFIED_20261213` → `b01f3144`

**Pre-deploy recovery tag:** `recovery-pre-hlm-prepared-preview-mutation-barrier-production-deploy-disarmed-20261213T1005Z`

| MainPID | Role |
|---------|------|
| Pre / Post | **1072101** (unchanged — static byte-deploy; template/JS served from disk) |

## Authorized runtime delta (3 files)

Manifest: `deploy_runtime_production.sha256`

| File | SHA-256 |
|------|---------|
| `dashboard/static/js/research/hlm_hedge_manager_v1.js` | `b7ed694c9ff5c61177ca93f93906835dcb4822cbb72deab72742b6d751b18dd4` |
| `dashboard/static/js/research/research_charts.js` | `84dd35c1fe67cf6b084db835655a85c83460567c6692792f07d123386f6500df` |
| `dashboard/templates/research_charts.html` | `49bdf32398e557c8b4b13f563490345496b846983c70f84bedefbd003f18031c` |

Cache token: `hlm-prepared-preview-mutation-barrier-20261213`

## Pool protection

`pd1_exact_origin_density_research_v1.js` unchanged: `42b4b58aba1a12e7cec2ebea4d165cfd84381b745214a122d1e99f1af0271e07`

Cumulative `research_charts.js` diff vs `f7b8b2e3` limited to HLM prepared revision + mutation barrier (ASSET_V, drag barrier, stale recover accept).

## Deployment guard

Post-copy: `post_deploy/evidence/byte_deploy_preflight_production.txt` (re-run after CHECKPOINT.md present).

## Operator

Personal prepared-local drawing verification only. No agent RESET/drag/REAL START.