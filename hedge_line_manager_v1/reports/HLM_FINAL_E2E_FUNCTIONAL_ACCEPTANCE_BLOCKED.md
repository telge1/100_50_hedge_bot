# HLM Final E2E Functional Acceptance — BLOCKED (after Blocker Fix 04)

**Status:** `HLM_FINAL_E2E_FUNCTIONAL_ACCEPTANCE_BLOCKED` (step 8 **PASS**; next blocker step 9)  
**Branch:** `feature/hlm-state-machine-p6`  
**Regression:** **391 passed** (+1 Fix 04 test vs 390 baseline), 13 deselected in core bundle modules

## Blocker Fix 04 — RESOLVED (step 8)

### Root cause (productive chain break)

| Stop | Cause |
|------|--------|
| E2E partial TP WS | `inject_ws_message_for_tests` only ran session reconcile — it did **not** enqueue `MESSAGE_QUEUE`, so `process_real_worker_tick` never ingested execution → no `HEDGE_CLOSE_25` fill in worker ledger → `close_25` false → `partial_tp_fill_confirmed` false. |
| Worker ledger | Hedge short was mocked on fake OM only; no prior `HEDGE_OPEN_50` fill in persisted worker ledger → partial TP WS `apply_fill` failed (`close short exceeds position`). |
| Close-rest on same tick | When fill confirmation did arrive, close-rest used stale in-memory session flags unless set before `process_p1hfg_tick` (worker bridge) and assessed `short_qty` for coordinator/close-rest qty rules. |
| E2E prices | Static mock last price blocked hedge open (down trigger) or close-rest (up trigger); harness needed phase-dependent last price. |

### Minimal correction

| Change | Path |
|--------|------|
| Set `hedge_close_25_fill_confirmed` on session before p1hfg when worker sees `HEDGE_CLOSE_25` fill | `hlm_live_real_worker_bridge_v1.process_real_worker_tick` |
| On `partial_tp_fill_confirmed`: sync session + `TP_FILLED`, central snapshot; pass assessed positions into close-rest | `hlm_hedge_execution_v1.process_p1hfg_tick` |
| E2E: `enqueue_ws_message` (fast+full) for hedge open + partial TP; dynamic mock prices | `test_hlm_final_e2e_functional_acceptance_v1.py` |
| Focused regression | `test_hlm_partial_tp_fill_close_rest_gate_v1.py` |

## E2E harness (`HLM_TRADE_COORDINATOR_ENFORCEMENT=1`)

| Step | Result |
|------|--------|
| 1 Setup | **PASS** |
| 2 Long entry | **PASS** |
| 3 Long fill WS | **PASS** |
| 4 Hedge order | **PASS** |
| 5 Hedge fill | **PASS** |
| 6 Partial TP | **PASS** |
| 7 Re-hedge after TP ACK | **PASS** |
| 8 Close rest | **PASS** (`close_rest_posts` ≥ 1, `hedge_close_25_fill_confirmed`, main `S8_HEDGE_CYCLE_ACTIVE`) |
| 9 Scenario B | **FAIL** (rehedge coordination tick — no amend/cancel writes) |
| 10 Scenario A | **NOT REACHED** |
| 11 Long exit | **NOT REACHED** |
| 12 Reconciliation | **NOT REACHED** |
| 13 S10 COMPLETED | **NOT REACHED** |

### Next blocker (step 9)

`process_rehedge_coordination_tick_v1` produces no `close_rest_cancel` / `rehedge_qty_amend` writes after close-rest post (`CLOSE_REST_REJECTED` in fake OM lifecycle).

## Regression bundle

```
hedge_line_manager_v1/tools/hlm_run_regression_bundle.sh
391 passed (HLM module set + Fix 04 test), 13 deselected
```