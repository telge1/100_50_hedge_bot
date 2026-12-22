# Independent QA Evidence — Symbol-Based Flat Position Release

**Assignment:** `HLM_V2_SYMBOL_BASED_FLAT_POSITION_RELEASE` finalization  
**Status:** `HLM_V2_SYMBOL_BASED_FLAT_POSITION_RELEASE_DEV_VERIFIED` (operator independent QA complete)  
**Worktree:** `/home/telgenbuescher/git_worktrees/hlm-v2-tg46-flat-release-dev`  
**Pre-change baseline:** `8daafd485111e55d1edff2ce0b0400827e99d69f`

## Focused battery (51 tests)

```bash
PYTHONPATH=dashboard:src:. python3 -m pytest \
  dashboard/research_charts/tests/test_hlm_tg46_symbol_based_flat_release_v1.py \
  dashboard/research_charts/tests/test_hlm_tg30_flat_reconcile_ledger_residual_v1.py \
  dashboard/research_charts/tests/test_hlm_tg32_flat_reconcile_pa_propagation_v1.py \
  dashboard/research_charts/tests/test_hlm_tg20_disarmed_accounting_recovery_retirement_v1.py \
  dashboard/research_charts/tests/test_hlm_tg20_external_closure_historical_retirement_v1.py \
  dashboard/research_charts/tests/test_hlm_p6_ws4_authoritative_flat_reconcile_v1.py \
  dashboard/research_charts/tests/test_hlm_p1hec_flat_position_reconcile_v1.py -q
```

**Operator independent QA:** 51 passed.

## Additional regression (20 tests)

```bash
PYTHONPATH=dashboard:src:. python3 -m pytest \
  dashboard/research_charts/tests/test_hlm_tg44_independent_defect_regression_v1.py \
  dashboard/research_charts/tests/test_hlm_clean_start_worker_generation_full_backend_lifecycle_v1.py -q
```

**Operator independent QA:** 20 passed.

## Candidate identity

- Branch `feature/hlm-v2-symbol-based-flat-release` commit `08734878bbef13ecd323a8c78a32e03b8335751f` (baseline `8daafd48` + verified diff):
  - `flat_position_lifecycle.py` — symbol-flat PA-aligned release with ledger residual archive
  - Bridge + historical retirement compatibility exports / ledger-gap detection
  - TG46 + updated TG30/TG32/TG20 tests (operator-approved behavior change documented in test headers)

## Scope exclusions confirmed

No production deploy, no TG46 recovery execution, no exchange writes, no integration merge to other branches.