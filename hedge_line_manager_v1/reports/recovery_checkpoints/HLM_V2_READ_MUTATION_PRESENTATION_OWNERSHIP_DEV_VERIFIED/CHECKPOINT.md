# HLM V2 — Read / mutation / presentation ownership (DEV verified)

**Classification:** `QA_PENDING` (personal chart acceptance not performed)  
**Target label:** `HLM_V2_READ_MUTATION_PRESENTATION_OWNERSHIP_DEV_VERIFIED`  
**Branch:** `feature/hlm-modular-v2-v1`  
**Builds on:** `d6adf5f9` (read-only backlog coalescing), `d3331498` (checkpoint refs)

## Correction summary

### A — Genuine read-only external light GET

- Removed lazy `sync_preview_strategy_limit_from_prepared_bundle` + `save_preview` from `live_get`.
- Removed missing-preview bootstrap (`ensure_live_preview_for_chart_assign`) from `live_get`.
- Relocated limit backfill into `apply_prepare_strategy_to_preview` (single revision bump; `bump_revision=False` on bundle sync).
- **Note:** `live_get` with `finalize=full` may still persist on non-light paths by design; **external** coalesced light GET performs no authoritative writes.

### B — Drag command ownership

- `pendingCommandRef` on `_hlmDragLive` (per-handler `livePreviewApiPayload` object identity).
- Removed `confirmLiveDragPriceDisplay` and unconditional `clearLiveDragDatasetFlags` from `renderLivePreviewState`.
- Completing operator-command handlers call confirm/reject/finish with their `commandRef` only.

## Prior checkpoint correction (append-only)

`HLM_V2_PREVIEW_READ_ONLY_BACKLOG_CORRECTION_DEV_VERIFIED` claimed unconditional read-only light GET. **Invalid:** `live_get` could persist via limit sync and chart-assign bootstrap. Corrected by this checkpoint; historical tag `d6adf5f9` / `d3331498` preserved.

## Singleton limitation (documented)

`_hlmDragLive` remains one pending presentation slot. CommandRef prevents incorrect **completion** of a newer command by an older handler; it does **not** preserve simultaneous on-chart prices for two pending drawings — the latest `setLiveDragPending` wins display. Overlay merge during pending may still apply server prices to non-owned drawings (see M22 — guard authority for native amend path).

## DEV tests

| Suite | Result |
|-------|--------|
| `hlm_preview_mutation_lifecycle_v1.test.js` M01–M22 | 22/22 pass |
| `test_hlm_live_get_read_only_v1.py` | 7 passed (incl. LONG/SHORT_PRIMARY limit backfill) |
| `tests/hlm_v2/` | 775 passed, 5 skipped |
| Legacy gates 111 + 62 + 49 | `HLM_V2_MANDATORY_LEGACY_REGRESSION_GATES_PASS` |

## Post-change recovery

| Role | Ref |
|------|-----|
| Commit | `b935c510` |
| Tag | `HLM_V2_READ_MUTATION_PRESENTATION_OWNERSHIP_DEV_VERIFIED` → `b935c510` |
| Pre-change tag | `recovery-pre-hlm-v2-read-mutation-presentation-ownership-20261217T094500Z` → `d3331498` |
| Docs checkpoint commit | `d3a04fc8` (binds this checkpoint text; functional bytes remain `b935c510`) |

## Production mixed byte-deploy preparation (`b935c510`, DISARMED — **QA_PENDING**, **not operator-approved**)

**Scope:** five-path mixed deploy (2× Python + 2× JS + template). Requires `systemctl --user restart dashboard.service` after Python bytes change.

| Item | Value |
|------|--------|
| Functional candidate (immutable) | `b935c510d08abda68e96502cb530d5087a410a6a` |
| Staged artifacts | `deploy_artifacts/` (candidate Python/JS from `b935c510`; template = **live production** + cache token bump only) |
| Candidate manifest | `deploy_artifacts/deploy_runtime.sha256` — file SHA256 `9fc2a3b3440135b8718024d25f500eddbc1b145298e5c13933a5995c89b13bc7` |
| Predeploy manifest | `deploy_artifacts/deploy_runtime_predeploy.sha256` |
| Archived production template | `deploy_artifacts/predeploy_production_template.html` |
| Cache token | `hlm-v2-read-mutation-presentation-ownership-20261217` (both HLM host script `?v=` lines only) |
| `predeploy_production_template_sha256` | `cb491c41f64e9363b2386c43d3291d81eb0f227048f873d38ea15352ddc35c6a` |

