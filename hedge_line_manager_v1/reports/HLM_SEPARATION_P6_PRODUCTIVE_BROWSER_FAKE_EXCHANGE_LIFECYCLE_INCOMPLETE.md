# HLM Separation P6 — Productive dashboard browser + fake-exchange lifecycle (INCOMPLETE)

**Status:** **INCOMPLETE** — partial browser evidence collected; **no** `HLM_SEPARATION_P6_*_VERIFIED` tag (mandatory full A–R / REAL lifecycle / pointer gates not satisfied).

**Starting checkpoint:** `fd710bac` · tag `HLM_SEPARATION_P5_CANONICAL_DUAL_PRICE_STATUS_REGRESSION_VERIFIED`  
**Ending working tree:** uncommitted (this report + harness/shell/browser tests + `live_get` fix)

---

## 1. Runtime and exchange isolation

| Check | Result | Evidence |
|-------|--------|----------|
| Isolated temp root per run | PASS | `/tmp/hlm-p6-sep-*` in browser report |
| `HLM_FORBID_LIVE_EXCHANGE_WRITES=1` | PASS | `isolation_proof.json` |
| `HLM_TEST_ALLOW_EXCHANGE_MOCK=1` | PASS | same |
| Fake exchange at canonical OM boundary | PASS | P5 `P5IncidentFakeOM` via harness |
| No production API key | PASS | `no_production_credentials: true` |
| No production deploy/restart | PASS | harness-only :3226 |

API: `GET /api/research/e2e/isolation-proof` (P6 harness only, `HLM_E2E_P6_SEPARATION=1`).

---

## 2. Browser execution evidence

| Asset | Path |
|-------|------|
| Playwright E2E | `hedge_line_manager_v1/tools/hlm_separation_p6_productive_browser_e2e.mjs` |
| Productive shell (P4 tabs + lane overlay filter) | `hedge_line_manager_v1/tools/hlm_separation_p6_productive_e2e_shell.html` |
| Harness | `dashboard/research_charts/scripts/hlm_p5_production_chart_failure_harness_v1.py` (+ P6 routes) |
| Evidence dir | `hedge_line_manager_v1/reports/recovery_checkpoints/HLM_SEPARATION_P6_BROWSER_E2E/` |
| Report JSON | `.../p6_browser_report.json` |
| Screenshots | `01_real_tab_initial.png` … `04_dual_price.png` |

**Note:** Shell uses productive `hlm_hedge_manager_v1.js` + TRP `pane.html`, **not** full `research_charts.html` multi-pane (F26 gap remains).

---

## 3. Acceptance matrix A–R (original §5.7 semantics)

| ID | Requirement (summary) | Method | Result | Evidence |
|----|----------------------|--------|--------|----------|
| A | REAL tab default / REAL panel | Browser | **PASS** | `p6_browser_report.json` · screenshot 01 |
| B | REAL prepare / assign (browser) | Browser + assign intercept | **PARTIAL** | F21 REAL lane PASS; full prepare→confirm chain **BLOCKED** (worker) |
| C | REAL hedge order path | Integrated | **BLOCKED** | `worker_wait_timeout` |
| D | REAL confirmation workflow | Integrated | **BLOCKED** | no confirmed fake-exchange orders in run |
| E | SIM tab / SIM panel | Browser | **PASS** | screenshot 02 |
| F–H | SIM lane assign | Browser | **PASS** | `drawing_lane: sim` on context/fallback assign |
| I | Tab switch presentation-only | Browser + code path | **PASS** | no assign API on tab click |
| J | Lane-visible overlays | Shell filter + panels | **PASS (partial)** | panel isolation PASS; not full `research_charts.js` sync |
| K–L | SIM lab / reset vs REAL | Not exercised | **NOT TESTED** | deferred |
| M | Active REAL while on SIM tab | Browser | **PARTIAL** | away banner PASS; **no** confirmed REAL orders (worker blocked) |
| N | REAL intact on tab switch | Snapshot | **PASS (weak)** | empty `order_map` in this run |
| O–P | Worker/execution on tab switch | Integrated | **BLOCKED** | worker timeout |
| Q | No exchange writes from tab/SIM UI | Fake-exchange posts | **PASS** | post count stable |
| R | Reload / drag-state | Contract | **NOT TESTED** | reload drag not in P6 script |

---

## 4. REAL / SIM / dual-price / pointer / worker

| Area | Result |
|------|--------|
| F21 REAL/SIM `drawing_lane` | **BROWSER PASS** (network capture on assign) |
| F22 tab/panel isolation | **PASS** (productive shell); overlay chart diff not exercised on REAL exits |
| F15-B dual price | **API PASS** (`0.04908` / `0.04883` via seed); **UI FAIL** — seeded line not in `hlmLinesList` after refresh (suppression/visibility) |
| F12–F18 pointer/drag | **BLOCKED** — no `hedge_open_real` overlay without worker fill chain |
| Worker/coordinator in browser run | **BLOCKED** — `worker_wait_timeout` after `live/start` + synthetic long fill |
| F24 `live_get` / `UnboundLocalError` | **FIXED** — `ws` initialized before `close_rest_offset_status_for_preview` when preview missing |

