# HLM clean-start worker trade_generation sync fix

**Status:** Backend scenarios A–E passing (not production-deployed; full lifecycle steps 14–20 still to extend in Scenario B).  
**Rollback:** `recovery-pre-hlm-clean-start-worker-gen-sync-20261210T1905Z` → `d8bd80c5`  
**RCA:** `research/hlm_real/HLM_REAL_POST_CLEAN_START_MULTIPLE_REGRESSION_ROOT_CAUSE_20261210.md`

## Change summary

- `synchronize_worker_trade_generation_for_new_entry`: retire/sync worker when session `trade_generation` advances even if ledger qty is 0.
- `prepare_automatic_clean_start_for_real_trade`: call worker sync when `executor` is provided; block clean start on sync failure.
- `reconcile_stale_worker_accounting_before_new_entry`: delegate to sync (no `ledger_clean` early return without generation align).
- Coordinator: block false `INITIAL_LONG_TP_SETUP_COMPLETION` when authority shows active long.
- Tests: `test_hlm_clean_start_worker_generation_full_backend_lifecycle_v1.py` (mock transport only).

## Validation

```bash
cd dashboard && ../.venv/bin/python -m pytest \
  research_charts/tests/test_hlm_clean_start_worker_generation_full_backend_lifecycle_v1.py \
  research_charts/tests/test_hlm_real_clean_start_three_trades_v1.py \
  research_charts/tests/test_hlm_worker_trade_generation_reset_v1.py -q
```

**Not** labeled `HLM_CLEAN_START_WORKER_GENERATION_FIX_FULL_BACKEND_LIFECYCLE_VERIFIED` until Scenario B covers post-hedge legs (partial TP → dynamic BE → exit overlays) with required evidence table.