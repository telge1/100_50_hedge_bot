# HLM v2 Chart Performance P1 — symbol-scoped refresh QA pending

**Status:** `HLM_V2_CHART_PERFORMANCE_P1_SYMBOL_SCOPED_REFRESH_QA_PENDING`  
**Baseline (DEV_VERIFIED):** `deadae76` · tag `HLM_V2_TG44_PENDING_INTENT_AND_RECOVERY_STATUS_FIX_DEV_VERIFIED_20261222`  
**Operator baseline release:** `TG44_PENDING_INTENT_AND_RECOVERY_STATUS_FINALIZATION_COMPLETE` · `TG44_EXISTING_RECOVERY_PATH_OFFLINE_VERIFIED` · `HLM_V2_EXISTING_TEST_FAILURES_NON_BLOCKING`  
**Operating mode:** CONTROLLED · DEV_ONLY · **not committed / not pushed**

## Package 1 only (minimal diff)

| File | Change |
|------|--------|
| `dashboard/static/js/research/research_charts.js` | `refreshOverlaysForSymbol(symbol, opts)` — symbol-clear defaults unchanged; HLM `{ sourceAction: "hlm-overlay-refresh", skipCoalesce: false, symbolClearGen: null }` |
| `dashboard/static/js/research/hlm_hedge_manager_v1.js` | `scheduleProductiveOverlayRefresh` + `refreshRealState` immediate pending-entry → `__researchRefreshOverlaysForSymbol`; missing fn → `no_refresh_fn` (no all-panes fallback) |
| `dashboard/tests/test_hlm_chart_p1_symbol_scoped_refresh_v1.js` | Productive wiring asserts + T1.1–T1.5 harness |

**Untouched:** `refreshOverlaysVisible`, poll/forming timers, pool kernels, orderbook/delta/price paths, backend workers, TG44 recovery.

**Out of scope (explicit):** Historical-retirement `test_real_dry_run_full_lifecycle.py` ImportError — **not** corrected in P1.

## Liquiditätspool / Marktdaten

Keine Änderungen an Pool-Berechnung, Publisher, Timern oder regulären Overlay-Refresh-Pfaden außerhalb des HLM-produktiven Symbol-Dispatchs.

## Regression (2026-12-22)

### P1 targeted

```bash
node dashboard/tests/test_hlm_chart_p1_symbol_scoped_refresh_v1.js
```

**Result:** **PASS**

### TG44 adjacent battery (no new Python regressions)

```bash
cd dashboard && PYTHONPATH=../src:. ../.venv/bin/python -m pytest \
  research_charts/tests/test_hlm_tg44_dynamic_be_pending_intent_finalize_v1.py \
  research_charts/tests/test_hlm_tg44_amend_fill_race_v1.py \
  research_charts/tests/test_hlm_composite_execution_identity_v1.py \
  research_charts/tests/test_hlm_tg44_partial_tp_retirement_worker_ws_v1.py -q
```

**Result:** **44 passed**

### Classified baseline failures (must remain identical — verified)

**P1 candidate vs `deadae76` clean tree:** same failure set (stash A/B compare).

| # | Item | Class |
|---|------|--------|
| 1 | `test_isolated_worker_feature_flag_remains_off` | env: `HLM_V2_ISOLATED_PRIVATE_WS_WORKER=1` vs flag-off expectation |
| 2 | `test_isolated_worker_default_off` | same |
| 3 | `test_long_primary_complete_trading_chain_integration_v1` | nine-step worker-ON baseline |
| 4 | `test_tg9_sync_persists_both_confirmed_legs` | `HLM_FORBID_LIVE_EXCHANGE_WRITES` blocks trading-stop submit |
| 5 | `test_independent_native_exit_drag_paths` | same |
| 6 | `test_real_dry_run_full_lifecycle.py` **collection** ImportError (`_patch_exchange_bundle_for_tests`) | historical retirement harness — **not fixed in P1** |

Explicit run (items 1–5): **5 failed** on both baseline and P1 candidate (~13.7s).

### Mandatory section-1 + BE overlay (worker OFF)

**119 passed, 2 failed** (BE pair only) — unchanged vs baseline expectation for forbid-writes env.

## Evidence summary

| Class | Status |
|-------|--------|
| P1 Node tests | **EXECUTED — PASS** |
| TG44 pytest subset | **EXECUTED — PASS** |
| Baseline failure parity | **EXECUTED — IDENTICAL** |
| Browser / multi-symbol REAL chart | **PENDING** |
| Production :3000 static | **NOT AUTHORIZED** |
| Commit / push | **NOT AUTHORIZED** |

**STOP** — independent operator QA before DEV_VERIFIED finalization.