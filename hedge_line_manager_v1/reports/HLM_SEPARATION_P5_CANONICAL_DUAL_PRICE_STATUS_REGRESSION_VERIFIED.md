# HLM Separation P5 — Canonical Dual-Price Status Correction

**Status:** REGRESSION_VERIFIED (API + panel JS contract + pytest behavior)  
**Not claimed:** BROWSER_VERIFIED / E2E_VERIFIED (deferred to P6)  
**Base commit:** `f7f8ceb1` (`HLM_SEPARATION_P4_PRODUCTIVE_SIM_REAL_UI_ISOLATION_VERIFIED`)  
**P5 commit:** _(see git tag below)_  
**Tag:** `HLM_SEPARATION_P5_CANONICAL_DUAL_PRICE_STATUS_REGRESSION_VERIFIED`  
**Date:** 2026-12-08  
**Scope:** F15-B only. No deploy. No REAL exchange writes.

---

## 1. Original F15-B definition (register)

From `HLM_MASTER_FORENSIC_DEFECT_REGISTER.md` §F15:

- **Symptom:** Partial TP status showed **drawing price 0.04908** while exchange trigger was **0.04883** (`hlm/status` at 2026-12-08 12:22:47Z).
- **Track A (chart overlay):** P3 — use `order_map.confirmed_trigger_price` in overlay builders (**REGRESSION_VERIFIED** in unit tests).
- **Track B (status panel):** P5 — `list_hedge_lines` exposes `price` + `exchange_trigger_price`; UI must present both distinctly and use canonical exchange trigger for operator-facing summaries where appropriate.

---

## 2. Root cause (reproduced)

| Layer | Finding |
|-------|---------|
| API | `list_hedge_lines` already emitted `price` (geometry) and often `exchange_trigger_price` from drawing metadata, but **did not prefer** `order_map.confirmed_trigger_price` when metadata was stale. |
| UI | `renderPanel` **Aktionslinien** list displayed **only** `row.price`. |
| UI | Trading box (`hlmHedgeTpPx`, etc.) preferred `trigger_price_exchange` from preview without checking `exchange_trigger_price` on the same action line. |
| P4 regression | `renderTradingBoxFromPreview` still mirrored REAL entry fields into SIM inputs (removed in P5 as isolation hygiene). |

**Not a missing exchange trigger in storage** — dual fields existed; **presentation and SSOT merge** were wrong.

---

## 3. Canonical dual-price data flow

### Before

```mermaid
flowchart LR
  subgraph producers
    D[drawing.price]
    M[meta.hlm_exchange_trigger_price]
    O[order_map.confirmed_trigger_price]
  end
  subgraph api
    L[list_hedge_lines]
  end
  subgraph ui
    P[hlmLinesList: price only]
    T[Trading box: trigger_price_exchange]
  end
  D --> L
  M --> L
  O -.->|often not merged| L
  L --> P
  preview --> T
```

### After

```mermaid
flowchart LR
  D[drawing.price] --> L[list_hedge_lines.price]
  O[order_map.confirmed_trigger_price] --> C[_canonical_exchange_trigger_for_status_line]
  M[meta.hlm_exchange_trigger_price] --> C
  C --> L[exchange_trigger_price]
  L --> P[formatHlmStatusLinePrices: Chart + Exch]
  AL[action_lines] --> X[canonicalPreviewLineExchangePrice]
  X --> T[hlmHedgeTpPx etc.]
```

---

## 4. Exact changes

| File | Change |
|------|--------|
| `dashboard/research_charts/hlm_hedge_service_v1.py` | `_canonical_exchange_trigger_for_status_line`; enrich `list_hedge_lines` from REAL `order_map`; single preview/session load per call |
| `dashboard/static/js/research/hlm_hedge_manager_v1.js` | Dual-price format in lines list; canonical exchange price for trading box cards; drop REAL→SIM mirror in `renderTradingBoxFromPreview` |
| `dashboard/research_charts/tests/test_hlm_separation_p5_canonical_dual_price_status_v1.py` | **6** behavior tests |
| `hedge_line_manager_v1/reports/HLM_MASTER_FORENSIC_DEFECT_REGISTER.md` | §5.8, F15-B status |

**Unchanged:** Chart overlay pipeline (F15-A), P4 tab/lane isolation, execution/worker/coordinator logic.

---

## 5. Fixture price examples

| Scenario | `price` (chart) | `exchange_trigger_price` | UI list text |
|----------|-----------------|--------------------------|--------------|
| F15 incident | `0.04908` | `0.04883` | `0.04908 · Exch 0.04883` |
| Aligned | `0.04920` | `0.04920` | `0.04920` |
| SIM draft only | `0.04700` | `null` | `0.04700` |
| Stale meta | `0.04908` meta `0.04908` | order_map `0.04883` | API + UI use **0.04883** exchange |

---

## 6. REAL / SIM isolation

- `order_map` enrichment matches **`drawing_id`** only — no cross-line contamination (test `test_p5_order_map_does_not_cross_contaminate_unrelated_sim_line`).
- SIM-lane `list_hedge_lines` filter unchanged (`hedge_line_visible_for_active_setup`).
- P4 operator mode, `drawing_lane`, overlay filters — **untouched**.

---

## 7. Acceptance matrix (P5-A–P5-M)

| ID | Result | Evidence |
|----|--------|----------|
| P5-A | PASS | Incident decimals in pytest |
| P5-B | PASS | §3 this report |
| P5-C | PASS | Distinct fields when divergent |
| P5-D | PASS | order_map SSOT |
| P5-E | PASS | SIM unbound → null exchange |
| P5-F | PASS | drawing_id gate |
| P5-G | PASS | `hlm_status` integration |
| P5-H | PASS | status lines on workspace load |
| P5-I | PASS | P5 did not alter tab handlers |
| P5-J | PASS | no synthetic fill |
| P5-K | PASS | regressions below |
| P5-L | PASS | no execution edits |
| P5-M | PASS | audit env only |

---

## 8. Regression results (vs P4 baseline)

| Gate | P4 baseline | P5 |
|------|-------------|-----|
| Canonical bundle | 424 passed | **424 passed** (`/tmp/hlm_reg_p5.txt`) |
| P0–P4 separation + chart | 54 passed | **60 passed** (+6 P5) |
| Coordinator shadow + P5 enf + P6 module | 22 passed | **22 passed** |
| F40 | Pre-existing fixture | **unchanged** |

---

## 9. Remaining blockers / not tested

- **P6:** Live browser verification of status list + trading box during amend/worker lifecycle.
- **F12–F18:** Pointer/drag — not closed.
- **F23/F24:** Latent status API exceptions — still P5-adjacent backlog.
- **Suppressed TP hline:** Canonical-bound promoted lines **omitted** from `list_hedge_lines` (P3A) — operators see REAL TP via overlay/canonical row only.

---

## 10. P6 readiness

P5 delivers **correct dual-price status transport and panel rendering contract**. P6 should validate:

- Productive dashboard refresh during fake-exchange REAL lifecycle.
- Tab switch with divergent prices visible only in correct lane.
- Pointer/drag + worker updates do not collapse exchange vs chart display.

**No production restart, deployment, or REAL exchange writes in P5.**