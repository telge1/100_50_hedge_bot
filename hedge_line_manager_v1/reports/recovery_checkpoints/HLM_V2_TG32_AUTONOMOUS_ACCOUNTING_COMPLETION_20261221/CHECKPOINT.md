# HLM V2 TG32 — autonomous flat reconcile accounting completion

**Date:** 2026-12-21  
**Pre-change recovery tag:** `recovery-pre-hlm-tg32-autonomous-accounting-completion-20261221T0835Z` → `29a3f78a`  
**Baseline:** TG32 PA propagation (`29a3f78a`)

## Change

`hlm_autonomous_worker_v1.py`:

1. Load canonical `worker_state` via existing `get_engine` + `ensure_setup` + `_load_fills` before early flat reconcile; pass into `reconcile_flat_position_lifecycle_session`. Block flat reconcile (no relabel) when `recorded_trade_generation` disagrees with session `trade_generation`.
2. **B1:** `run_full_worker_tick` also true when `session_accounting_recovery_pending(doc)` so `process_real_worker_tick` → `maybe_finalize_flat_accounting_recovery_at_worker_tick` runs for pending sessions.

Preserves `29a3f78a` prefetch bundle propagation. No new REST, writers, guards, or sync layers.

## Live service (read-only, not changed)

`hlm_live_service_v1.py` flat reconcile (`~1116–1129`) still omits `worker_state`. Same ledger-residual defect class as pre-fix autonomous worker if state API flat path hits exchange-flat + ledger-residual; scope not expanded without operator approval.

## Verification

```bash
cd dashboard && PYTHONPATH="../src:.:.." python3 -m pytest \
  research_charts/tests/test_hlm_tg32_flat_reconcile_pa_propagation_v1.py \
  research_charts/tests/test_hlm_tg32_autonomous_accounting_completion_v1.py \
  research_charts/tests/test_hlm_tg30_flat_reconcile_ledger_residual_v1.py \
  research_charts/tests/test_hlm_tg30_native_exit_sync_out_leg_bind_v1.py \
  research_charts/tests/test_hlm_p6_ws4_authoritative_flat_reconcile_v1.py \
  research_charts/tests/test_hlm_p6_ws5a_closure_v1.py \
  research_charts/tests/test_hlm_p1hec_flat_position_reconcile_v1.py \
  research_charts/tests/test_hlm_clean_start_stale_position_authority_incident_v1.py \
  -q

cd dashboard && PYTHONPATH="../src:.:.." python3 \
  ../hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_TG30_ACCOUNTING_COMPLETION_20261220/run_tg30_final_integration_verify.py
```

No production deployment or REAL rearm.