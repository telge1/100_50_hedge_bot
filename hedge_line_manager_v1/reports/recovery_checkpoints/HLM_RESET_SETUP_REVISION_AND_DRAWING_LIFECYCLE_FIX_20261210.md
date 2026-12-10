# HLM RESET SETUP revision + drawing lifecycle fix (2026-12-10)

**Target:** `HLM_RESET_SETUP_REVISION_AND_DRAWING_LIFECYCLE_FIX_READY_FOR_PERSONAL_TEST`

## RCA reference

`HLM_REAL_START_SYNCHRONIZED_BUT_DISABLED_ROOT_CAUSE_IDENTIFIED` — client `_hlmPreviewRevision` watermark survived RESET SETUP; new preview revision 2 rejected; false sync OK.

## Changes

### Frontend (`hlm_hedge_manager_v1.js`)

- `invalidateLivePreviewClientState` on RESET SETUP (clears revision + preview_id watermarks, validation, sync epoch).
- `livePreviewResponseStale` / `noteAcceptedLivePreviewRevision` — identity-aware stale guard (rejects discarded `preview_id`, blocks delayed old preview after new one applied).
- `stale_preview_response_ignored` — no false green sync.
- `clearTradingBoxAfterReset` — hedge/Close Rest/action rows/trading status cleared; preserved qty/entry/offset fields untouched.
- `__researchReloadVisible` when `chart_reload_recommended`.

### Backend

- `should_purge_safe_reset_setup_hline` / `purge_safe_reset_setup_hlines_for_reset` — symbol-scoped setup purge incl. `initial_long_tp` and `HLM_LIVE_PREVIEW`, skip unresolved exchange bindings.
- `discarded_preview_id` in safe-reset API response.
- `sim_reset` purge path unchanged (`should_purge_sim_hedge_hline`).

### Cache delivery

- Host: `hlm-reset-setup-lifecycle-delivery-20261210`
- HLM manager: `hlm-reset-setup-lifecycle-20261210`
- Iframe `ASSET_V`: `research-chart-price-scale-protection-reset-setup-20261210`
- Inner `pane.html` chart.js token unchanged: `chart-price-scale-order-drag-protection-20261210`

## Personal test checklist

1. RESET SETUP on flat DOGE — chart HLM lines removed (incl. blue Initial TP), iframe reload.
2. Draw + drag lines — canonical sync accepts revision 1/2; LIVE preview panel populated.
3. Sync reflects validation (not green with “Kein LIVE-Preview”).
4. START enables when `ready_for_start` true (no page reload).

## Limitations

- Delayed network responses from pre-reset `preview_id` are dropped client-side; operator may need a second blur/sync if a very slow response races before reset completes.
- Browser e2e harness not run in this checkpoint (focused pytest only).