# HLM V2 — Preview read-only refresh backlog correction (DEV verified)

**Classification:** `QA_PENDING` (personal chart acceptance not performed)  
**Target label:** `HLM_V2_PREVIEW_READ_ONLY_BACKLOG_CORRECTION_DEV_VERIFIED`  
**Branch:** `feature/hlm-modular-v2-v1`  
**Production functional candidate (prior deploy):** `edd9c8ec` — superseded on DEV by this correction only (no production deploy)

## Pre-change recovery

| Tag | SHA |
|-----|-----|
| `recovery-pre-hlm-v2-preview-read-only-backlog-correction-20261217T092525Z` | `1a0652c9` |

## Approved scope (operator)

- **A:** Restore `_hlmPreviewInflight` coalescing; remove external `finalize=light` from mutation tail.
- **B:** Stop focus-related light refresh on `drag_move` / unchanged pane focus.
- **C:** Read-only analysis only (not implemented).

## Changed runtime (DEV)

| File | Functions |
|------|-----------|
| `dashboard/static/js/research/hlm_hedge_manager_v1.js` | `refreshLivePreview`, `__HLM_PREVIEW_CLIENT_LIFECYCLE` export |
| `dashboard/static/js/research/research_charts.js` | `syncFocusSymbolFromPane`, `handleDrawingEvent`, test hooks |

## Server read-only verification (`GET /live/preview?finalize=light`)

- Handler: `api_hlm_live_preview_get` → `live_get` (`hlm_live_service_v1.py`).
- `FINALIZE_LIGHT`: assesses sync/blockers in memory; **does not** `save_preview` from finalize path (`mode != FINALIZE_LIGHT` guard).
- Conditional `save_preview` only when `sync_preview_strategy_limit_from_prepared_bundle` returns true (prepared-bundle limit sync), not per drag queue semantics.
- Client: `livePreviewResponseStale`, discarded preview id, `applyAcceptedLivePreviewRevision` reject stale/older revision and discarded identity before render.

## DEV tests

| Suite | Result |
|-------|--------|
| `hlm_preview_mutation_lifecycle_v1.test.js` (M01–M14) | 14/14 pass |
| `tests/hlm_v2/` | 774 passed, 5 skipped |
| Legacy gates 111 + 62 + 49 | `HLM_V2_MANDATORY_LEGACY_REGRESSION_GATES_PASS` |

## Focused evidence (tests)

- **M11:** 12 concurrent light refreshes → **1** GET.
- **M12:** Held light GET + drag → drag waiter immediate (not blocked by tail).
- **M13:** Delayed stale light (rev 9) after watermark 11 → watermark **11** preserved.
- **M14:** 12 `drag_move` events → **0** new preview GETs.

## Remaining visible-line risk

Backlog correction addresses **mutation tail wait**. **Correction C** (pending drag lifecycle / `confirmLiveDragPriceDisplay`) not applied — overlay revert before drag accept **may still occur** until C is approved.

## Appended correction record (2026-12-17)

The section **Server read-only verification** above is **not** unconditional: `live_get` could call `save_preview` via `sync_preview_strategy_limit_from_prepared_bundle` and via `ensure_live_preview_for_chart_assign` bootstrap. Superseded by `HLM_V2_READ_MUTATION_PRESENTATION_OWNERSHIP_DEV_VERIFIED` (read/mutation/presentation ownership). Commits `d6adf5f9` and `d3331498` remain preserved.

## Post-change recovery

| Role | Ref |
|------|-----|
| Commit | `d6adf5f9` |
| Tag | `HLM_V2_PREVIEW_READ_ONLY_BACKLOG_CORRECTION_DEV_VERIFIED` → `d6adf5f9` |