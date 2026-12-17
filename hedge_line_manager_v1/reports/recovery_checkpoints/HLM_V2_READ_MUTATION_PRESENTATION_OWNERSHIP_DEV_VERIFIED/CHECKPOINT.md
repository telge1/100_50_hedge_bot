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