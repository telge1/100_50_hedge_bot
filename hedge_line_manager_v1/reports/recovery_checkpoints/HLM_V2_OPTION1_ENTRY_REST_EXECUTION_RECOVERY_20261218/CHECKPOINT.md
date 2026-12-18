# HLM V2 Option 1 — REST-confirmed entry execution recovery

**Date:** 2026-12-18  
**Branch:** `hlm-v2`  
**Scope:** Backfill missing market-entry executions into worker ledger via existing `recover_owned_order_executions` after REST `ORDER_CONFIRMED`.

## Verification (mock)

- `pytest research_charts/tests/test_hlm_option1_entry_rest_execution_recovery_v1.py`
- `pytest research_charts/tests/test_hlm_p6_ws3_execution_recovery_v1.py`

## Rollback

Restore pre-change commit or deploy tag recorded at commit time.