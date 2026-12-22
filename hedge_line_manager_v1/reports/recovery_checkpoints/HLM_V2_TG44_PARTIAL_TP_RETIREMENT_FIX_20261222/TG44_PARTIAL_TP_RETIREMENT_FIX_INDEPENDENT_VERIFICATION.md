# TG44 Partial-TP-Retirement Fix — Independent Verification (read-only)

Baseline: `e114849870be5adc3729759aa01d3ae4b99932ae` · Candidate: uncommitted diff
(2 prod files + 1 test file; HEAD == baseline). Scope file respected; no changes to
ownership, composite dedupe, REAL gates, pools, orderbook, delta, SHORT.

## Reproduced
- Isolated archives in /tmp (baseline ± candidate patch; untracked Phase-2
  helpers/evidence copied in — the 41-test claim depends on them):
  candidate **41 passed** (36 + 5 independent-defect), matching Agent 1.
- Baseline RED (valid, not the implementation NameError): verbatim baseline
  bridge loop (RE_HEDGE-only) on TG44-shaped session+fill →
  `exchange_lifecycle_confirmations.hedge_close_25 = None`,
  `partial_tp_order_display_active = True`. Original defect confirmed.
- Bridge actually calls the new helper: `hlm_live_real_worker_bridge_v1.py`
  after `reconcile_after_worker_fills`, gated on `applied_exec_ids` (replaces
  RE_HEDGE-only loop). Helper-level tests alone would not suffice; call site verified.
- Scenarios at helper level: full fill retires (ELC + TP_FILLED + overlay None),
  partial fills cumulate vs target and stay visible, duplicate exec idempotent,
  hedge-open full fill lifecycle OK, re-hedge behavior preserved, close-rest/BE untouched.
- Target qty: order_map `partial_tp_qty` by order_id, fallback lifecycle
  `tp_submitted_qty`; assignment to the actual order via fill.order_id. OK.

## BLOCKED — two residual defects (proven by probe on candidate)

### R1: p1hfg tick path sets hedge_close_25_fill_confirmed prematurely (interaction)
Bridge :716 `close_25 = any(f.action == HEDGE_CLOSE_25 for f in st.fills)` and
:943-950 set `hedge_close_25_fill_confirmed=True` (+ generation) + mark, in the
bare try/except — **unconditional on fill completeness**. Tick order in one tick:
helper records PartiallyFilled → p1hfg sets flag → probe:
`partial_tp_fill_confirmed` (snapshot_derive: OR of accounting/exchange) becomes
True at 40/100 filled. Display gate (tp_state) still shows the line, but
coordinator consumers (`hlm_hedge_execution_v1.py:1059` sets tp_state=TP_FILLED
when tp_ack; `hlm_live_close_rest_execution_v1.py:74`) then treat TP as done →
premature retirement / close-rest progression on an incomplete partial fill.
This was masked at baseline only because the hedge cycle was never established;
the candidate establishes it, unmasking the premature flag.
Minimal correction: in the p1hfg block, set flag/gen only when
`ledger_cum_exec_qty_for_order(...) >= partial_tp_target_qty(...)`
(reuse candidate helpers over `st.fills`); keep mark call thereafter.

### R2: Lifecycle-write failure after ledger apply is not recoverable (assignment #7)
Helper raises (e.g. persist failure inside `_apply_lifecycle_substates` after
`_record_exchange_confirmation` wrote ELC+pending in memory). Bridge has no
try around the helper → tick aborts before session save; and the next tick's
`applied_exec_ids` is empty (dedupe) so the helper never re-runs — probe:
retry with `applied_execution_ids=[]` returns `[]`, tp_state stays TP_ACTIVE.
Pending marker exists only in the discarded in-memory doc. Permanent loss.
Minimal correction: wrap helper call in bridge try/except; on exception set
`execution_accounting_pending[<key>]=True` +
`execution_accounting_recovery_recommended=True` on sess_doc (existing keys)
and continue the tick so the save persists the marker; widen the trigger to
also run when a pending marker exists, deriving retry exec ids from
`st.fills` for the pending actions (ledger-derived, idempotent).

### R3 (minor, same helper): HEDGE_OPEN_50 always records Filled
Partial hedge fills would set hedge_state=HEDGE_FILLED prematurely. Mirror the
partial-TP logic using lifecycle `hedge_target_qty` when available.

## Required regression additions
- Tick-level partial test (helper + p1hfg block): predicate False at 40/100, True at 100/100.
- Failure-retry test: injected writer failure once → pending marker persisted →
  next invocation (applied=[]) completes lifecycle; flag only set on full fill.
- Re-run the 41-test batch unchanged otherwise.

Verdict: **TG44_PARTIAL_TP_RETIREMENT_FIX_BLOCKED** (core fix correct; R1+R2 residual corrections required).
