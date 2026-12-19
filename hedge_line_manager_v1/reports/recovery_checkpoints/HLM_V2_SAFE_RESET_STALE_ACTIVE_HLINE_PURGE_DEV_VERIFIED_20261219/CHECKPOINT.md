# HLM V2 — RESET SETUP stale ACTIVE hedge hline purge (dev verified)

**Date:** 2026-12-19  
**Branch:** `hlm-v2`  
**Baseline (pre-change):** `65cec80a8ee8200b56132b8f923c0635b9b0b30d`  
**Pre-change recovery tag:** `recovery-pre-hlm-v2-safe-reset-stale-active-hline-purge-20261219T1022Z` → `65cec80a`  
**Operating mode:** CONTROLLED  
**Deployment:** none (operator STOP)

## Symptom

After REST-flat **RESET SETUP**, a HEDGE OPEN 50% chart line remained while other HLM setup lines were removed; panel showed unassigned line; drawing metadata still had `execution_status=ACTIVE` and `hlm_exchange_order_id` despite confirmed flat exchange state.

## Root cause

`should_purge_safe_reset_setup_hline()` returned false when `has_unresolved_exchange_hedge_binding(meta)` was true. The flat gate discarded preview and confirmed 0/0 positions and 0 open orders, but **drawing metadata was stale**; purge was skipped by design (`test_unresolved_exchange_binding_blocks_safe_reset_purge`).

## Correction (Variant 1, operator-approved)

When `exchange_flat` is true inside `_safe_reset_setup_impl` (same REST flat gate as today), pass `rest_exchange_confirmed_flat=True` into purge eligibility so stale ACTIVE metadata does not block removal of HLM setup hlines.

**Default** `rest_exchange_confirmed_flat=False` everywhere else — unresolved exchange binding protection unchanged outside the RESET path.

No new guards, fallbacks, components, or exchange mutations.

## Verification (automated)

From `dashboard/` with project `.venv`:

| Command | Result |
|---------|--------|
| `pytest research_charts/tests/test_hlm_safe_reset_stale_active_hline_purge_v1.py` | **3 passed** |
| `pytest research_charts/tests/test_hlm_safe_reset_revision_lifecycle_v1.py::test_unresolved_exchange_binding_blocks_safe_reset_purge` | **1 passed** |
| `pytest research_charts/tests/test_hlm_safe_reset_revision_lifecycle_v1.py::test_sim_reset_purge_unchanged_for_live_preview_owner` | **1 passed** |
| `pytest ../tests/hlm_v2/test_safe_reset_setup_v2.py` | **6 passed** |

**Total focused gate:** 11 passed (see `VERIFICATION_EVIDENCE.txt`).

## Rollback

Restore the two service modules from baseline `65cec80a` or pre-change tag `recovery-pre-hlm-v2-safe-reset-stale-active-hline-purge-20261219T1022Z`.