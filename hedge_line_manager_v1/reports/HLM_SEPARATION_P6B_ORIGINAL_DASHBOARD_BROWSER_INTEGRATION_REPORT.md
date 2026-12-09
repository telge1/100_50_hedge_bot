# HLM Separation P6B — Original Dashboard Browser Integration

**Status:** **VERIFIED** — P6B-L UI-only REAL start closed; tag `HLM_SEPARATION_P6B_ORIGINAL_DASHBOARD_BROWSER_INTEGRATION_VERIFIED`.

**Starting checkpoint:** `06c956d8` / `HLM_SEPARATION_P6A_CANONICAL_WORKER_FAKE_EXCHANGE_LIFECYCLE_VERIFIED`  
**P6B-L checkpoint:** resolves `a741808e` partial P6B; P6B-L harness fixes on current branch.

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

## 2. P6B-L — UI START trace (root cause)

| Step | Expected | Observed (instrumented run) |
|------|----------|-----------------------------|
| A–B | REAL tab; START visible when ready | `hlmTabBtnReal`; `start_trace.click.visible: true` |
| C–D | `bindLivePreview` + click handler | `__HLM_TRADE_ENTRY_BOUND`; POST dispatched |
| E–F | Preview variant + `ready_for_start` | After canonical sync: variant **A**, `readyForStart: true` |
| G | `window.confirm` for REAL start | Playwright `dialog.accept()` |
| H–I | POST `/api/research/hlm/live/start` from UI | `start_trace.dispatched: true`, status 200 |
| J–L | Session + worker lifecycle | `real_session_active`; hedge overlay after fill |

**Prior failure (`api_fallback_after_ui_click`):**

1. **Harness defect** — test runner called API `live/preview/prepare` and injected `__HLM_LIVE_LAST_PREVIEW` instead of waiting for productive `runCanonicalLiveSync` after hedge assign + PREPARE LONG.
2. **Harness defect** — fake `LiveExchangeSnapshot` forced readiness **variant B** with `long_qty=0`. Productive UI START sent adopt-confirmed variant B payload → backend **`adopt_no_long_on_exchange`** (correct). Runner API fallback used explicit variant **A** and masked the gap.
3. **Not a production START defect** — click handler invoked; safety gates respected.

**Classification:** test fixture / harness configuration (**B**), not productive application defect.

---

## 3. Template identity (P6B-E)

Evidence: `recovery_checkpoints/HLM_SEPARATION_P6B_BROWSER_E2E/p6b_browser_report.json`

- `pageUrl`: `/live-charts/research`
- `hasShellMarker`: false (no `__e2ePlaceHline`)
- `researchChartsScript`: `/static/js/research/research_charts.js?v=hlm-canonical-chart-lines-20261208`
- `researchCss`: `/static/css/research.css?v=hlm-p6f-exit-sync-v1`
- `template_path`: `dashboard/templates/research_charts.html`
- `GET /api/research/e2e/p6b/page-identity` → `not_p6_separation_shell: true`

---

## 4. Isolation (P6B-D, P6B-T)

- `HLM_FORBID_LIVE_EXCHANGE_WRITES=1`
- `HLM_TEST_ALLOW_EXCHANGE_MOCK=1`
- Fresh temp root per run; dynamic ports
- `exchange_post_count` stable on tab switch (smoke)
- No production credentials in evidence

---

## 5. Lifecycle (original dashboard UI + P6A worker)

Per successful run (2× clean):

- REAL/SIM tabs via **browser click**
- Toolbar hline + chart click; context menu dismissed before next hline (flake fix)
- LIVE hedge setup: 3 lines, `full_hedge`, `prep_lines: 3`
- **REAL start:** `hlmLiveStartBtn` → **`start_via: ui_click`**; `start_trace` shows HTTP 200 + `exchange_success: true` (variant A)
- No `api_fallback_after_ui_click`, no runner `live/start`, no seeded session
- Synthetic long fill → worker → `hedge_order_id` (e.g. `p5-oid-7002`)
- `canonical_hedge_open_real_overlay` + panel list hit
- Tab-switch smoke with away banner

---

## 6. F15-B observation (P6B-R)

After `p6/seed-dual-price-status` (0.04908 / 0.04883): API seed OK; **`hlmLinesList` / trade box empty in headless** — reproduces weak UI parity (P6C scope). Not closed.

---

## 7. F26 reassessment

| Item | Assessment |
|------|------------|
| Prior gap | P6 shell + bridge, not `research_charts.html` |
| P6B | **Partial closure** — Playwright uses **canonical parent** `research_charts.js`, TRP iframe, context menu attempt, `HlmHedgeManager` assign |
| Remaining | Full pointer/drag on REAL exit overlays (P6D), not `simulateHlmExitDragRelease` acceptance |

**F26 remains CONFIRMED_OPEN** for full pointer/parent parity; dashboard **parent** is now exercised.

---

## 8. Acceptance matrix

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
| P6B-L | **PASS** | UI START only; network + session evidence |
| P6B-M–O | PASS | Worker, hedge, overlay evidence |
| P6B-P | PASS | Tab switch smoke |
| P6B-Q | PASS | No spurious posts on tab switch |
| P6B-R | PASS | F15-B observed, not fixed |
| P6B-S | PASS | 424 / 13 deselected |
| P6B-T | PASS | Fake OM only |

**Tag:** `HLM_SEPARATION_P6B_ORIGINAL_DASHBOARD_BROWSER_INTEGRATION_VERIFIED`

---

## 9. Regressions

| Gate | Result |
|------|--------|
| Canonical bundle | **424 passed**, 13 deselected (`/tmp/hlm_reg_p6b_p6bL.txt`) |
| P6A module | **4 passed** |
| P6B contract pytest | **1 passed** |
| P6B browser pytest | **1 passed** (2-run mjs; asserts `start_via: ui_click`) |

---

## 10. Changed files (P6B-L)

- `hlm_separation_p6b_original_dashboard_browser_e2e.mjs` — canonical sync wait, UI START network evidence, no API fallback, ctx-menu dismiss
- `test_hlm_separation_p6b_original_dashboard_browser_v1.py` — assert P6B-L
- `hlm_p5_production_chart_failure_harness_v1.py` — snapshot variant A when flat (`long_qty=0`)
- This report + master register

---

## 11. P6C–P6E (still open)

- P6C: F15-B UI dual-price list; F15-A chart parity
- P6D: REAL drag / pointer suite
- P6E: Full A–R productive acceptance