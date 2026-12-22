# P4 — Confirmed-state HTTP refresh without worker tick (Package 2)

**Assignment:** `HLM_V2_CHART_PERFORMANCE_P3_CHECKPOINT_AND_P4_IMPLEMENTATION` (Section B)  
**Baseline:** P3 checkpoint `63752eb4` · branch `feature/hlm-v2-chart-performance-refresh-dev`  
**Operating mode:** CONTROLLED · DEV_ONLY  
**Status:** `P4_TECHNICAL_QA_COMPLETE_BROWSER_ACCEPTANCE_PENDING`  
**Independent QA:** [P4_INDEPENDENT_QA_EVIDENCE.md](./P4_INDEPENDENT_QA_EVIDENCE.md)

## Scope (approved)

`hlm_hedge_manager_v1.js` only — three `refreshRealState` call sites:

| Site | Change |
|------|--------|
| Assign (post chart assign) | `{ full: true, worker_tick: false }` |
| Clear (post chart clear) | `{ full: true, worker_tick: false }` |
| START (post successful live start) | `{ full: true, worker_tick: false }` |

`realStatePostBody` default for unspecified `worker_tick` on full requests remains `opts.worker_tick !== false` (unchanged).

## START rationale (existing DEV tests)

START already calls `ensureRealPoll(sym)` **before** the state refresh (1s light + 20s full polls, both `worker_tick: false`). Entry submit and session arms complete inside the START HTTP handler; hedge follow-up is driven by the autonomous worker bridge (`schedule_order_lifecycle_wake` on confirmed order results — see `hlm_live_real_worker_bridge_v1.py`).

**Evidence (pytest, not modified):**

```bash
cd dashboard/research_charts && python3 -m pytest tests/test_hlm_p1hfld_real_hedge_dispatch_v1.py -q --tb=line
```

**Result:** 11 passed (including `test_priority_ws_e2e_single_hedge_create`); 3 known unrelated failures in the same module (duplicate-wake guard, trigger-crossed, fault-injection) — unchanged vs chart-perf baseline. Confirms hedge dispatch via priority worker path without relying on HTTP `worker_tick`.

Prior START refresh was **light** (`worker_tick: false` already); P4 upgrades to **full** display payload without introducing HTTP worker ticks.

## Regression (executed)

```bash
node dashboard/tests/test_hlm_chart_p1_symbol_scoped_refresh_v1.js
node dashboard/tests/test_hlm_chart_p2_real_state_trailing_v1.js
node dashboard/tests/test_hlm_chart_p3_drag_end_overlay_retry_v1.js
node dashboard/tests/test_hlm_chart_p4_confirmed_state_refresh_v1.js
```

All **PASS**.

P2 trailing: display-only opts keep `worker_tick: false` unless a caller explicitly requests `worker_tick: true`.

## Out of scope (unchanged)

Backend workers, pool/orderbook/delta, production :3000, merge to `hlm-v2`.