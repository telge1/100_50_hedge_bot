# HLM overlay refresh isolated from protected pool refresh

**Date:** 2026-12-12  
**Branch:** `feature/hlm-unified-direction-integration-v1`  
**Pre-change recovery tag:** `recovery-pre-hlm-overlay-pool-isolation-20261212T1901Z` → `f9523e92`  
**Deployed functional baseline (unchanged):** `5cde9a7bb9ccb5eebca5cfb199761de03d669b62`  
**Pool runtime reference (protected, not rollback):** `stable-pool-runtime-browser-verified-20261202` → `3d0a77a5`

## Root cause (boundary)

`loadOverlays` completion in `research_charts.js` called `PD1ExactOriginResearch.refreshPane({ force: true })` after generic overlay delivery. HLM assign and reconciliation used `__researchRefreshOverlays`, which refreshed **all visible panes** and could trigger expensive Exact Origin window fetches unrelated to HLM drawing changes.

## Correction (integration only)

- `window.__researchRefreshHlmOverlays(symbol)` — symbol-scoped overlay reload with `skipExactOriginPoolRefresh`.
- HLM callers migrated; generic `refreshOverlaysVisible()` unchanged (all visible panes, full EO hook).
- **Not modified:** `pd1_exact_origin_density_research_v1.js`, pool APIs, concurrency, cache/planner.

## Functional candidate

**Immutable SHA:** `e8bdcbcda1546f4af1678d079fa83e9b77270f3f`  
**Runtime byte manifest:** `deploy_runtime.sha256` (two JS paths vs `5cde9a7b` five-file deploy)  
**Lightweight verification:** `VERIFICATION_LIGHTWEIGHT_20261213.md`  
**Post-verification recovery tag:** `recovery-hlm-overlay-pool-isolation-lightweight-verified-20261213T0740Z`

## Production

No deploy, restart, or config change in this checkpoint scope unless operator authorizes DISARMED byte-deploy of the two-file manifest.