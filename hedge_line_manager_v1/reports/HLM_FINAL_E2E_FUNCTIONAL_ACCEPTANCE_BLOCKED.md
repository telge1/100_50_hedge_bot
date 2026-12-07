# HLM Final E2E Functional Acceptance — BLOCKED (after Blocker Fix 03)

**Status:** `HLM_FINAL_E2E_FUNCTIONAL_ACCEPTANCE_BLOCKED`  
**Branch:** `feature/hlm-state-machine-p6`  
**Regression:** **390 passed** (+3 Fix 03 tests vs 387 baseline), 13 deselected in core bundle modules

## Blocker Fix 03 — RESOLVED (step 7)

### Root cause (productive chain)

| Stop | Cause |
|------|--------|
| `bind_partial_tp_after_create` | E2E fake OM recorded trading-stop ACK only in `_tp_rows`, not in `fetch_open_orders` → binding failed in harness (production path OK on real book). |
| `stage_pending_intent_for_write` | `HEDGE_CLOSE_25` intent stayed `acked`; `_assert_no_conflicting_pending` treated it as in-flight and blocked parallel `RE_HEDGE_50` staging. |
| `process_automatic_rehedge_v1` (same tick) | Lifecycle `first_tp_done` lived only on in-memory tick variable until end-of-tick persist → `partial_tp_not_submitted_yet`. |
| `process_automatic_rehedge_v1` (same tick) | Used raw `accounting.long_qty` (0) instead of position-assessed `long_qty` from `resolve_long_position_for_hedge_tick` → `no_confirmed_long`. |

### Minimal correction

| Change | Path |
|--------|------|
| Fake OM: partial TP open-order row after `set_short_take_profit` | `test_hlm_final_e2e_functional_acceptance_v1._FinalE2EFakeOM` |
| Allow re-hedge staging when other leg is `acked` (not `pending`) | `hlm_trade_coordinator_v1._assert_no_conflicting_pending` |
| Persist lifecycle + central snapshot after TP bind; pass assessed positions into re-hedge | `hlm_hedge_execution_v1.process_p1hfg_tick` |
| Tests | `test_hlm_rehedge_after_tp_ack_staging_v1.py` (3 cases) |

Re-hedge is preplaced after partial TP ACK + bind, **before** partial TP fill (qty rule: 100 DOGE on 400 long / 200 short with 100 pending TP).

## E2E harness (`HLM_TRADE_COORDINATOR_ENFORCEMENT=1`)

| Step | Result |
|------|--------|
| 1 Setup | **PASS** |
| 2 Long entry | **PASS** |
| 3 Long fill WS | **PASS** |
| 4 Hedge order | **PASS** |
| 5 Hedge fill | **PASS** |
| 6 Partial TP | **PASS** |
| 7 Re-hedge after TP ACK | **PASS** (`REHEDGE_ACTIVE`, `order_map` bound) |
| 8 Close rest | **FAIL** (not placed; coordinator still `S6_PARTIAL_TP_PENDING`) |
| 9 Scenario B | **FAIL** (coord tick no writes; close-rest prerequisite) |
| 10 Scenario A | **NOT REACHED** |
| 11 Long exit | **NOT REACHED** |
| 12 Reconciliation | **NOT REACHED** |
| 13 S10 COMPLETED | **NOT REACHED** |

### Next blocker (step 8)

`process_automatic_close_rest_v1` does not run / is denied while main state remains `S6_PARTIAL_TP_PENDING` (close-rest gated on partial TP **fill** at S7). Productive path needs TP fill simulation on fake transport or a later worker tick after fill — out of Fix 03 scope.

## Regression bundle

```
hedge_line_manager_v1/tools/hlm_run_regression_bundle.sh
390 passed (HLM module set + Fix 03 tests), 13 deselected
```