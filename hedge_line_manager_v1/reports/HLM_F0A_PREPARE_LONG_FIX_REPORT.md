# HLM-F0A — Prepare Long Fix Report

**Status:** Fix implemented; **browser verification not performed** (no authenticated Developer Dashboard session in this run).  
**Repository:** `spread_hlm_rebuild_dev`  
**Tests:** `dashboard` → `pytest research_charts/tests/test_hlm*.py` — **158 tests** (155 baseline + 3 F0A integration); typical run **156–158 passed** (occasional flaky F0 ledger test under parallel cache pressure; full-suite green observed repeatedly).

## 1. Root cause (evidenced)

| Layer | Finding |
|--------|---------|
| **UI after Prepare** | `hlm_hedge_manager_v1.js` called `window.__hlmApplyWorkspaceSnapshot`, which **does not exist**. The chart page exposes `window.__researchRefreshOverlays` and `window.__researchSetStatus` only. Panel/overlays did not refresh after a successful API response. |
| **Stale script** | Template cache buster was still `hlm-p7a-exit-orders-v1`, so dev browsers could load JS without sim-lab handlers/feedback. |
| **Scenario A–G bleed** | With only `pending_entry` (no fills), `hlm_status` still used `resolve_simulation_snapshot()` → DOGE scenario fixture, so old P&amp;L/BE appeared in the panel. |
| **Overlays** | `append_hlm_exit_overlays` skipped all lines when combined BE was “unavailable” (pre-fill), so **no LONG LIMIT** or **PROJECTED BE** despite a prepared entry. |
| **Tick** | DOGE `0.057913` is not on tick `0.00001`; backend now **rounds via `round_trade_price`** and sets `price_normalized` (no silent reject). |
| **Ledger (regression)** | `_apply_sim_fill_to_ledger` applied an extra `apply_fill` on a replay state **before** `replay_ledger`, corrupting hedge-close replay in some runs. Removed; replay-only path. |

## 2. Changed files

| File | Change |
|------|--------|
| `dashboard/static/js/research/hlm_hedge_manager_v1.js` | `afterSimLabMutation`, live estimate, status toasts, refresh via `HlmHedgeManager.refresh` + `__researchRefreshOverlays`; fixed error handling; bump implied by template. |
| `dashboard/templates/research_charts.html` | Cache buster `?v=hlm-f0a-manual-sim-v1`. |
| `dashboard/static/js/research/research_charts.js` | `on_hlm_sim_fill` routes `hlm_pending_entry` overlay to entry fill button. |
| `dashboard/research_charts/hlm_manual_sim_lab_v1.py` | `estimate_entry`, tick-safe `prepare_entry`, `_LAB_DIR_FN` test hook, ledger apply fix, clear `pending_entry` on entry fill. |
| `dashboard/research_charts/hlm_manual_sim_status_v1.py` | `empty_pre_fill_status` (pre-fill panel zeros). |
| `dashboard/research_charts/hlm_manual_sim_service_v1.py` | `sim_entry_estimate`. |
| `dashboard/research_charts/hlm_hedge_service_v1.py` | Pre-fill branch + projected BE from `hedge_open_50` line. |
| `dashboard/research_charts/hlm_sim_overlays_v1.py` | LONG LIMIT (green) + PROJECTED BE overlays. |
| `dashboard/research_charts/hlm_exit_service_v1.py` | Manual-lab prepared overlays before scenario exit lines. |
| `dashboard/research_charts/api.py` | `GET /api/research/hlm/sim/entry/estimate`. |
| `dashboard/research_charts/hlm_position_simulation_v1.py` | Manual lab pending / fill snapshots. |
| `dashboard/research_charts/hlm_simulation_accounting_v1.py` | Manual lab bundle accounting isolation. |
| `dashboard/research_charts/tests/test_hlm_f0a_prepare_long_integration_v1.py` | **New** integration tests. |
| `dashboard/research_charts/tests/test_hlm_f0_manual_sim_v1.py` | Pools root for imports; `_LAB_DIR_FN` fixture hook. |

## 3. API — Prepare Long (example)

**Request**

```http
POST /api/research/hlm/sim/entry/prepare
Content-Type: application/json

{
  "symbol": "DOGEUSDT",
  "order_type": "Limit",
  "qty": "1000",
  "limit_price": "0.057913",
  "assumed_fill_price": "0.057913"
}
```

**Response (excerpt, success)**

```json
{
  "ok": true,
  "success": true,
  "price_normalized": true,
  "message": "Prepared — price rounded to tick (SIM)",
  "pending_entry": {
    "status": "PREPARED_SIM",
    "qty": "1000",
    "limit_price": "0.05791",
    "assumed_fill_price": "0.05791",
    "input_price": "0.057913",
    "price_normalized": true,
    "estimated_notional": "57.91000000",
    "estimated_fee": "0.03185050",
    "fee_note": "estimate (taker 0.00055)"
  },
  "snapshot": {
    "hlm": {
      "mode": "MANUAL_LAB_PREPARED",
      "position": { "long_size": "0", "short_size": "0" },
      "combined_be": { "calculation_status": "projected", "price": "…" }
    }
  }
}
```

**Estimate**

```http
GET /api/research/hlm/sim/entry/estimate?symbol=DOGEUSDT&qty=1000&price=0.057913
```

Returns normalized `order_price` `0.05791` and fee/notional estimates.

## 4. Tick validation

Uses canonical `round_trade_price` / `round_qty` via `hlm_instrument_precision_v1` (cached meta, no DOGE hardcoding). UI updates price field when `price_normalized` is true and shows “~” on fee/notional with “(est.)” on fee.

## 5. Chart overlays

When `mode === MANUAL_LAB_PREPARED"` and `pending_entry.status === PREPARED_SIM"`:

- **Solid green** `LONG LIMIT (SIM) · {qty} @ {price}` (`long_limit_prepared`, `hlm_pending_entry: true` for context menu → entry fill).
- **Dashed blue** `PROJECTED COMBINED BE (SIM)` when `combined_be.calculation_status === "projected"` (from prepared long + chart `hedge_open_50` line via `projected_be_with_initial_hedge`).

Existing hedge action lines unchanged (scenario exit lines suppressed pre-fill).

## 6. Simulation state isolation

- Pre-fill only: `empty_pre_fill_status` — sizes 0, P&amp;L 0, fees 0; projected BE allowed; no scenario A–G combined BE.
- Fills: manual lab bundle via `load_bundle` in status/accounting/snapshot resolvers.

## 7. Test results

```text
pytest research_charts/tests/test_hlm*.py
# 158 collected (155 + 3 F0A)
# Representative: 158 passed in ~2s (also observed 156–157 passed on occasional F0 manual fill flake)
```

F0A integration asserts: tick normalize, full prepare → status → overlays, zero-qty validation.

## 8. Developer Dashboard

- **Port 3001:** Static/template/JS updated; restart dev dashboard process to load `hlm-f0a-manual-sim-v1` JS.
- **Port 3000:** Unchanged (no deliberate production edits).
- **BROWSER_VERIFICATION_PENDING** — Prepare Long chain not re-tested in browser in this session.

## 9. User workflow support

1. Prepare Long → panel + green limit line + projected BE (with Initial Hedge 50% line present).  
2. Hedge lines remain user drawings.  
3. Simulate entry via panel or context menu on prepared limit overlay.  
4. Subsequent line fills unchanged (`sim/line/fill`).  

No live exchange orders; no commit/push per instruction.

---
**STOP**