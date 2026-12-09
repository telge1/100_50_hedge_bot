# HLM Separation P6C — Authoritative REAL Chart + Status Price Display

**Status:** **VERIFIED** — F15-A/F15-B closed in original `research_charts.html` browser; tag `HLM_SEPARATION_P6C_AUTHORITATIVE_REAL_PRICE_DISPLAY_VERIFIED`.

**Resume checkpoint:** `889bbca8` / `HLM_SEPARATION_P6B_ORIGINAL_DASHBOARD_BROWSER_INTEGRATION_VERIFIED`

---

## 1. Objective

| Finding | P6C outcome |
|---------|-------------|
| **F15-A** — active REAL chart overlay uses confirmed exchange trigger, not obsolete prepared drawing price | **BROWSER PASS** — orange Partial TP overlay **0.04883**; single orange + single violet; overlay ≠ chart geometry when exchange rounds |
| **F15-B** — status panel shows authoritative REAL order rows with chart vs exchange dual price | **BROWSER PASS** — `hlmLinesList` non-empty; DOM e.g. `0.04909 · Exch 0.04883`; status API `price` ≠ `exchange_trigger_price` |
| P6B empty-panel observation | **Harness (B)** — list read without `HlmHedgeManager.refresh()`; production gap closed via `append_real_order_map_status_lines` + preserve chart geometry on automatic bind |

---

## 2. Harness (reuse P6B)

| Layer | Path |
|-------|------|
| URL | `/live-charts/research` — `templates/research_charts.html` |
| Browser | `hlm_separation_p6c_authoritative_real_price_browser_e2e.mjs` (extends P6B `runThroughRealHedgeOverlay`) |
| Pytest | `test_hlm_separation_p6c_authoritative_real_price_browser_v1.py` |
| Evidence | `recovery_checkpoints/HLM_SEPARATION_P6C_BROWSER_E2E/` (`p6c_browser_report.json`, `run_*/0*.png`) |

**Lifecycle (worker-driven, no seeded TP/RH order_map):**

1. UI prepare + **UI START** (`start_via: ui_click`)
2. Synthetic long fill → hedge stop → synthetic hedge fill
3. Worker ticks until TP + Re-Hedge bound in `order_map`
4. Five stability polls + REAL/SIM tab switch smoke

---

## 3. Production fixes (minimal)

| Area | Change |
|------|--------|
| F15-B list rows when hlines suppressed | `hlm_hedge_service_v1.append_real_order_map_status_lines` in `hlm_status` |
| F15-B chart geometry vs exchange trigger | `hlm_live_real_chart_order_adapter_v1._sync_drawing_exchange_binding` — skip `sync_chart_hedge_hline_price` when chart price ≠ confirmed trigger |
| Partial TP bind (worker) | Relaxed singleton resolve (`hlm_live_partial_tp_order_resolve_v1` / `hlm_live_partial_tp_bind_v1`) |
| REAL positions in status | `hlm_live_real_status_v1.enrich_hlm_status_from_real_session` — lifecycle hedge qty + planned long when snapshot flat |
| START during active REAL | `hlm_hedge_manager_v1.js` — `hlmLiveStartButtonEnabled` respects `__HLM_REAL_SESSION_ACTIVE` |

---

## 4. P6C gates (mandatory)

| Gate | Result |
|------|--------|
| P6C browser E2E | **2× PASS** (`verified: true`, port 18800 + pytest port 3395) |
| Canonical bundle | **424 passed**, 13 deselected (`/tmp/hlm_reg_p6c.txt`) |
| P6A module | included in separation **10 passed** (`/tmp/hlm_reg_p6c_sep.txt`) |
| P6B pytest | **2 passed** (in separation run) |
| P5 dual-price module | **6 passed** (in separation run) |
| P6C pytest | **1 passed** (`/tmp/hlm_reg_p6c_pytest.txt`) |
| Coordinator enforcement (6 modules) | **19 passed**, **1 failed** — F40 `test_full_lifecycle_hedge_then_tp` (`/tmp/hlm_reg_p6c_coord.txt`) |

---

## 5. Regression anchors (P5 panel / position)

| ID | P6C evidence |
|----|----------------|
| F06–F10 | No `PREVIEW_SIM_SYNC_STALE` in panel; `panelMode: REAL_ACTIVE`; positions **500/250** DOM + API; `startDisabled: true` |
| F11 / F14 | Single orange Partial TP + single violet Re-Hedge across polls |
| F23 | Dual price from live status (not seed endpoint) |
| F25–F28 | Non-empty trade list; confirmed order ids in rows; no DRAFT for active exchange orders in DOM |

**Not claimed:** P6D physical pointer drag acceptance; P6E; deploy; production restart.

---

## 6. Tag

`HLM_SEPARATION_P6C_AUTHORITATIVE_REAL_PRICE_DISPLAY_VERIFIED`