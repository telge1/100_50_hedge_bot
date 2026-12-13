# HLM drag RESET epoch fix — DISARMED production static deploy (2026-12-13)

**Limited status:** `HLM_CLOSE_REST_DRAG_EPOCH_FIX_DEPLOYED_DISARMED_FOR_PERSONAL_BROWSER_TEST`

**Immutable candidate:** `82f5c51561e5f0132b8d782cffe0aff20ab5e79c`

**Lineage base (Close Rest candidate):** `ebcc6592c9ed2f96486b082dcd5ca76e7da30f07`

**Scope:** Prepared-local `POST /api/research/hlm/live/preview/drag` includes frozen `setup_reset_epoch`; queued drags cannot inherit a newer hydrated epoch (including when dispatch had no epoch).

| MainPID | Role |
|---------|------|
| Pre / Post | **1164514** (unchanged — static byte-deploy only; no `dashboard.service` restart) |

## Authorized runtime delta (3 files)

Manifest: `deploy_runtime_production.sha256`

| File | SHA-256 |
|------|---------|
| `dashboard/static/js/research/research_charts.js` | `6c804d2ac0d616cc26b7bb0e0db65d81f2600cc417ef2ac37b96881dd3c44b0e` |
| `dashboard/static/js/research/hlm_hedge_manager_v1.js` | `3b0ca822649dd88df57399460f4059c0d51da7bec44f7fe5eab1205acf2107b2` |
| `dashboard/templates/research_charts.html` | `b755fe8c58c04d3c38661bcc80050f2a1de07107ebcb807328e948e87c5b7560` |

Cache token: `hlm-close-rest-drag-epoch-fix-20261213` (both JS script tags + `research_charts.js` `ASSET_V`).

**No Python modules deployed.** Server `assert_preview_drag_reset_epoch` / Direct Line Commit unchanged.

## Deployment guard

`post_deploy/evidence/byte_deploy_preflight_production.txt` — must be **PASS**

## Pool protection

`pd1_exact_origin_density_research_v1.js` + `mc_load_diag_v1.js` unchanged pre/post (`protected_pool_*`).

## Recovery tags

| Tag | Role |
|-----|------|
| `recovery-pre-hlm-close-rest-drag-epoch-fix-production-deploy-disarmed-20261213T1548Z` | Pre-byte-deploy (`fe1ac0b3`; `pre_deploy/runtime_backup/`) |
| `HLM_CLOSE_REST_DRAG_EPOCH_FIX_DEPLOYED_DISARMED_FOR_PERSONAL_BROWSER_TEST_20261213` | Post-deploy DISARMED personal browser test authorization (limited) |

## Limitations

Not personal browser verified. Not REAL authorization. Operator hard refresh required on authenticated research charts page for new cache tokens.