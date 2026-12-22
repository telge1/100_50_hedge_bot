# TG44 Partial-TP Retirement — Final Reverification (R1–R3, read-only)

Baseline e1148498 · Candidate: final correction diff (uncommitted; bridge +
lifecycle integration + tests). Isolated archive in /tmp: **43 passed** (reproduced).

## PASS
- R1 gate (bridge): `close_25 = hedge_close_25_full_fill_proven(...)` (cum vs
  known target per order_id, ledger-derived); p1hfg flag + `partial_tp_fill_confirmed`
  input use it. 40/100: no flag, predicate False, line visible; 100/100: retirement
  via existing predicates. Order/generation: target resolved via order_map row
  matching fill.order_id (lifecycle tp_submitted_qty fallback); fills are the
  current-generation worker ledger.
- R2: per-action try/except in helper → `_mark_lifecycle_write_pending`
  (existing keys); bridge outer try records fault, sets recovery flag, tick
  continues → pending persists in saved session. Retry: bridge triggers on
  pending marker; helper derives recovery exec ids from ledger fills for mapped
  pending keys (`_ledger_recovery_exec_ids_for_pending`), no ledger writes →
  no double booking. Unknown/unmapped pending keys skipped. Markers cleaned by
  existing `mark_*_complete` on success (test asserts pending cleared).
- R3: hedge partial (100<250 target) → HEDGE_PARTIALLY_FILLED /
  exchange_fill_confirmed=False; full → Filled. Re-hedge/close-rest/BE paths
  untouched (no branch changes).

## BLOCKED — R1 unknown-target case fails in the helper (proven by probe)
Session without `partial_tp_qty` and without `tp_submitted_qty`, fill 40:
p1hfg gate correctly returns False, but `apply_worker_applied_fill_exchange_lifecycle`
treats `target is None` as Filled → sets `hedge_close_25_fill_confirmed=True`,
`tp_state=TP_FILLED`, display retired, `partial_tp_fill_confirmed=True`.
Assignment requires unknown target ⇒ no full-fill confirmation. (Same pattern
in HEDGE_OPEN_50 branch.)

Minimal correction (helper only, both branches): unknown/non-positive target →
record as `PartiallyFilled`, do not set fill-confirmed flags:
`order_status = "Filled" if (target is not None and target > 0 and cum >= target) else "PartiallyFilled"`.
Add regression: unknown-target 40-fill → no flag, tp_state TP_PARTIALLY_FILLED,
display active; then known target + remaining fill → Filled/retired.

Note: with lifecycle write failed but ledger-proven full fill, p1hfg gate may
set the accounting flag in the same tick; progression then rests on ledger
completeness only (bounded, not premature re quantity) — accepted residual,
documented, not blocking.

Verdict: **TG44_PARTIAL_TP_RETIREMENT_FIX_BLOCKED** (single residual correction above).
