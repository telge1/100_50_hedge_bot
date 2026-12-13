# HLM prepared preview revision authority (2026-12-13)

## Scope

Correct production prepared-line drag rebound root cause (RCA 2026-12-13): unified client revision authority for prepared-local preview mutations without weakening backend stale-revision validation.

**Frozen RESET:** tag `HLM_V1_PREPARED_LOCAL_RESET_PERSONALLY_VERIFIED_20261213` → `b01f3144` (semantics unchanged).

## Deployed production baseline (unchanged)

| Role | SHA |
|------|-----|
| Production bytes (DISARMED) | `f7b8b2e3fe39917c5bd7254dc85d3163b76b4d5c` |
| MainPID at incident RCA | `1072101` |
| Pre-change recovery tag | `recovery-pre-hlm-prepared-preview-revision-authority-20261213T0942Z` → `d65c3202` |

## Functional changes

| Area | Before | After |
|------|--------|-------|
| `chart/assign` success | Response ignored for `preview.revision` | `applyAcceptedLivePreviewRevision` immediately (trace: `hlm_preview_revision_accepted`, source `chart_assign`) |
| `preview/drag` success | Only `window.__HLM_LIVE_PREVIEW_REVISION` | `renderLivePreviewState` → unified accept (`_hlmPreviewRevision` watermark + window + prepared overlay guard `previewRevision`) |
| `preview/sync` / `preview/prepare` / light GET | `noteAccepted` sometimes bypassed on drag path | All via `applyAcceptedLivePreviewRevision` + stale/discarded guards |
| Drag dispatch | `window.__HLM_LIVE_PREVIEW_REVISION` only | `awaitPendingChartAssignRevision` then `getAcceptedPreviewRevision` |
| Stale drag recover | Window revision only | `applyAcceptedLivePreviewRevision` (source `drag_stale_recover`) |

Backend `stale preview revision` validation and `rollbackHedgePreviewDragChart` on legitimate reject unchanged.

## Files

- `dashboard/static/js/research/hlm_hedge_manager_v1.js`
- `dashboard/static/js/research/research_charts.js` (HLM prepared drag/revision only)
- `dashboard/templates/research_charts.html` (cache token)
- `dashboard/research_charts/tests/test_hlm_prepared_preview_revision_authority_v1.py`
- `dashboard/tests/test_hlm_prepared_preview_revision_authority_v1.js`

Cache token: `hlm-prepared-preview-revision-authority-20261213`.

## Focused verification (no `__e2eSyncLivePreviewFromApi`)

| Case | Evidence |
|------|----------|
| A chart/assign → client revision | JS source contract + backend assign→drag with matching `revision` |
| B assign then drag before sync | `awaitPendingChartAssignRevision` + chart_assign immediate accept |
| C delayed older preview response | `livePreviewResponseStale` / lifecycle test |
| D/E rapid / multi-line drags | Backend `live_drag` sequences |
| F assign during in-flight sync | Chart assign inflight registration (no drag lock) |
| G stale reject recover | `drag_stale_recover` accept path |
| H RESET discarded preview | `discarded_preview_id` skip in `applyAccepted` |
| I native-amend regression | `test_hlm_native_amend_overlay_rebound_v1.py` pass |

Run: `pytest dashboard/research_charts/tests/test_hlm_prepared_preview_revision_authority_v1.py` + related regressions (44 passed in validation run).

## Protected pool

No edits under `research/pool_recovery_*`, Exact Origin, or pool canvas modules.

## Deployment

**Not deployed.** No restart, production RESET, drawing mutations, exchange writes, or REAL arming.

## Remaining limitations

- Production-path browser drag without retained per-request trace bodies still relies on `hlm_preview_revision_accepted` / `hlm_preview_revision_accept_skipped` trace events for field forensics.
- `awaitPendingChartAssignRevision` covers chart/assign only; overlapping `preview/sync` may still advance server revision between dispatch and POST (client recovers via stale handler + rollback).
- Node CLI unavailable in CI shell; lifecycle cases A–H duplicated in pytest (companion `.js` script for environments with Node).