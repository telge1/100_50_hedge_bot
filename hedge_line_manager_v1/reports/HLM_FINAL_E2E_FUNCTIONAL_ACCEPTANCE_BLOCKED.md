# HLM Final E2E Functional Acceptance — BLOCKED (after Blocker Fix 01)

**Status:** `HLM_FINAL_E2E_FUNCTIONAL_ACCEPTANCE_BLOCKED`  
**Branch:** `feature/hlm-state-machine-p6`  
**Fix:** MAIN_LONG_OPEN pending_intent completes on `ORDER_CONFIRMED` entry reconcile  
**Regression:** **384 passed**, 13 deselected (381 legacy + 3 new blocker tests)

## Blocker Fix 01 — RESOLVED (steps 1–4)

| Change | Path |
|--------|------|
| Finalize helper | `hlm_trade_coordinator_v1.finalize_main_long_open_pending_intent_on_entry_confirmed` |
| Productive hook | `hlm_live_pending_entry_v1.reconcile_pending_entry_session` when `new_status == ORDER_CONFIRMED` |
| Tests | `test_hlm_main_long_open_intent_entry_fill_finalize_v1.py` (3 cases) |

`finalize_pending_intent_from_submit_out` with `fill_confirmed` → `status=completed` (not `acked`). Order link verified via `resolve_entry_order_link_generation` + `setup_order_link_id`.

## E2E harness re-run (enforcement ON, no manual lifecycle injection)

| Step | Result | Evidence |
|------|--------|----------|
| 1 Setup | **PASS** | `full_hedge`, 3 action lines |
| 2 Long entry | **PASS** | `live_start`, `EXCHANGE_ACCEPTED`, 1 Buy limit post |
| 3 Long fill WS | **PASS** | `reconcile_owned_session` → promoted |
| 4 Hedge order | **PASS** | 1 conditional Sell create, `p1hfg_writes=1` |
| 5 Hedge fill | **PASS** | `hedge_state=HEDGE_FILLED`, short via fake OM probe |
| 6 Partial TP | **FAIL** | `p1hfg_reason=coordinator_denied` |
| 7–13 | **NOT REACHED** | upstream failure |

### Next blocker (step 6) — out of scope for Fix 01

After hedge submit, `pending_intent` for **`HEDGE_OPEN_50`** remains **`acked`** although session reaches **`HEDGE_FILLED`** / **`S5_HEDGE_CONFIRMED`**.

```
pending_intent: { action: HEDGE_OPEN_50, status: acked }
process_p1hfg_tick → reason: coordinator_denied (partial TP path)
```

**Required (future fix, same pattern as Fix 01):** connect hedge **fill** confirmation on the productive worker/p1hfg path to `finalize_pending_intent_from_submit_out` with `fill_confirmed` for `ACTION_HEDGE_OPEN_50` (ack-only must not complete).

**Locus:** `hlm_hedge_execution_v1.process_p1hfg_tick` hedge fill transition / `require_coordinator_write_authorization` for `ACTION_HEDGE_CLOSE_25`.

## Regression bundle

```
hedge_line_manager_v1/tools/hlm_run_regression_bundle.sh
384 passed, 13 deselected
Artifact: /tmp/hlm-regression-blocker-fix01.txt
```

## Trace

`HLM_EXECUTION_TRACE_MODE=FULL` — trace file produced for steps 1–5 (`trace_full`: pass).