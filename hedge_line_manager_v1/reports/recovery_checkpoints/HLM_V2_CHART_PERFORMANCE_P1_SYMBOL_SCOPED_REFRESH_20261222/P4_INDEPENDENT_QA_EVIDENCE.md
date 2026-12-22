# Chart Performance P4 — Independent QA evidence

**Baseline:** `63752eb4` (P3 checkpoint) · **Branch:** `feature/hlm-v2-chart-performance-refresh-dev`  
**Assignment:** `HLM_V2_CHART_PERFORMANCE_P4_FINAL_CHECKPOINT`  
**Mode:** CONTROLLED · DEV_ONLY · technical QA passed (archive review)

## Candidate diff (verified)

`hlm_hedge_manager_v1.js` — exactly three call-site updates:

- Assign → `refreshRealState(symU, { full: true, worker_tick: false })`
- Clear → `refreshRealState(symU, { full: true, worker_tick: false })`
- START → `await refreshRealState(sym, { full: true, worker_tick: false })`

`realStatePostBody` global default `worker_tick: opts.worker_tick !== false` for unspecified opts **unchanged**.

## Functional intent

Display paths request **full** session payload for confirmed UI without blocking on HTTP-thread `process_real_worker_tick`. Trading progression remains on autonomous worker / priority-wake (backend), not on these refreshes.

## Regression (executed on candidate)

| Gate | Result |
|------|--------|
| `node dashboard/tests/test_hlm_chart_p1_symbol_scoped_refresh_v1.js` | **PASS** |
| `node dashboard/tests/test_hlm_chart_p2_real_state_trailing_v1.js` | **PASS** |
| `node dashboard/tests/test_hlm_chart_p3_drag_end_overlay_retry_v1.js` | **PASS** |
| `node dashboard/tests/test_hlm_chart_p4_confirmed_state_refresh_v1.js` | **PASS** |

## START / hedge dispatch (existing pytest, not modified)

Full module: `test_hlm_p1hfld_real_hedge_dispatch_v1.py` → **11 passed, 3 failed** (same class as pre-P4 chart-perf line).

Priority path proof: **`test_priority_ws_e2e_single_hedge_create` PASS** (hedge create via worker without frontend HTTP tick).

## Classified non-blocking pytest failures (transparent)

Failures are **backend test-module** issues; **no** chart-perf JS diff touches worker bridge. Re-run on P4 candidate worktree @ `63752eb4` + P4 diff:

| Test | Individual re-run | Observation |
|------|-------------------|-------------|
| `test_priority_ws_duplicate_wake_no_second_hedge` | **FAIL** (reproduced) | Assertion on duplicate-wake guard; unchanged vs suite run |
| `test_trigger_crossed_blocks_submit` | **FAIL** (reproduced) | Trigger-crossed submit guard; unchanged vs suite run |
| `test_execution_fault_recorded_on_p1hfg_crash` | **FAIL** (reproduced) | `TypeError: '>' not supported between instances of 'MagicMock' and 'int'` in `ensure_worker_accounting_matches_session` — fixture/mock drift, not START refresh behaviour |

**Note on “third baseline”:** In the full-module run, all three failures appear together; the **third** (`test_execution_fault_recorded_on_p1hfg_crash`) was **not** re-validated as a separate gate during P3 checkpoint (only the P1–P3 node suite). For P4 finalization it **was** run individually and reproduces the `MagicMock` comparison error above. **Not fixed** in chart-perf scope (operator-classified non-blocking).

## Verdict

**P4 technical QA PASS** — approved minimal diff, regressions green, classified pytest failures documented and out of scope.

Browser / pool acceptance: **PENDING** (unchanged).