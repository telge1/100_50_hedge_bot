# HLM_REAL_AMEND_INTENT_COMPLETION_FIX_READY

**Production baseline:** `a5e2507f`  
**Fix branch:** `feature/hlm-real-amend-intent-completion`  
**Regression:** 402 passed (394 baseline + 8 new amend-intent tests; bundle includes prior additions)

## Root cause (REAL trace)

After native amend **exchange confirmation** (`price_confirmed` / `confirm.confirmed`), `finalize_pending_intent_from_submit_out` treated `submit_out.ok` like a create ACK and set `pending_intent.status = acked`. Non-terminal `acked` on the **same action** with a **new** `action_id` triggered `pending_intent_in_flight` on the next amend (confirmed E1 `ENTRY_LIMIT_AMEND`, E5 `ORDER_TRIGGER_AMEND`).

## Central correction

In `hlm_trade_coordinator_v1.py`:

- `_AMEND_WRITE_ACTIONS`: `ENTRY_LIMIT_AMEND`, `ORDER_TRIGGER_AMEND`, `REHEDGE_QTY_AMEND`
- `_submit_out_amend_exchange_confirmed()`: requires existing confirm flags, not REST ACK alone
- On confirmed amend: `status=completed`, `outcome=amend_confirmed`
- Unconfirmed `ok` on amend actions: `unknown` / `amend_unconfirmed` (protected)
- Guards: `action_id`, `trade_generation`, `order_id` match before finalize

Create paths (e.g. `HEDGE_OPEN_50` conditional) unchanged: still `acked` on `conditional_confirmed`.

## Amend paths using central finalize (unchanged call sites)

| Path | Action constant |
|------|-----------------|
| Long entry limit price | `ENTRY_LIMIT_AMEND` |
| Hedge open trigger | `ORDER_TRIGGER_AMEND` |
| Partial TP trigger | `ORDER_TRIGGER_AMEND` |
| Re-hedge qty | `REHEDGE_QTY_AMEND` |

Re-hedge / close-rest **price** chart adapters do not stage `pending_intent` today; repeat-amend blocker in REAL test was on coordinator-enforced paths above.

## Tests

`test_hlm_real_amend_intent_completion_v1.py`:

- Three consecutive amends per action (entry, trigger, re-hedge qty)
- Coordinator-authorized triple `ORDER_TRIGGER_AMEND` after completion
- Stuck `acked` blocks restage (regression guard)
- REST ACK without confirm → not `completed`
- UNKNOWN → stays `unknown`
- Order ID mismatch → no finalize
- Conditional create still `acked`

## Verification commands (isolated)

```bash
# From worktree dashboard/
PYTHONPATH=research_charts:.. pytest research_charts/tests/test_hlm_real_amend_intent_completion_v1.py -q
bash hedge_line_manager_v1/tools/hlm_run_regression_bundle.sh <worktree-root> HLM_REAL_AMEND_INTENT <out.txt>
POOLS_OB_DELTA_BOT_ROOT=... pytest research_charts/tests/test_hlm_final_e2e_functional_acceptance_v1.py -q
```

## Deployment

**Not deployed.** No restart, no production session mutation, no exchange writes.