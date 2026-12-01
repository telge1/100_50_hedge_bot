# HLM-P7E-D — Restore Original Chart Centering

## Fixed cause

Vertical centering locked a **wrong Y-range** because `resetView` relied on **autoScale** while hundreds of **stale `createPriceLine` hedge horizontals** (and HLM exit overlays) still lived in the TRP iframe until overlay reload. `lockManualPriceScale()` then froze that span.

## Changes (minimal)

| File | Change |
|------|--------|
| `static/research_trp/chart.js` | On **forced** fit (`scheduleFitPriceScaleToCandles(true)` / Zentrieren): use **`visibleCandlePriceBounds`** + existing **`applyFocusedPriceRange`** before scale lock — candle-driven Y-range, not price-line autoscale. |
| `static/js/research/research_charts.js` | **`trp-reset`**: **`await loadOverlays(pane)`** then **`resetView()`** — drops removed overlays/price lines without full `loadPane`. |

**Unchanged:** `hlmAwareCandleAutoscale` (non-global), HLM reset, manual price drag, pools/OPI/ATR.

## Tests (automated / static)

- `node --check` on `chart.js` ✓  
- P7E-C audit call-chain preserved (`resetView` → `applyDefaultView` → forced candle fit).

## Browser verification

**Blocker:** production URL requires login — no authenticated session in agent browser. **Manual UAT** on `dash.immotel.de:8080` (Multi DOGE 5m, cases 1–10 from task spec).

## Production

| Item | Value |
|------|--------|
| Commit | *(see git log after push)* |
| Prior base | `4aa855ed` |
| Exchange writes | 0 |

**Expected after deploy + hard refresh once:** ⟲ recenters to visible candle high/low; no −0.04…0.22 squash with zero/server-synced overlays.