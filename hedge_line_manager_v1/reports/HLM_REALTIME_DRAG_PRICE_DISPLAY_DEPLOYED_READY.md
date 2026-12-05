# HLM — Realtime drag price display deployed

**Status:** `HLM_REALTIME_DRAG_PRICE_DISPLAY_DEPLOYED_READY`  
**Deploy commit:** `7d2e4e04` (`HLM_REALTIME_DRAG_PRICE_DISPLAY_PASS`)  
**Branch:** `feature/ema-touch-structure-v2`  
**Production restart:** **not performed** (reload-first policy)

## 1. Regression — PASS

Isolated bundle (read-only env where applicable):

| Suite | Result |
|-------|--------|
| `test_hlm_realtime_drag_price_display_v1.py` | **4 passed** (incl. browser E2E) |
| `test_hlm_real_drawing_ownership_lifecycle_v1.py` | **passed** |
| `test_hlm_prepared_line_price_sync_v1.py` | **passed** |
| **Combined** | **13 passed** |

Browser E2E: `hedge_line_manager_v1/tools/hlm_realtime_drag_price_display_browser_e2e.mjs` — **`pass: true`**.

**Exchange writes:** **0**

## 2. Cache buster — confirmed on disk & static HTTP

| Asset | Query `v=` | On-disk marker | `curl` :3000 |
|-------|------------|----------------|--------------|
| Parent `research_charts.js` | `hlm-realtime-drag-price-display-v1` | `drag_move` handler | **200** · `hlmRejectLiveDrag` |
| Parent `hlm_hedge_manager_v1.js` | `hlm-realtime-drag-price-display-v1` | `updateLiveDragPriceDisplay` | **200** · API present |
| Iframe `chart.js` (via `pane.html`) | `hlm-realtime-drag-price-display-v1` | `emitHlmTradingDragMove` | **200** · `drag_move` |
| Template `research_charts.html` | same for both parent scripts | lines 993–994 | *(auth HTML)* |

`pane.html` served over HTTP includes:

`/static/research_trp/chart.js?v=hlm-realtime-drag-price-display-v1`

## 3. Parent / iframe load path

```text
Parent page (research_charts.html)
  → research_charts.js?v=hlm-realtime-drag-price-display-v1
  → hlm_hedge_manager_v1.js?v=hlm-realtime-drag-price-display-v1
  → iframe pane.html?v=research-hlm-p5b-ctx-v1
       → chart.js?v=hlm-realtime-drag-price-display-v1
```

`attachBridge` copies `__researchRoundPriceToTick` / `__researchFormatTradePrice` into the iframe (parent unchanged).

**Service:** `dashboard.service` **active**, MainPID **2756339** (started **2026-12-05 10:22:49 CET**).  
Template file mtime **10:34:57 CET** (after process start). Jinja uses default template cache — if Research was opened before deploy, **parent HTML may still reference the previous buster until a dashboard restart**.

**Operator check (no restart unless this fails):**

1. Hard reload Research (`Ctrl+Shift+R`).
2. View source / Network: parent scripts must use `?v=hlm-realtime-drag-price-display-v1`.
3. Iframe `pane.html` → `chart.js` with the same buster (static file; should update on reload).

If parent scripts still show `hlm-prepared-line-price-sync-v1`, run once: `systemctl --user restart dashboard.service` (not executed during this deploy).

## 4. Health / trading state (read-only)

| Check | Result |
|-------|--------|
| `/api/health` | **200** |
| Code on disk | **7d2e4e04** |
| Pools / indicators / trigger guard | **unchanged** |

## 5. User acceptance

Drag red/orange hedge lines and green long limit: **box price moves during pointer drag**; release uses existing persist path; invalid hedge trigger shows box message (Last-Price rule).

**Previous buster superseded for this feature:** `hlm-prepared-line-price-sync-v1` → `hlm-realtime-drag-price-display-v1`.