# TG44 Composite Execution Identity — Final Functional QA (independent, read-only)

Baseline `df45b740` · Candidate: D1/D2 final correction (uncommitted).

## Isolated execution
- 56-test battery (composite, partial-TP, tg26b, partial-ui, ui2, tg40b,
  independent-defect): **56 passed**.
- Central accounting foundation (`tests/hlm_v2/test_central_accounting_foundation.py`): **9 passed**.

## D1/D2 verification (probes on isolated candidate)
- Ledger `execution_id` remains the original exchange execId; composite
  identity is internal only (`accounting_fill_identity_key`, merge slots,
  dedupe markers). Bridge collects (execId, orderId) pairs from worker results;
  lifecycle helper matches pairs, so shared-execId fills advance only the
  applied order (probe: flag set only for the applied OID-TP fill).
- Regular applied partial fill (pairs path, no prior pending): lifecycle +
  `hedge_close_25_fill_confirmed` set, no pending marker created. Partial-TP
  retirement (df45b740, DEV_VERIFIED) intact — module green in battery.
- Shared execId, two orders (probe via apply_merged_to_ledger): both applied,
  long 125+125=250; repeat of same (exec,order) pair → duplicate. Ownership
  gating unchanged (no invented TG44 parent/child ownership).
- Historical plain fill without orderId: direct apply → `ignored`, position
  unchanged (500→500); worker path quarantines with reason
  `historical_plain_exec_id_ambiguous` and returns `ignored` — visible
  unresolved state, never counted complete. Recovery reconcile is
  order-specific (composite slot/marker), restart hydration idempotent.
- Orderless fast/full, foreign orders, wrong generation: fail-closed paths
  unchanged and covered by battery.

Verdict: **TG44_COMPOSITE_EXECUTION_IDENTITY_FIX_DEV_VERIFIED**
(commit/push/tag/deploy remain separate operator-authorised steps).
