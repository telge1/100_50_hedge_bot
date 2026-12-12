# HLM safe RESET + pre-START drawing authority — development checkpoint (2026-12-12)

**Immutable functional candidate:** `5cde9a7bb9ccb5eebca5cfb199761de03d669b62`

**Pre-change recovery tag:** `recovery-pre-hlm-safe-reset-prestart-drawing-authority-20261212T1705Z` → `e05da8a4113b8a2ebf25744f816424a4e0d64fa2`

**Production:** untouched (MainPID 891250, REAL-armed, flat tg24).

## RESET root cause (proven incident 2026-12-12T16:55:46Z)

Stale `execution_status` / `exchange_status` **ACTIVE** on `hedge_close_25` and `re_hedge_50` drawings (no live order id) made `has_unresolved_exchange_hedge_binding` true, so `purge_safe_reset_setup_hlines_for_reset` skipped those lines while exchange was flat.

## Correction

- `has_unresolved_exchange_hedge_binding(meta, flat_gate=…)` uses authoritative flat gate: when `ok`, not `real_session_active`, and `open_orders_count==0`, stale ACTIVE metadata alone is **not** unresolved binding.
- `safe_reset_setup_v1` passes `flat_gate` into purge collection, emits `purge_decisions`, `phase_timings_ms`, `setup_reset_epoch`; sets `chart_reload_recommended: false`, `hlm_overlay_resync_required: true`.
- Client RESET: `setup_reset_epoch` + overlay refresh path (no full iframe reload when flag false).

## Pre-START rebound

**Repro (isolated):** Without `mergeHlmPreparedDrawingOverlayAuthority`, stale server overlay price wins in `loadOverlays` merge path → `test_hlm_prepared_drawing_overlay_authority_v1.js` (`test_repro_stale_overlay_wins_without_guard`).

**First incorrect writer:** `loadOverlays` → `syncOverlays` applying unmerged server overlay prices (prior to prepared guard).

**Fix:** `preparedGuard` + `mergeHlmPreparedDrawingOverlayAuthority` in `research_charts.js`; `setLiveDragPending` uses prepared guard for non-REAL native-amend drags.

## Verification (dev worktree only)

| Check | Result |
|-------|--------|
| Canonical preflight | PASS @ `e05da8a4` |
| Pytest purge + lifecycle (with `POOLS_OB_DELTA_BOT_ROOT`) | PASS |
| Node native-amend overlay authority | PASS |
| Node prepared overlay authority + repro | PASS |
| API e2e stale ACTIVE incident (`hlm_safe_reset_stale_active_api_e2e.mjs`) | PASS — 3 drawings purged, `total_ms` ~2.45 in harness |
| Playwright scenarios A–O | **Not run** — `playwright` not installed in dashboard tree |

## Iframe reload verdict

`chart_reload_recommended` is **false** after RESET; client uses `__researchRefreshOverlays` + overlay fetch generation bump. Full iframe remount **not required** for HLM drawing removal in isolated API e2e.

## Acceptance tag

**Not issued:** `HLM_V1_SAFE_RESET_AND_PRESTART_DRAWING_AUTHORITY_BROWSER_VERIFIED` requires full isolated **browser** verification (Playwright harness). Pending operator install of Playwright and run of extended drag/overlay ordering scenarios.

## Cache delivery

`hlm-safe-reset-prestart-drawing-authority-20261212` — `research_charts.js`, `hlm_hedge_manager_v1.js`, iframe `ASSET_V`.