---

## 5. Defect reclassification (P6 evidence)

| ID | Prior | P6 classification | Notes |
|----|-------|-------------------|-------|
| F12–F14 | Open / partial | **BLOCKED** in P6 shell | needs post-hedge-fill REAL overlays + pointer suite |
| F15-A | REGRESSION (API) | **NOT RE-TESTED** in browser | no confirmed TP overlay drag |
| F15-B | REGRESSION (API) | **BROWSER API PASS / UI FAIL** | seed endpoint + status GET; panel list omit |
| F16–F18 | IMPLEMENTED_UNVERIFIED | **BLOCKED** | no draggable REAL exit in harness run |
| F20 | HYPOTHESIS | **HYPOTHESIS** | unchanged |
| F21 | REGRESSION (P4 contract) | **BROWSER VERIFIED** | P6 Playwright assign |
| F22 | REGRESSION (P4 contract) | **PARTIAL BROWSER** | tabs/panels/shell filter; not full dashboard |
| F23 | Open | **NOT TESTED** | — |
| F24 | Known | **REGRESSION_FIX** | `hlm_live_service_v1.live_get` |
| F25–F28 | Open | **UNCHANGED / BLOCKED** | full dashboard + worker lifecycle still required |

---

## 6. Regression gates (vs P5)

| Gate | P5 | P6 |
|------|----|----|
| Canonical bundle | 424 passed, 13 deselected | **424 passed**, 13 deselected (`/tmp/hlm_reg_p6.txt`) |
| P0–P5 separation + chart | 60 passed | **62 passed** (+2 P6 module tests; full sep bundle **68** with integrated coordinator file duplicated in sep run) |
| P0–P6 separation (incl. browser E2E) | — | **62** tests in `test_hlm_separation_p*` + chart (**68** with `test_hlm_p6_integrated` counted once in combined run) |
| Coordinator shadow + P5 enf + P6 | 22 passed | **22 passed** |
| F40 | unchanged | unchanged |

Commands:

```bash
env -u HLM_TRADE_COORDINATOR_ENFORCEMENT HLM_AUDIT_READ_ONLY=1 HLM_FORBID_LIVE_EXCHANGE_WRITES=1 \
  bash hedge_line_manager_v1/tools/hlm_run_regression_bundle.sh \
  /home/telgenbuescher/projects/spread_recovery_hedge_short_dev p6 /tmp/hlm_reg_p6.txt

PYTHONPATH=dashboard:.. dashboard/.venv_test/bin/python3 -m pytest \
  dashboard/research_charts/tests/test_hlm_separation_p*.py \
  dashboard/research_charts/tests/test_hlm_canonical_chart_lines_v1.py -q

PYTHONPATH=research_charts:.. dashboard/.venv_test/bin/python3 -m pytest \
  research_charts/tests/test_hlm_trade_coordinator_p4_shadow_v1.py \
  research_charts/tests/test_hlm_trade_coordinator_p5_enforcement_v1.py \
  research_charts/tests/test_hlm_p6_integrated_state_machine_e2e_v1.py -q
```

---

## 7. Changed files (P6 scope)

- `dashboard/research_charts/hlm_live_service_v1.py` — F24 `live_get` `ws` binding
- `dashboard/research_charts/scripts/hlm_p5_production_chart_failure_harness_v1.py` — P6 routes, isolation proof, dual-price seed, `hlm/status` GET
- `hedge_line_manager_v1/tools/hlm_separation_p6_productive_e2e_shell.html` — P4 tabs, SIM lab, overlay lane filter, pane operator-mode sync
- `hedge_line_manager_v1/tools/hlm_separation_p6_productive_browser_e2e.mjs` — Playwright acceptance runner
- `dashboard/research_charts/tests/test_hlm_separation_p6_productive_browser_fake_exchange_v1.py` — pytest wrapper

---

## 8. Production readiness

**NOT READY** for production REAL-money verification.

**Remaining blockers:** full productive `research_charts.html` browser lifecycle (M–P), confirmed-order tab-switch proof, F15-B status panel browser parity for suppressed/seeded lines, pointer/drag on REAL exit overlays (F12–F18), F27 fake-exchange TP/RH seed parity with production worker path.

---

## 9. Safety confirmations

- **Zero** real Bybit exchange writes (fake OM + forbid flags)
- **Zero** production restarts / deployments
- **No** change to canonical hedge strategy or order semantics (except F24 crash fix in `live_get`)

**No Git commit or VERIFIED tag** — mandatory integrated browser lifecycle and complete A–R evidence not met.