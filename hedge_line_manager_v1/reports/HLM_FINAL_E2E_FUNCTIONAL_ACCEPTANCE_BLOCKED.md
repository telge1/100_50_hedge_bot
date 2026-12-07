# HLM Final E2E Functional Acceptance — BLOCKED (superseded)

**Superseded by:** `HLM_FINAL_E2E_FUNCTIONAL_ACCEPTANCE_PASS.md` (steps **1–13 PASS**).

**Status (historical):** `HLM_FINAL_E2E_FUNCTIONAL_ACCEPTANCE_BLOCKED` (steps **1–10 PASS**; step 11 harness gap)  
**Branch:** `feature/hlm-state-machine-p6`  
**Basis:** `f5bc6d04` → Fix 05  
**Regression:** **392 passed** (+1 close-rest buy confirm test vs 391 baseline), 13 deselected

## Blocker Fix 05 — RESOLVED (step 8 acceptance + scenarios A/B)

### Close Rest rejection root cause (step 8)

| Layer | Cause |
|-------|--------|
| **Production** | `confirm_hedge_stop_market_create` matched only **Sell** idx=2 conditionals (`side_ok == "sell"`). Close Rest is **Buy** reduce-only idx=2 → `conditional_fields_not_confirmed_before_timeout` → `submit_out.ok` false → **`CLOSE_REST_REJECTED`** despite HTTP create ACK. |
| **Harness (secondary)** | Fake OM did not handle **`POST /v5/order/amend`** via `_post` (central ops path), breaking re-hedge qty amend confirm in scenario B. |

### Minimal correction

| Change | Path |
|--------|------|
| Accept Buy reduce-only idx=2 in conditional confirm checks | `hlm_live_hedge_conditional_confirm_v1.py` |
| After close-rest fill, qty amend uses absolute **target** (e.g. 100→200 DOGE) | `hlm_live_rehedge_qty_amend_v1.py` |
| Fix `round_qty` import for amend confirm | `hlm_live_rehedge_confirm_v1.py` |
| E2E: step 8 requires `CLOSE_REST_ACTIVE` + bind + `conditional_confirmed`; scenarios B/A with productive WS fills | `test_hlm_final_e2e_functional_acceptance_v1.py` |
| Focused confirm test (buy close-rest) | `test_hlm_p1hflh_v1.py` |

Close Rest order profile (unchanged strategy): Buy stop market, `positionIdx=2`, `reduceOnly`, `closeOnTrigger`, rising trigger, default **0.3% below** confirmed hedge entry.

## E2E harness (`HLM_TRADE_COORDINATOR_ENFORCEMENT=1`)

| Step | Result |
|------|--------|
| 1–7 | **PASS** |
| 8 Close rest | **PASS** — `CLOSE_REST_ACTIVE`, bound in `order_map`, `conditional_confirmed` |
| 9 Scenario B | **PASS** — close-rest fill → `CLOSE_REST_FILLED` → re-hedge qty amend **100→200** (same order id, confirmed) |
| 10 Scenario A | **PASS** — re-hedge fill → cancel close-rest, terminal confirmed |
| 11 Long exit | **BLOCKED** — full long-exit → S10 not wired in harness |
| 12–13 Reconciliation / S10 | **BLOCKED** (depends on 11) |

### Next blocker (step 11)

Productive **full long exit** evidence + coordinator `S10_COMPLETED` not yet exercised in final E2E harness (steps 11–13).

## Regression bundle

```
hedge_line_manager_v1/tools/hlm_run_regression_bundle.sh
392 passed, 13 deselected
```