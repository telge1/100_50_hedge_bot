# HLM V2 TG32 — flat reconcile Position Authority REST bundle propagation

**Date:** 2026-12-21  
**Pre-change recovery tag:** `recovery-pre-hlm-tg32-pa-propagation-20261221T0825Z` → `a7368253`  
**Baseline:** TG30 production deploy (`a7368253`)

## Problem

Autonomous flat reconcile prefetched REST 0/0 but `_ingest_position_authority_from_bundles` received `positions_bundle=None`, so ingest fell back to stale session disk PA (500/250 ACTIVE) and blocked release with `position_authority_long_active`.

## Change (two files, no extra REST)

1. `prefetch_exchange_snapshot` — attach `positions_bundle` / `open_orders_bundle` from the same fetch already performed.
2. `reconcile_flat_position_lifecycle_session` — when caller omits bundles, copy them from the built prefetch snapshot before PA ingest.

TG30 ledger-residual / accounting-pending logic unchanged. Autonomous worker still omits `worker_state`; tests document that gap.

## Verification (R1–R7)

```bash
cd dashboard && PYTHONPATH="../src:.:.." python3 -m pytest \
  research_charts/tests/test_hlm_tg32_flat_reconcile_pa_propagation_v1.py \
  research_charts/tests/test_hlm_tg30_flat_reconcile_ledger_residual_v1.py \
  research_charts/tests/test_hlm_tg30_native_exit_sync_out_leg_bind_v1.py \
  research_charts/tests/test_hlm_p6_ws4_authoritative_flat_reconcile_v1.py \
  research_charts/tests/test_hlm_p6_ws5a_closure_v1.py \
  research_charts/tests/test_hlm_p1hec_flat_position_reconcile_v1.py \
  research_charts/tests/test_hlm_clean_start_stale_position_authority_incident_v1.py \
  -q
```

**Note:** On this host, `test_tg30_initial_long_tp_full_chain_carries_bound_order_id` (R3) and `test_finalize_after_rest_recovery` (R5) fail identically at baseline `a7368253` (missing trace fixture / finalize expectation); not introduced by this correction. See `VERIFICATION_EVIDENCE.txt`.

No production deployment or REAL rearm.