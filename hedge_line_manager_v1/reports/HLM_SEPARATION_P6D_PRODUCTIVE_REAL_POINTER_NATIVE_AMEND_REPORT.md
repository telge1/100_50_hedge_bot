# HLM Separation P6D — Productive REAL Pointer + Native Amend

**Status:** **VERIFIED** — original `/live-charts/research` browser pointer acceptance; tag `HLM_SEPARATION_P6D_PRODUCTIVE_REAL_POINTER_NATIVE_AMEND_VERIFIED`.

**Resume checkpoint:** `89fc544a` / `HLM_SEPARATION_P6C_AUTHORITATIVE_REAL_PRICE_DISPLAY_VERIFIED`

---

## 1. Objective

Close production pointer failure: after automatic Hedge Fill, operator could not move orange Partial TP and violet Re-Hedge via physical mouse (F12–F13, F16–F18, F25–F28).

| Constraint | Preserved |
|------------|-----------|
| P6B-L UI-only START | `start_via: ui_click` |
| P6C harness / authoritative prices | extended, not replaced |
| Worker-driven long + hedge fill + automatic TP/RH | no seeded final order_map |
| Fake exchange only | `HLM_FORBID_LIVE_EXCHANGE_WRITES` |
| Playwright pointer only | no `simulateHlmExitDragRelease` / direct amend API in tests |

---

## 2. Root cause (confirmed)

| ID | Root cause | Fix |
|----|------------|-----|
| **F12 / F17** | `chart.js` `onPointerDown` treated canonical `hlm-exit` overlays with `drawing_id` as obsolete **user** SIM hlines and returned early when REAL TP/RH present (`isUserDrawing` + `hedge_close_25` / `re_hedge_50` guards) — **no drag_start** on orange/violet | Skip SIM prep guards when `isHlmExitOverlay(p)` |
| **F16** | `detectDragMode` omitted `hedge_close_25_real` / `re_hedge_real` handle branch (handle hit parity with red hedge) | Include kinds in HLM exit handle path |
| **Fake TP amend confirm (P6D acceptance)** | P5 fake OM reset partial-TP `triggerPrice` to stale `exchange_confirmed_trigger` after amend via `_apply_partial_tp_exchange_rounding` | On amend, update `exchange_confirmed_trigger` and clear `tp_created_mono` |
| **E2E geometry** | Drag target X outside plot interaction band; TP amend preflight `trigger_direction: up` requires trigger above fake last **0.04935** | Pointer drag uses handle X; TP targets **≥ 0.04940** |

---

## 3. Artifacts

| Item | Path |
|------|------|
| Browser E2E | `hedge_line_manager_v1/tools/hlm_separation_p6d_productive_pointer_browser_e2e.mjs` |
| Pointer trace | `hlm_separation_p6d_original_dashboard_pointer_instrumentation.js` |
| Pytest | `research_charts/tests/test_hlm_separation_p6d_productive_pointer_browser_v1.py` |
| Evidence | `recovery_checkpoints/HLM_SEPARATION_P6D_BROWSER_E2E/p6d_browser_report.json`, `run_*/*.png` |

**Mandatory browser steps (2× clean runs):** red hedge stop 3× amend → hedge fill → single orange/violet → 3× TP + 3× RH pointer drags → interleaved → reject revert → delayed confirm → SIM/REAL tab return drag.

---

## 4. Production code touched

- `dashboard/static/research_trp/chart.js` — REAL exit overlay pointer-down + drag mode
- `dashboard/research_charts/scripts/hlm_p5_fake_exchange_v1.py` — partial-TP amend confirm fidelity
- `hedge_line_manager_v1/tools/hlm_separation_p6b_original_dashboard_browser_e2e.mjs` — plot-relative pointer targets
- P6D E2E script (thresholds, authoritative TP trigger read)

---

## 5. Regression gates

| Gate | Result |
|------|--------|
| Canonical bundle | **424 passed**, 13 deselected (`/tmp/hlm_reg_p6d_bundle.txt`) |
| P6 productive browser (P6A module) + coordinator enforcement | **9 passed** |
| P6D browser E2E (local) | **2× PASS** (`verified: true`, port 3320) |
| P6D pytest | `test_hlm_separation_p6d_productive_pointer_browser_v1.py` (2× browser via subprocess) |

**Not claimed:** P6E full lifecycle; production deploy; live exchange writes.

---

## 6. Tag

`HLM_SEPARATION_P6D_PRODUCTIVE_REAL_POINTER_NATIVE_AMEND_VERIFIED`