### Predeploy (live production :3000 runtime bytes)

| Production path | SHA256 |
|-----------------|--------|
| `dashboard/research_charts/hlm_live_service_v1.py` | `a83e27f84f2970ecf6456ea53d68d27b8adaa0c56e9a45afbd7ef389381ab163` |
| `dashboard/research_charts/hlm_live_preview_sync_v1.py` | `8f9af1b52c273ecbf95b50a1941a6cf075496ab5dd0f5a609ea8610a5ff6446e` |
| `dashboard/static/js/research/hlm_hedge_manager_v1.js` | `ceab516acdb0720a1871f664fe0da6390ebfc5ab7cec80660544ba71dc495a62` |
| `dashboard/static/js/research/research_charts.js` | `de50045b0e262b5ed81d0b9483b4da27e468e5c09cb510575c82e8678d9d6e84` |
| `dashboard/templates/research_charts.html` | `cb491c41f64e9363b2386c43d3291d81eb0f227048f873d38ea15352ddc35c6a` |

### Candidate staged (post-deploy target bytes)

| Production path | SHA256 |
|-----------------|--------|
| `dashboard/research_charts/hlm_live_service_v1.py` | `1e181a859430e32dd675750fd1c1daa63209c091ed3cbf1316f8d61445ec4c97` |
| `dashboard/research_charts/hlm_live_preview_sync_v1.py` | `72ff9f6c6bbe70c8dc674869d2680a14babd6df958e74e629a0addf0b794e149` |
| `dashboard/static/js/research/hlm_hedge_manager_v1.js` | `9bd40d1a9cd4545bf805f13540f47c27bf2fbf5ab961be7d2968387683a27f44` |
| `dashboard/static/js/research/research_charts.js` | `42b4ef43e98b5a6975421caef9e540404051c2deaa7caa39a37437aadb8cff94` |
| `dashboard/templates/research_charts.html` | `72ef70cc863fe6b77a5634f34d003e4ea9fdfe1dbb9cff0793e4ab4da5d6950f` |

Template delta vs live production: **only** `hlm-v2-preview-mutation-correction-20261217` → `hlm-v2-read-mutation-presentation-ownership-20261217` on `research_charts.js` and `hlm_hedge_manager_v1.js` script lines (verified `diff -u`).

### Mixed-runtime compatibility blocker (fail-closed)

Candidate `hlm_live_service_v1.py` imports and calls `stamp_setup_reset_epoch_on_preview` from `hlm_live_setup_reset_state_v1` inside `_live_prepare_out`. **Production** `hlm_live_setup_reset_state_v1.py` (`05ed8968…`) does **not** export that symbol — verified `ImportError` on production `PYTHONPATH`. V2 candidate helper exists only on dev tree (`2dceac8d…` at `b935c510` lineage).

**Five-path deploy alone is incompatible** until operator authorizes either (a) a **sixth** manifest path `dashboard/research_charts/hlm_live_setup_reset_state_v1.py` at candidate bytes, or (b) a separate minimal approved backport of `stamp_setup_reset_epoch_on_preview` only. Do not silently expand scope.

### Checkpoint keys (V2 deploy preflight provenance)

```
deploy_candidate_sha_full: b935c510d08abda68e96502cb530d5087a410a6a
deploy_cache_token: hlm-v2-read-mutation-presentation-ownership-20261217
predeploy_production_template_sha256: cb491c41f64e9363b2386c43d3291d81eb0f227048f873d38ea15352ddc35c6a
staged_artifacts_root: deploy_artifacts
```

**No** `production_approval_operator_*.json` in this checkpoint — prior `edd9c8ec` client-only approval does **not** cover this mixed candidate.