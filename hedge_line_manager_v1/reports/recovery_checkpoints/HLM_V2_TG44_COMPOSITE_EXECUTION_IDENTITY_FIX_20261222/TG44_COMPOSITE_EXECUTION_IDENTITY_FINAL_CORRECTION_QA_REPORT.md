# TG44 composite execution identity — final correction (D1 + D2)

**Status:** `TG44_COMPOSITE_EXECUTION_IDENTITY_FINAL_CORRECTION_QA_PENDING`  
**Baseline (Section A committed):** `df45b740` · tag `HLM_V2_TG44_PARTIAL_TP_RETIREMENT_FIX_DEV_VERIFIED_20261222`  
**Operating mode:** CONTROLLED · DEV_ONLY · **not committed / not pushed**

## Mandate summary

| Item | Outcome |
|------|---------|
| **D1** | Ledger `HlmSetupFill.execution_id` = original exchange `execId`; `order_id` separate. Composite identity only for internal merge/dedupe/accounting keys. |
| **D2** | Historical ledger fill with plain `execId` and no `orderId` is not re-booked when a later WS/REST row adds `orderId` for the same `execId` (fail-closed; quarantine / `ignored` on worker path; `apply_merged_to_ledger` guard). |
| Partial-TP retirement (Section A) | Unchanged on `df45b740`; regression module still green. |

## Design

- **`accounting_fill_identity_key(fill)`** (`src/hlm/accounting/ledger.py`): internal idempotency key = `execId` or `execId#eo#orderId` when `order_id` present; ledger field `execution_id` remains raw `execId`.
- **Merge book** (`hlm_execution_merge_v1.py`): slots keyed by `(execId, orderId)`; `raw_to_setup_fill` writes original `merged.exec_id` into ledger.
- **`historical_plain_exec_identity_ambiguous`**: detects non-resolvable plain historical row vs new ordered delivery; worker quarantines + returns `ignored`; `apply_merged_to_ledger(..., ledger_fills=...)` returns `ignored` without position double-apply.
- **Lifecycle** (`hlm_order_exchange_lifecycle_integration_v1.py`): `applied_fill_orders` `(execId, orderId)` pairs — shared `execId` across two orders advances only the applied order.
- **Recovery** (`reconcile_recovery_exec_state`): optional `order_id`; clears composite merge slot + composite dedupe marker (not plain-exec-only slot for paired recovery).

## Files changed (uncommitted vs `df45b740`)

| Area | Path |
|------|------|
| Ledger identity | `src/hlm/accounting/ledger.py`, `src/hlm/accounting/__init__.py` |
| Merge / apply | `dashboard/research_charts/hlm_execution_merge_v1.py`, `hlm_fast_execution_v1.py` |
| Worker | `dashboard/research_charts/hlm_worker_engine_v1.py` |
| Bridge / lifecycle | `hlm_live_real_worker_bridge_v1.py`, `hlm_order_exchange_lifecycle_integration_v1.py` |
| Post-fill reconcile | `src/hlm/reconciliation/post_fill_reconcile.py`, `hlm_central_post_fill_reconcile_v1.py` |
| Recovery | `hlm_worker_execution_accounting_recovery_v1.py` |
| Tests | `test_hlm_composite_execution_identity_v1.py`, `test_hlm_tg44_independent_defect_regression_v1.py` |

## Regression evidence (2026-12-22)

```bash
cd dashboard && PYTHONPATH=../src:. ../.venv/bin/python -m pytest \
  research_charts/tests/test_hlm_composite_execution_identity_v1.py \
  research_charts/tests/test_hlm_tg44_partial_tp_retirement_worker_ws_v1.py \
  research_charts/tests/test_hlm_tg26_b_rehedge_accounting_completion_v1.py \
  research_charts/tests/test_hlm_partial_tp_ui_retirement_v1.py \
  research_charts/tests/test_hlm_ui2_terminal_order_chart_retirement_v1.py \
  research_charts/tests/test_hlm_tg40_b_lifecycle_v1.py \
  research_charts/tests/test_hlm_tg44_independent_defect_regression_v1.py \
  -q
```

**Result:** **56 passed**

Additional:

```bash
PYTHONPATH=src:. python3 -m pytest tests/hlm_v2/test_central_accounting_foundation.py -q
```

**Result:** **9 passed**

### Binding regression checklist (assignment)

| # | Criterion | Evidence |
|---|-----------|----------|
| 1 | Ledger keeps original `execId` + separate `orderId` | `test_raw_to_setup_fill_preserves_exchange_exec_id`, ledger unit tests |
| 2 | Two orders, same `execId`, separately bookable | `test_terminal_collision_two_merge_slots`, defect-01 |
| 3 | Lifecycle writer on applied path without prior pending flag | Partial-TP module (14 tests) unchanged pass |
| 4 | Shared `execId`: only applied order lifecycle advanced | `test_shared_exec_id_lifecycle_only_advances_applied_order` |
| 5 | Recovery reconciles correct composite merge slot | `test_reconcile_recovery_exec_state_targets_composite_merge_slot` |
| 6 | Historical plain fill not double-booked | `test_historical_plain_ledger_fill_blocks_ambiguous_rebook_with_order_id` |
| 7 | Distinct `orderId`, restart / duplicate semantics | Existing 53er modules + `accounting_fill_identity_key` dedupe |
| 8 | Foreign / ambiguous orders | `test_raw_to_setup_fill_without_order_id_stays_fail_closed`, worker quarantine path |
| 9 | 53er battery + targeted composite tests | 56 passed |
| 10 | Partial-TP retirement fix | Included in battery; all pass |

### Known unrelated failure (baseline `df45b740`, not re-run here)

- `test_hlm_cross_lock_production_ledger_compat_v1.py::test_production_five_fill_ledger_recovers_missing_cross_lock_long_once` — fee rounding assertion (pre-existing).

## Operator next steps

- Independent REAL / component log verification per assignment acceptance.
- Explicit approval before commit, recovery tag, and push.
- Production deploy **not** authorized by this assignment.

**STOP** — awaiting independent QA / operator acceptance.