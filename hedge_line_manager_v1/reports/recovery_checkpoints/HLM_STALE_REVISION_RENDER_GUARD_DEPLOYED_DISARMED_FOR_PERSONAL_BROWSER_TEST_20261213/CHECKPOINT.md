# HLM stale revision render guard — DISARMED production static deploy (2026-12-13)

**Limited status:** `HLM_STALE_REVISION_RENDER_GUARD_DEPLOYED_DISARMED_FOR_PERSONAL_BROWSER_TEST`

**Immutable candidate:** `263e6f3b7cd26bbc97dd46ae2a6146080d003e62`

**Lineage base (prior static):** `82f5c51561e5f0132b8d782cffe0aff20ab5e79c` (drag RESET epoch fix)

**Scope:** `renderLivePreviewState` returns before UI mutation when `applyAcceptedLivePreviewRevision` rejects (stale revision watermark or discarded preview identity after RESET).

| MainPID | Role |
|---------|------|
| Pre / Post | **1164514** (unchanged — static byte-deploy only; no `dashboard.service` restart) |

## Authorized runtime delta (2 files)

Manifest: `deploy_runtime_production.sha256`

| File | SHA-256 |
|------|---------|
| `dashboard/static/js/research/hlm_hedge_manager_v1.js` | `137164c7e572a0f37b449071421887e62607a821ca973f15ba71a290e2d63c03` |
| `dashboard/templates/research_charts.html` | `88cdafbff058a92d8c6b4fe3d8f4dd664e8e55ffe9e9f7d93ae55a1967283a00` |

HLM cache token: `hlm-stale-revision-render-guard-20261213` (`hlm_hedge_manager_v1.js` script tag only).

`research_charts.js` unchanged (`hlm-close-rest-drag-epoch-fix-20261213`).

**No Python modules deployed.**

## Deployment guard

`post_deploy/evidence/byte_deploy_preflight_production.txt` — must be **PASS**

## Pool protection

`pd1_exact_origin_density_research_v1.js` + `mc_load_diag_v1.js` unchanged pre/post (`protected_pool_*`).

## Recovery tags

| Tag | Role |
|-----|------|
| `recovery-pre-hlm-stale-revision-render-guard-production-deploy-disarmed-20261313T1518Z` | Pre-byte-deploy (`4677dac6`; `pre_deploy/runtime_backup/`) |
| `HLM_STALE_REVISION_RENDER_GUARD_DEPLOYED_DISARMED_FOR_PERSONAL_BROWSER_TEST_20261213` | Post-deploy DISARMED personal browser test authorization (limited) |

## Limitations

Not personal browser verified. Not REAL authorization. Operator hard refresh required on authenticated research charts page for new HLM cache token.