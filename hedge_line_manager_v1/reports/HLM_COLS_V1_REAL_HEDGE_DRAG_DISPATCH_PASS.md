# HLM_COLS_V1_REAL_HEDGE_DRAG_DISPATCH_PASS

**Date:** 2026-12-05  
**Scope:** Minimal COLS V1 fix — REAL hedge drag must reach `live_real_hedge_stop_amend` (same path as Long Limit).

## Root cause (accepted audit)

SIM/assign `hedge_open_50` user hline (`drawing_id:line`) competed with `hlm-exit:<setup>:hedge_open_real`. Drags hit preview/user path; no `hedge_open_real` `entry_drag_release` / native amend.

## Fix (minimal)

| Layer | Change |
|-------|--------|
| `hlm_hedge_overlay_exclusivity_v1.py` | Strip bound SIM assign hline when REAL hedge order is active |
| `hlm_live_hedge_overlay_v1.py` | Apply strip before append; elevate REAL overlay z-order |
| `workspace_session.py` | Always `append_real_hedge_open_overlay` in `composed_overlays` (mirrors entry overlay) |
| `chart.js` | Block user `hedge_open_50` drag when `hedge_open_real` present; emit drag `metadata` |
| `research_charts.js` | `mergeHlmHedgeOverlayExclusivity`; block preview drag on SIM hedge line; handle `real_hedge_stop_amend` response |
| `hlm_hedge_manager_v1.js` | Expose `__HLM_REAL_HEDGE_SIM_DRAWING_ID` from session `order_map` |

Cache buster: `hlm-cols-v1-real-hedge-drag-dispatch-v1`.

## Verification

- `pytest` — `test_hlm_hedge_overlay_exclusivity_v1.py`, entry exclusivity, native hedge amend
- `node hedge_line_manager_v1/tools/cols_v1_simple_browser_e2e.mjs` — **PASS**
  - Overlays: no SIM `hedge_open_50` hline when REAL overlay bound
  - Mouse: `simulateHlmExitDragRelease` on `hlm-exit:…:hedge_open_real`
  - Backend: `POST /api/research/drawings/event` with correct overlay id + metadata
  - Fake exchange: exactly one native `triggerPrice` amend, same order id, no cancel/create

## Production deploy

Requires dashboard restart (not performed in this change) to load static JS + Python.