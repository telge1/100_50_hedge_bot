# HLM Final E2E Functional Acceptance — PASS

**Status:** `HLM_FINAL_E2E_FUNCTIONAL_ACCEPTANCE_PASS`  
**Branch:** `feature/hlm-state-machine-p6`  
**Basis:** `826c2b84` (Blocker Fix 05) + TEST ONLY harness steps 11–13  
**Regression:** **392 passed**, 13 deselected (`hlm_run_regression_bundle.sh`)

## E2E harness (`HLM_TRADE_COORDINATOR_ENFORCEMENT=1`)

| Step | Result |
|------|--------|
| 1–10 | **PASS** — entry, WS, hedge, partial TP, close-rest, coordinator scenarios A/B |
| 11 Long exit | **PASS** — productive WS queue + worker tick; `full_exit_confirmed`; `CONFIRMED_FLAT` long |
| 12 Reconciliation | **PASS** — flat long/short; no open orders; flat position lifecycle release |
| 13 S10 completed | **PASS** — `S10_COMPLETED` retained after session release (`setup_completed` + flat evidence) |

**Test module:** `dashboard/research_charts/tests/test_hlm_final_e2e_functional_acceptance_v1.py`

### Test limitations (not REAL / not live exchange verification)

This acceptance run is **isolated mock transport + enforcement ON**. It does **not** prove production live exchange behavior.

| Limitation | Why it exists |
|------------|----------------|
| **Worker ledger seeded for long entry** | Step 3 promotes entry via `inject_ws_message_for_tests` (reconcile path only). Step 11 re-enqueues the entry fill on the **productive** WS queue so the worker ledger can apply `MAIN_LONG_CLOSE` without changing step 3 assertions. |
| **Scenario B ledger vs fake OM discrepancy** | Scenarios B and A run sequentially on one worker ledger; only session + OM state is restored for A. Final short flatten uses **worker `accounting.short_qty`** after scenario A (often `100`), not necessarily `om._short_qty` (`200`). |
| **Temporary flat-reconcile gating restore** | Fixture forces `needs_flat_position_lifecycle_reconcile → False` during steps 1–10 to avoid premature flat release. Step 12 wraps flat reconcile with a `patch` restoring the real predicate for that call only. |
| **13 deselected regression tests** | Bundle filter: `-k "not test_selected_pytest_modules and not browser_e2e"` (meta/module-selection and browser E2E tests excluded from the 392-count bundle). |
| **`setup_completed` after flat release** | Flat reconcile clears hedge lifecycle; S10 retention uses `setup_completed` + flat evidence per central snapshot rules — not a substitute for a full live trade tear-down audit. |

No production strategy or hedge-cycle logic changes for steps 1–10.

## Regression bundle

```bash
hedge_line_manager_v1/tools/hlm_run_regression_bundle.sh <ROOT> <label> <out>
# 392 passed, 13 deselected
```

Final E2E module (run separately or in CI):

```bash
cd dashboard && PYTHONPATH=research_charts:.. python -m pytest research_charts/tests/test_hlm_final_e2e_functional_acceptance_v1.py -q
```