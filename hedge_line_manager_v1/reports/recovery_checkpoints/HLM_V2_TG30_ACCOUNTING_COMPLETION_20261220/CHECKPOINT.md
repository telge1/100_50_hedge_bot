# HLM V2 TG30 accounting completion — flat reconcile ledger residual

**Date:** 2026-12-20  
**Recovery tag (pre-change):** `recovery-pre-hlm-tg30-flat-reconcile-ledger-residual-20261220T1750Z` → `dfe25a88`  
**Scope:** RCA point 1 only — defer flat release when exchange flat but worker ledger has residual qty.

## Change

`reconcile_flat_position_lifecycle_session` now:

1. Calls existing `recover_attributed_external_position_closures` after owned deficit recovery.
2. Appends `ledger_residual_qty` to `remaining_deficits` when exchange snapshot is flat and `worker_ledger_residual_qtys` is nonzero.
3. Routes to existing `apply_exchange_flat_accounting_pending` (no trade_generation advance, ledger preserved).

No change to `assess_flat_release_eligibility` (optional point 2 not implemented).

## Verification

```bash
cd dashboard && PYTHONPATH="../src:." python3 -m pytest \
  research_charts/tests/test_hlm_tg30_flat_reconcile_ledger_residual_v1.py \
  research_charts/tests/test_hlm_p6_ws5a_closure_v1.py::test_flat_complete_accounting_normal_retirement -q
```

## TG30 production RCA

Pre-flat backup preserved:  
`hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_TG30_PRODUCTION_RCA_20261220/snapshots/pre_flat_position_reconcile_….20261220T170630Z`