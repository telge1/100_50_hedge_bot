# Independent QA — Frontend integration (P1–P4)

**Assignment basis:** `HLM_V2_PERFORMANCE_INTEGRATION_FRONTEND_TECHNICAL_QA_PASSED`  
**Integration candidate:** `0c054a5a6cb52c1ebcf9f6af282dec0f70e3fffe`  
**Canonical baseline:** `deadae76f916c1b4e58b71eed90f03e1740071c1`  
**Merge integration tip:** `d1992d87` (parents `6c51679a` + `fed940be`)  
**Mode:** CONTROLLED · DEV_ONLY · archive QA (no source edits by QA)

## 1. Candidate identity

| Check | Result |
|-------|--------|
| `hlm_hedge_manager_v1.js` @ `0c054a5a` vs P4 line `6c51679a` | **byte-identical** |
| `research_charts.js` @ `0c054a5a` vs `6c51679a` | **byte-identical** |
| Cumulative P1–P4 checkpoints preserved | **verified** (no frontend drift in merge) |

## 2. Dedicated frontend regressions (node)

Executed on integration archive @ `0c054a5a`:

| Test | Baseline `deadae76` | Candidate `0c054a5a` |
|------|---------------------|----------------------|
| `test_hlm_chart_p1_symbol_scoped_refresh_v1.js` | absent / RED | **PASS** |
| `test_hlm_chart_p2_real_state_trailing_v1.js` | absent / RED | **PASS** |
| `test_hlm_chart_p3_drag_end_overlay_retry_v1.js` | absent / RED | **PASS** |
| `test_hlm_chart_p4_confirmed_state_refresh_v1.js` | absent / RED | **PASS** |

## 3. Stale static assertion (not a functional regression)

**Test:** `test_hlm_p5a_ensure_real_poll_cadence_v1.py::test_refresh_coalescing_unchanged`

| Environment | Result |
|-------------|--------|
| Baseline `deadae76` | **PASS** (legacy early-return string present) |
| Candidate `0c054a5a` | **FAIL** (string replaced by P2 `mergeRealStateTrailingIntent`) |

**Classification:** Outdated static-text assertion. Productive behavior: single in-flight promise + P2 trailing merge verified by P2 node suite **PASS** on candidate. `skip_reason: "coalesced_pending"` remains in overlay path. **No corrective action in integration scope.**

## 4. Pool smoke — identical to canonical baseline

**Suite:** `test_frozen_pool_kernel_v1.py` + `test_chart_scanner_pools_v1.py` (same `POOLS_OB_DELTA_BOT_ROOT` / PYTHONPATH as controlled integration comparison).

| Ref | Passed | Failed |
|-----|--------|--------|
| `deadae76` | **25** | **15** |
| `0c054a5a` | **25** | **15** |

Failure identities **identical** (frozen-pool `test_loaded_pane_api_matches_at_decision_api` XRP/ADA/DOGE timestamp cases + `test_chart_current_t_parity[DOGEUSDT]`). **No new pool failures** vs canonical baseline.

## 5. Exclusions unchanged

Pool/orderbook/delta/market-data **code paths** not modified by frontend P1–P4. Browser / multi-pane acceptance **PENDING**.

## Verdict

**HLM_V2_PERFORMANCE_INTEGRATION_FRONTEND_TECHNICAL_QA_PASSED**