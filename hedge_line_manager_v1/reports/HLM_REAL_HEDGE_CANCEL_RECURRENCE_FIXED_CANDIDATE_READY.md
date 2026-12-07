# HLM_REAL_HEDGE_CANCEL_RECURRENCE_FIXED_CANDIDATE_READY

**Status:** Safety-recovery candidate (no deploy, no exchange writes, no production state change)  
**Base:** Production code `8b932585` · Audit `HLM_REAL_HEDGE_CANCEL_RECURRENCE_ROOT_CAUSE_VERIFIED`  
**References:** `2d61be56` · `1c16683a` · `c561deab`

## Summary

Minimal diff closes the **P1HF-H cancel gate hole** (mapped opening hedge + zero long without `ENTRY_POSITION_FLAT_RECONCILED`), adds **mandatory `hedge_cancel_position_decision` audit** on every cancel-branch tick and before each exchange cancel write, and routes **re-hedge long-flat cancel** through the same gate.

## Cancel decision matrix

| Condition | `long_position_state` | `allow_hedge_open_cancel` | Action |
|-----------|----------------------|---------------------------|--------|
| REST long > 0 (authoritative when executor present) | `CONFIRMED_LONG_ACTIVE` | false | No cancel |
| Worker/WS long > 0, REST long 0 | `POSITION_STALE` | false | No cancel (conflicting reads) |
| REST read failed / invalid bundle, mapped hedge pending | `POSITION_UNKNOWN` / `POSITION_READ_FAILED` | false | No cancel |
| Mapped opening hedge + fill proof (`ORDER_CONFIRMED`, lifecycle, session flags) + zero long | `POSITION_STALE` | false | No cancel |
| Mapped opening hedge, no flat proof, no fill proof | `POSITION_UNKNOWN` | false | No cancel |
| `ENTRY_POSITION_FLAT_RECONCILED` + REST long 0 + mapped hedge | `CONFIRMED_LONG_FLAT` | true | Cancel (unchanged) |
| No mapped opening hedge, zero long, no fill proof | `CONFIRMED_LONG_FLAT` | true | Cancel (nothing or stale-only) |
| Fill proof, zero long, no pending opening hedge | `POSITION_STALE` | false | No cancel |

**Rules enforced**

- Accounting `long=0` alone never authorizes cancel when opening hedge is mapped.
- Missing `session_implies_confirmed_long_fill` does **not** imply `CONFIRMED_LONG_FLAT` if opening hedge is pending.
- With executor, **REST reconcile runs even when worker hint > 0**; hint vs REST conflict is fail-closed.
- No blanket cancel disable; no auto re-create on ambiguous status.

## Mandatory audit

**New:** `hlm_hedge_cancel_audit_v1.py`

Persisted on:

1. **`process_p1hfg_tick`** — every `long_qty <= 0` cancel branch (blocked + executed), path `p1hfh_process_tick`.
2. **`execute_open_hedge_cancel_batch`** — immediately **before** each `cancel_setup_order` (path parameterised: `p1hfh_process_tick`, `rehedge_coordination`, default batch path).

Payload includes: cancel path/reason, session id, hedge order ids, fill evidence snapshot, accounting/REST/WS long qty, confirmation state, `allow_hedge_open_cancel`, exchange write result (tick summary / per-order pre-write).

### Why production had zero `hedge_cancel_position_decision` rows

Bridge logging (`hlm_live_real_worker_bridge_v1.py`) only appended audit rows under a **narrow reason/`hedge_cancel` guard**. Cancel ticks that did not match (or ran before that deploy was live) left **no JSONL rows**, even when cancels executed. Auditing is now **inside the cancel path** in `process_p1hfg_tick` / `execute_open_hedge_cancel_batch`, so the bridge guard cannot drop events.

## Regression

**New module:** `test_hlm_hedge_cancel_recurrence_v1.py` (g26/g29 + matrix A–F)  
**Bundle:** `hlm_run_regression_bundle.sh` — **256 passed**, 13 deselected (249 prior + 7 new).

| Case | Test |
|------|------|
| A REST long active | `test_a_rest_long_active_blocks_cancel` |
| B Position unknown | `test_b_position_unknown_blocks_cancel` |
| C Conflicting WS vs REST | `test_c_conflicting_ws_rest_blocks_cancel` |
| D Confirmed flat | `test_d_confirmed_flat_still_cancels` |
| E Hedge fill → partial TP path | `test_e_hedge_fill_reaches_partial_tp_submit` |
| F Mapped hedge without session fill proof | `test_f_mapped_hedge_without_session_fill_proof_blocks` |
| g29 periodic stale zero | `test_g29_periodic_stale_zero_long_blocks_cancel` |

## Files touched

| File | Change |
|------|--------|
| `hlm_hedge_cancel_position_confirm_v1.py` | Gate completion, qty provenance, REST-first with conflict handling |
| `hlm_hedge_cancel_audit_v1.py` | **New** mandatory audit helper |
| `hlm_hedge_execution_v1.py` | Audit on cancel branch; pass `position_assess` into cancel batch |
| `hlm_hedge_open_cancel_v1.py` | Gate param + pre-write audit |
| `hlm_live_rehedge_coordination_v1.py` | `resolve_long_position_for_hedge_tick` before cancel |
| `hlm_live_real_worker_bridge_v1.py` | Remove duplicate narrow audit; pass `worker_run_reason` |
| `tests/test_hlm_hedge_cancel_recurrence_v1.py` | **New** |
| `tests/test_hlm_hedge_cancel_position_confirmation_v1.py` | REST mock for hint test |
| `hlm_run_regression_bundle.sh` | Include recurrence module |

## Constraints respected

- No new architecture / order engine / hedge strategy / partial-TP timing / trading-box / chart / pools changes.
- No production state changes, exchange writes, deploy, or restart.

## Next step (operator)

Review diff → deploy candidate when ready (out of scope for this recovery task).