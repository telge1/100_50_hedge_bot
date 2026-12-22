# TG44 composite execution identity — QA pending

**Status:** `TG44_COMPOSITE_EXECUTION_IDENTITY_FIX_QA_PENDING`  
**Baseline (Section A):** `df45b740` · tag `HLM_V2_TG44_PARTIAL_TP_RETIREMENT_FIX_DEV_VERIFIED_20261222`  
**Operating mode:** CONTROLLED · DEV_ONLY · **not committed / not pushed**

## Defect

Bybit shared `execId` across two distinct terminal orders collapsed in parser dedupe (`seen_exec_ids`), merge book (`merges[exec_id]`), durable dedupe markers, and ledger `execution_id` (plain execId).

## Fix (single canonical identity)

- `composite_execution_identity(execId, orderId)` → `execId#eo#orderId` in `hlm_fast_execution_v1.py`
- Parser / merge-book slot key: `merge_book_slot_key` (pending slot when `orderId` absent)
- `raw_to_setup_fill`: ledger `execution_id` = composite; **fail-closed** without `orderId`
- Worker engine: durable dedupe + ledger apply use composite; hydrate marks plain + composite for historical fills with `order_id`

## Files changed (uncommitted)

| File |
|------|
| `dashboard/research_charts/hlm_fast_execution_v1.py` |
| `dashboard/research_charts/hlm_execution_merge_v1.py` |
| `dashboard/research_charts/hlm_worker_engine_v1.py` |
| `dashboard/research_charts/tests/test_hlm_composite_execution_identity_v1.py` (new) |
| `dashboard/research_charts/tests/test_hlm_tg44_independent_defect_regression_v1.py` (defect-01 expectation) |

## Regression (2026-12-22)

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

**Result:** **53 passed** (47 prior + 6 composite module; independent defect includes updated defect-01).

### RED / GREEN

- Pre-fix (on `df45b740`): defect-01 / merge characterization → **1** merge slot for TG44 duplicate `execId`.
- Post-fix: **2** merge slots; identical `(execId, orderId)` pair → `duplicate=True`.

### Known unrelated failure (pre-existing on `df45b740`)

- `test_hlm_cross_lock_production_ledger_compat_v1.py::test_production_five_fill_ledger_recovers_missing_cross_lock_long_once` — fee assertion `0.03932981` vs `0.03932984` (not introduced by composite diff).

## Out of scope (per assignment)

- TG44 terminal child-order assignment / one-time recovery
- Production deploy, exchange access, replay driver expansion