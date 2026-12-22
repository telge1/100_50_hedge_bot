# TG44 Composite Execution Identity — Independent QA (read-only)

Baseline `df45b740` (partial-TP fix committed) · Candidate: composite diff
(3 prod files: fast_execution, execution_merge, worker_engine; HEAD == baseline).

## Reproduced
- Isolated battery: **53 passed** (composite module + partial-TP module +
  tg26b/ui/ui2/tg40b + independent-defect), matching Agent 1.
- Baseline RED (merge probe, TG44 pair): 1 slot, second row `duplicate`,
  side/order overwritten. Candidate: 2 slots, both `applied`. Separate booking
  at engine level requires ownership per order (unchanged code); no invented
  parent/child ownership in candidate.
- Identical (exec,order) deduped; WS/REST overlap deduped via composite markers
  (restart hydration marks plain + composite); foreign/ambiguous orders unchanged
  (ownership code untouched; quarantine behavior retained).
- Fee tolerance: `test_production_five_fill_ledger_recovers_missing_cross_lock_long_once`
  fails **identically on baseline and candidate** — pre-existing, not introduced.

## BLOCKED — two reproduced defects

### D1: Partial-TP fix broken in production integration (assignment #12)
Candidate stores composite `execution_id` (`eid#eo#oid`) in new ledger fills
(`raw_to_setup_fill`), but engine result rows still carry plain `merged.exec_id`
(worker_engine :308/:334) → bridge `applied_exec_ids` are plain →
`apply_worker_applied_fill_exchange_lifecycle` matches `fill.execution_id ∈ applied_set`
exactly → **no match**. Probe: composite fill + plain applied id → outcomes `[]`,
no ELC row. Helper-level tests pass only because they construct plain-id fills.
Minimal correction: normalize matching in the lifecycle helper (accept full
composite or its plain-exec prefix `split("#eo#")[0]`) **or** emit composite
ledger ids in engine results — one consistent form at the bridge boundary;
add tick-level test (engine-applied composite fill → lifecycle written).

### D2: Historical orderless fills rebookable after upgrade (assignment #9)
Probe: ledger fill {execution_id=X, order_id=None}; hydration marks plain X only;
redelivery (X, OID) → marker_present=False, ledger_present=False (fallback requires
equal order_id), `apply_fill` sees composite ∉ seen → **applied again**
(long 500 → 1000 in probe). Minimal correction in `_try_apply`: before
`apply_merged_to_ledger`, return "duplicate" when a ledger fill exists with
`execution_id == merged.exec_id` and empty order_id (legacy plain marker),
regardless of the new order_id.

### Note (#11)
Orderless WS executions now return "ignored" at apply without a dedupe-trace
emit; booking is deferred to REST recovery (rows carry orderId) — not permanently
lost, but silent at the WS layer. Observation only; no correction required here.

## Scope
Diff confined to the 3 declared prod files + new test module (+ overwritten
independent-defect expectations untracked). No ownership/REAL/pool changes.

Verdict: **TG44_COMPOSITE_EXECUTION_IDENTITY_FIX_BLOCKED** (D1+D2 corrections required).
