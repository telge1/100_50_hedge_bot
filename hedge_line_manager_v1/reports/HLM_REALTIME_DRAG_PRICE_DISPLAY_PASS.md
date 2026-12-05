# HLM realtime drag price display — PASS

**Status:** `HLM_REALTIME_DRAG_PRICE_DISPLAY_PASS`  
**Scope:** Local trading-box price sync during pointer move for hedge open (red), hedge TP 25% (orange), long limit (green).  
**Unchanged:** `trigger_already_crossed` guard, ownership, order engine, exchange writes on drag-move.

## Behaviour

| Phase | Chart (iframe) | Trading box (parent) |
|--------|----------------|----------------------|
| Pointer down | `drag_start` → begin live drag | Confirmed price captured from box |
| Pointer move | Rounded tick + `drag_move` | `hlmHedgeOpenPx` / `hlmHedgeTpPx` / `hlmTradeLimitPrice` updated locally |
| Release | Existing `drag` → persist/amend | „Aktualisierung läuft …“, START REAL disabled while pending |
| Success | `renderLivePreviewState` | Canonical prices, lock cleared |
| Reject (400) | Chart rollback (unchanged) | Box + `hlmOpsBlockers` with reason (e.g. Last-Price-Regel) |

## Files

- `dashboard/static/research_trp/chart.js` — `drag_move` / `drag_start`, tick rounding for SIM hedge hlines
- `dashboard/static/js/research/research_charts.js` — handlers, pending/reject, iframe price helpers
- `dashboard/static/js/research/hlm_hedge_manager_v1.js` — box display API, poll guard, START block while pending

## Verification

- `pytest dashboard/research_charts/tests/test_hlm_realtime_drag_price_display_v1.py`
- `node hedge_line_manager_v1/tools/hlm_realtime_drag_price_display_browser_e2e.mjs` (`pass: true`)