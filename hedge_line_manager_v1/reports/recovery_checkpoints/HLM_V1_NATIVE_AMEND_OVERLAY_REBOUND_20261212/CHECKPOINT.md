# HLM V1 — Native amend overlay rebound (2026-12-12)

**Capability:** Prevent REAL native amend chart rebound when stale `/api/research/overlays` responses arrive during or after Partial TP (and shared native exit) amendments.

**Pre-change tag:** `recovery-pre-hlm-native-amend-overlay-rebound-20261212T1600Z`

**Prior functional HEAD:** initial LONG TP operator amend `708fbad5`; docs `a309c59b`.

**Production:** Not deployed; MainPID `779586` disarmed.

## Established root cause (Partial TP tg20)

1. Pointer release sets `_hlmDragLive.pending` and optimistically shows the operator price.
2. `handleDrawingEvent` calls `refreshOverlaysVisible()` while the native amend HTTP request is still in flight (and again immediately after workspace apply).
3. `loadOverlays` applied server overlay payloads built from **order_map confirmed_trigger_price** that still reflected the **pre-amend** exchange value (rebind lag ~1.4–3s observed in production traces).
4. `syncOverlays` → `updateOverlay` replaced the chart line with the stale server price → visible rebound, while the amend later succeeded on the exchange.

`scheduleProductiveOverlayRefresh` already skips during `live_drag_ui_lock`, but **direct** `refreshOverlaysVisible` did not apply native-amend price authority at merge time.

## Fix summary

- `_hlmDragLive.overlayGuard` tracks pending / confirmed / rejected / uncertain amend state with monotonic `amendSeq`, order/drawing identity, and trade_generation.
- `mergeHlmNativeAmendOverlayAuthority` in `loadOverlays` refuses to downgrade matching `hlm-exit` overlays below guard authority; terminal `FILLED`/`CANCELLED` server status still wins.
- Native amend handlers record outcomes via `hlmNotifyNativeAmendOutcome` **before** finishing drag UI; uncertain outcomes keep overlay guard pending (no definitive rollback).

**Verified commit:** `f1be531c` — tag `recovery-hlm-native-amend-overlay-rebound-verified-f1be531c` (supersedes misnamed `…-ebe87197` on same tree).

## Verification

- `dashboard/tests/test_hlm_native_amend_overlay_authority_v1.js` (scenarios A–F)
- `dashboard/research_charts/tests/test_hlm_native_amend_overlay_rebound_v1.py`

## Limitations

- No live browser re-run of tg20 in this change set (Playwright not available in CI shell).
- Initial LONG TP operator path uses coordinator sync + strategy binding; overlay guard targets canonical `hlm-exit` native amend lines.