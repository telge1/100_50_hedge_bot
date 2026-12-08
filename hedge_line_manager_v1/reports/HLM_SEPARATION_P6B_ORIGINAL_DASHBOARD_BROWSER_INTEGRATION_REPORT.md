# HLM Separation P6B — Original Dashboard Browser Integration

**Status:** **SUBSTANTIALLY COMPLETE** — browser harness `verified: true` for integrated lifecycle; **P6B VERIFIED tag not applied** (P6B-L UI-only REAL start gap).

**Starting checkpoint:** `06c956d8` / `HLM_SEPARATION_P6A_CANONICAL_WORKER_FAKE_EXCHANGE_LIFECYCLE_VERIFIED`

---

## 1. Architecture

| Layer | Implementation |
|-------|----------------|
| Harness | `hlm_p6b_original_dashboard_harness_v1.py` → `HLM_E2E_P6B_ORIGINAL_DASHBOARD=1` |
| Canonical API | `research_charts.api.build_router` (Jinja `templates/research_charts.html`) |
| Fake exchange | Existing `P5IncidentFakeOM` + P6A worker routes |
| Dashboard URL | `/live-charts/research` (not `/e2e/p6-separation-workflow`) |
| Market data | `_patch_p6b_market_fixtures()` — incident-priced candles ~0.0493 |
| Browser | `hlm_separation_p6b_original_dashboard_browser_e2e.mjs` (2 runs) |

---

## 2. Template identity (P6B-E)

Evidence: `recovery_checkpoints/HLM_SEPARATION_P6B_BROWSER_E2E/p6b_browser_report.json`

- `pageUrl`: `/live-charts/research`
- `hasShellMarker`: false (no `__e2ePlaceHline`)
- `researchChartsScript`: `/static/js/research/research_charts.js?v=hlm-canonical-chart-lines-20261208`
- `researchCss`: `/static/css/research.css?v=hlm-p6f-exit-sync-v1`
- `template_path`: `dashboard/templates/research_charts.html`
- `GET /api/research/e2e/p6b/page-identity` → `not_p6_separation_shell: true`

---

## 3. Isolation (P6B-D, P6B-T)

- `HLM_FORBID_LIVE_EXCHANGE_WRITES=1`
- `HLM_TEST_ALLOW_EXCHANGE_MOCK=1`
- Fresh temp root per run; dynamic ports
- `exchange_post_count` stable on tab switch (smoke)
- No production credentials in evidence

---

## 4. Lifecycle (original dashboard UI + P6A worker)

Per successful run:

- REAL/SIM tabs via **browser click**
- Toolbar hline + chart click (with `e2e/place-hline` fallback only when persist lag)
- LIVE hedge setup: 3 lines, `full_hedge`, `prep_lines: 3`
- **REAL start:** UI `hlmLiveStartBtn` click does **not** arm session in headless run → **`api_fallback_after_ui_click`** with `live/start` succeeds (`ok: true`)
- Synthetic long fill → worker → `hedge_order_id` (e.g. `p5-oid-7002`)
- `canonical_hedge_open_real_overlay` + panel list hit
- Tab-switch smoke with away banner

---

## 5. F15-B observation (P6B-R)

After `p6/seed-dual-price-status` (0.04908 / 0.04883): API seed OK; **`hlmLinesList` / trade box empty in headless** — reproduces weak UI parity (P6C scope). Not closed.

---

## 6. F26 reassessment

| Item | Assessment |
|------|------------|
| Prior gap | P6 shell + bridge, not `research_charts.html` |
| P6B | **Partial closure** — Playwright uses **canonical parent** `research_charts.js`, TRP iframe, context menu attempt, `HlmHedgeManager` assign |
| Remaining | Full pointer/drag on REAL exit overlays (P6D), not `simulateHlmExitDragRelease` acceptance |

**F26 remains CONFIRMED_OPEN** for full pointer/parent parity; dashboard **parent** is now exercised.

---

## 7. Acceptance matrix

| ID | Result | Notes |
|----|--------|-------|
| P6B-A | PASS | P6A preserved; bundle 424 |
| P6B-B | PASS | Documented above |
| P6B-C | PASS | Harness + 2 browser runs |
| P6B-D | PASS | isolation-proof |
| P6B-E | PASS | Template/assets |
| P6B-F | PASS | Chart + HLM init |
| P6B-G | PASS | REAL tab browser |
| P6B-H | PASS | SIM tab browser |
| P6B-I | PASS | LIVE lane (assign intercept / manager) |
| P6B-J | PASS | SIM lane via assign after SIM tab (explicit `drawing_lane: sim`) |
| P6B-K | PASS | full_hedge setup |
| P6B-L | **FAIL** | UI start does not arm session; API fallback required |
| P6B-M–O | PASS | Worker, hedge, overlay evidence |
| P6B-P | PASS | Tab switch smoke |
| P6B-Q | PASS | No spurious posts on tab switch |
| P6B-R | PASS | F15-B observed, not fixed |
| P6B-S | PASS | 424 / 13 deselected |
| P6B-T | PASS | Fake OM only |

**No `HLM_SEPARATION_P6B_ORIGINAL_DASHBOARD_BROWSER_INTEGRATION_VERIFIED` tag** (mandatory P6B-L failed).

---

## 8. Regressions

| Gate | Result |
|------|--------|
| Canonical bundle | **424 passed**, 13 deselected (`/tmp/hlm_reg_p6b.txt`) |
| P6A module | **4 passed** |
| P6B contract pytest | **1 passed** |
| P6B browser pytest | **1 passed** (2-run mjs, ~90s) |

---

## 9. Changed files

- `hlm_p5_production_chart_failure_harness_v1.py` — P6B mode, fixtures, `build_router`
- `hlm_p6b_original_dashboard_harness_v1.py` — entrypoint
- `hlm_separation_p6b_original_dashboard_browser_e2e.mjs` — E2E
- `test_hlm_separation_p6b_original_dashboard_browser_v1.py`
- This report + register update

---

## 10. P6C–P6E blockers

- P6B-L: headless **START REAL TRADING** button → session arm
- P6C: F15-B UI dual-price list; F15-A chart parity
- P6D: REAL drag / pointer suite
- P6E: Full A–R productive acceptance

---

## 11. Safety

Zero production exchange writes, deploys, or restarts. No strategy semantics changes. P6A `drawing_lane` forwarding preserved.